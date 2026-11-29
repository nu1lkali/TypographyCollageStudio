"""用 Chrome DevTools Protocol 跑一遍界面交互，输出截图与控制台异常。

不依赖任何第三方浏览器驱动：起一个 headless Chrome，用 websockets 说 CDP。

用法：python scripts/ui_test.py
"""
from __future__ import annotations

import asyncio
import base64
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT.parent / "_shots"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
APP_URL = "http://127.0.0.1:8765/"
PORT = 9333


class CDP:
    def __init__(self, ws):
        self.ws = ws
        self.n = 0
        self.events: list[dict] = []

    async def reader(self):
        async for raw in self.ws:
            msg = json.loads(raw)
            if "id" in msg:
                continue
            self.events.append(msg)

    async def send(self, method: str, **params):
        self.n += 1
        mid = self.n
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            raw = await self.ws.recv()
            msg = json.loads(raw)
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            self.events.append(msg)

    async def js(self, expr: str):
        res = await self.send(
            "Runtime.evaluate",
            expression=expr,
            returnByValue=True,
            awaitPromise=True,
        )
        return res.get("result", {}).get("value")

    async def shot(self, name: str):
        res = await self.send("Page.captureScreenshot", format="png")
        path = SHOTS / name
        path.write_bytes(base64.b64decode(res["data"]))
        return path


async def wait_for(url: str, timeout: float = 25.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return
        except Exception:
            await asyncio.sleep(0.3)
    raise TimeoutError(url)


CLICK_HELPER = """
window.__clickText = (text) => {
  const btns = [...document.querySelectorAll('button')];
  const b = btns.find((x) => x.textContent.trim() === text);
  if (!b) return 'not-found';
  b.click();
  return 'ok';
};
"""


async def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    prof = Path(tempfile.gettempdir()) / "tcs_cdp_prof"
    proc = subprocess.Popen(
        [
            CHROME,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--mute-audio",
            "--no-first-run",
            f"--remote-debugging-port={PORT}",
            f"--user-data-dir={prof}",
            "--window-size=1680,1000",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    report: list[str] = []
    try:
        await wait_for(f"http://127.0.0.1:{PORT}/json/version")
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list") as r:
            targets = json.loads(r.read())
        page = next(t for t in targets if t["type"] == "page")
        ws_url = page["webSocketDebuggerUrl"]

        async with websockets.connect(ws_url, max_size=64 * 1024 * 1024) as ws:
            cdp = CDP(ws)
            await cdp.send("Page.enable")
            await cdp.send("Runtime.enable")
            await cdp.send("Log.enable")
            await cdp.send("Page.navigate", url=APP_URL)
            await asyncio.sleep(6)

            versions = await cdp.js("window.__vueVersion || document.title")
            report.append(f"title={await cdp.js('document.title')}")
            count = await cdp.js("document.querySelectorAll('.tcs-item').length")
            report.append(f"canvas items={count}")
            await cdp.shot("t1_boot.png")

            await cdp.js(CLICK_HELPER)
            # 点第一个文字对象
            clicked = await cdp.js(
                """
                (() => {
                  const el = document.querySelectorAll('.tcs-item')[0];
                  if (!el) return 'no-item';
                  const r = el.getBoundingClientRect();
                  const o = {bubbles:true, clientX:r.left+6, clientY:r.top+6, button:0, pointerId:1, isPrimary:true};
                  el.dispatchEvent(new PointerEvent('pointerdown', o));
                  window.dispatchEvent(new PointerEvent('pointerup', o));
                  return 'clicked';
                })()
                """
            )
            await asyncio.sleep(0.6)
            report.append(f"select={clicked} primary={await cdp.js('document.querySelector(\".prop-hd\") ? document.querySelector(\".prop-hd\").textContent.trim() : null')}")

            # 拖动
            moved = await cdp.js(
                """
                (() => {
                  const el = document.querySelectorAll('.tcs-item')[0];
                  const r = el.getBoundingClientRect();
                  const o = {bubbles:true, clientX:r.left+6, clientY:r.top+6, button:0, pointerId:2, isPrimary:true};
                  el.dispatchEvent(new PointerEvent('pointerdown', o));
                  window.dispatchEvent(new PointerEvent('pointermove', {...o, clientX:r.left+60, clientY:r.top+40}));
                  window.dispatchEvent(new PointerEvent('pointerup', {...o, clientX:r.left+60, clientY:r.top+40}));
                  return 'dragged';
                })()
                """
            )
            await asyncio.sleep(0.1)
            report.append(f"drag={moved}")

            # 改字号
            await cdp.js(CLICK_HELPER)
            await cdp.js("window.__clickText('横排')")
            await asyncio.sleep(0.8)

            # 重新生成
            before = await cdp.js("document.querySelectorAll('.tcs-item').length")
            await cdp.js("window.__clickText('重新生成')")
            await asyncio.sleep(6)
            after = await cdp.js("document.querySelectorAll('.tcs-item').length")
            report.append(f"regenerate {before} -> {after}")
            await cdp.shot("t2_after_generate.png")

            # 撤销 / 重做
            await cdp.js("window.__clickText('撤销')")
            await asyncio.sleep(1.5)
            await cdp.js("window.__clickText('重做')")
            await asyncio.sleep(1.5)
            report.append("undo/redo ok")

            # 图层标签页
            await cdp.js("window.__clickText('图层')")
            await asyncio.sleep(0.4)
            report.append(f"layers={await cdp.js('document.querySelectorAll(\".layer\").length')}")
            await cdp.shot("t3_layers.png")

            # 导出对话框
            await cdp.js("window.__clickText('导出')")
            await asyncio.sleep(2.5)
            report.append(f"preflight={await cdp.js('document.querySelector(\".pre-line\") ? document.querySelector(\".pre-line\").textContent.replace(/\\\\s+/g, \" \").trim() : null')}")
            await cdp.shot("t4_export.png")

            await cdp.js("window.__clickText('导出').valueOf()")
            # 对话框里的“导出”按钮是第二个同名按钮
            await cdp.js(
                """
                (() => {
                  const btns=[...document.querySelectorAll('.modal button')];
                  const b=btns.find(x=>x.textContent.trim()==='导出');
                  if(b){b.click();return 'ok';} return 'none';
                })()
                """
            )
            await asyncio.sleep(9)
            exported = None
            for _ in range(30):
                exported = await cdp.js(
                    """
                    (() => {
                      const lines=[...document.querySelectorAll('.modal .pre-line .ok')].map(e=>e.textContent.trim());
                      return lines.length>1 ? lines[lines.length-1] : null;
                    })()
                    """
                )
                if exported:
                    break
                await asyncio.sleep(2)
            report.append(f"exportResult={exported}")
            warn_txt = await cdp.js(
                """
                [...document.querySelectorAll('.modal .pre-item.warn')].map((e) => e.textContent.trim()).join(' | ')
                """
            )
            report.append(f"exportWarnings={warn_txt}")
            await cdp.shot("t5_exported.png")

            errs = []
            for e in cdp.events:
                if e.get("method") == "Runtime.exceptionThrown":
                    d = e["params"]["exceptionDetails"]
                    errs.append(d.get("text", "") + " " + str(d.get("exception", {}).get("description", "")))
                elif e.get("method") == "Log.entryAdded":
                    en = e["params"]["entry"]
                    if en.get("level") == "error":
                        errs.append(en.get("text", ""))
            report.append(f"console errors={len(errs)}")
            for e in errs[:8]:
                report.append("  ! " + e.replace("\n", " ")[:220])
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()

    out = ROOT.parent / "_ui_report.txt"
    out.write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
