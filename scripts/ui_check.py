"""检查两个交互流程：清空画布（含撤销）、锁定后重新生成。

用 CDP 驱动无头 Chrome，直接点按钮、读 DOM，不依赖测试框架。
用法：python scripts/ui_check.py（需先启动服务）
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
URL = "http://127.0.0.1:8765/"
PORT = 9347


async def wait_for(url: str, timeout: float = 30.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return
        except Exception:
            await asyncio.sleep(0.3)
    raise TimeoutError(url)


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self.n = 0

    async def send(self, method: str, **params):
        self.n += 1
        mid = self.n
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    async def js(self, expr: str):
        res = await self.send("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return res.get("result", {}).get("value")


COUNT = "document.querySelectorAll('.titem').length"
SEED = "(() => { const i = document.querySelector('input.seed'); return i ? i.placeholder : ''; })()"
CLICK = "(t => { const b = [...document.querySelectorAll('button')].find(x => x.textContent.trim() === t); if (!b) return 'MISSING'; b.click(); return 'ok'; })"


async def main() -> int:
    await wait_for(URL)
    profile = Path(tempfile.mkdtemp(prefix="tcs_check_"))
    proc = subprocess.Popen(
        [CHROME, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={profile}",
         "--no-first-run", "--no-default-browser-check", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    fail = 0
    try:
        ws_url = None
        t0 = time.time()
        while time.time() - t0 < 25 and ws_url is None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=1) as r:
                    for t in json.loads(r.read().decode()):
                        if t.get("type") == "page":
                            ws_url = t["webSocketDebuggerUrl"]
                            break
            except Exception:
                pass
            if ws_url is None:
                await asyncio.sleep(0.3)
        if ws_url is None:
            raise RuntimeError("Chrome 没起来")

        async with websockets.connect(ws_url, max_size=64 * 1024 * 1024) as ws:
            c = CDP(ws)
            await c.send("Page.enable")
            await c.send("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
            await c.send("Page.navigate", url=URL)
            await asyncio.sleep(5.0)

            def check(name: str, ok: bool, extra: str = ""):
                nonlocal fail
                print(("[PASS] " if ok else "[FAIL] ") + name + ("  " + extra if extra else ""))
                if not ok:
                    fail += 1

            n0 = await c.js(COUNT)
            check("界面加载后有文字对象", (n0 or 0) > 0, f"items={n0}")

            # --- 清空画布：第一次点击变确认，第二次才清空 ---
            r = await c.js(f"({CLICK})('清空画布')")
            await asyncio.sleep(0.4)
            confirm_shown = await c.js(
                "[...document.querySelectorAll('button')].some(b => b.textContent.trim() === '确认清空？')"
            )
            check("点一次只进入确认态", r == "ok" and bool(confirm_shown))
            still = await c.js(COUNT)
            check("确认前不清空", still == n0, f"items={still}")

            await c.js(f"({CLICK})('确认清空？')")
            await asyncio.sleep(0.8)
            n1 = await c.js(COUNT)
            check("确认后画布清空", n1 == 0, f"items={n1}")

            # Ctrl+Z 撤销
            await c.send("Input.dispatchKeyEvent", type="keyDown", modifiers=2, key="z", code="KeyZ",
                         windowsVirtualKeyCode=90, nativeVirtualKeyCode=90)
            await c.send("Input.dispatchKeyEvent", type="keyUp", modifiers=2, key="z", code="KeyZ",
                         windowsVirtualKeyCode=90, nativeVirtualKeyCode=90)
            await asyncio.sleep(1.0)
            n2 = await c.js(COUNT)
            check("清空可撤销", n2 == n0, f"items={n2}")

            # --- 锁定 + 重新生成 ---
            seed_before = await c.js(SEED)
            clicked = await c.js(
                "(() => { const s = document.querySelector('.titem .ico'); if (!s) return 'none';"
                " s.click(); return 'clicked'; })()"
            )
            await asyncio.sleep(1.2)  # 等 Vue 重渲染
            locked = await c.js("!!document.querySelector('.titem .ico.on')")
            check("可以锁定对象", clicked == "clicked" and bool(locked), str(clicked))

            await c.js(f"({CLICK})('重新生成')")
            await asyncio.sleep(6.0)
            seed_after = await c.js(SEED)
            n3 = await c.js(COUNT)
            check("锁定后重新生成有反应（种子已更换）", seed_before != seed_after, f"{seed_before} -> {seed_after}")
            check("重新生成后文字条数不变", n3 == n0, f"items={n3}")

        return 1 if fail else 0
    finally:
        proc.terminate()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
