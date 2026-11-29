"""截一张界面图放进 docs/screenshots/。

起一个 headless Chrome，等自动保存的项目渲染完，按 1440×900 @1.5x 截屏。

用法：python scripts/shot_ui.py（需先启动服务）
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
OUT = ROOT / "docs" / "screenshots" / "app.png"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
URL = "http://127.0.0.1:8765/"
PORT = 9341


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


async def main() -> int:
    await wait_for(URL)
    profile = Path(tempfile.mkdtemp(prefix="tcs_shot_"))
    proc = subprocess.Popen(
        [
            CHROME,
            "--headless=new",
            f"--remote-debugging-port={PORT}",
            f"--user-data-dir={profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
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

        n = 0
        async with websockets.connect(ws_url, max_size=64 * 1024 * 1024) as ws:
            async def send(method: str, **params):
                nonlocal n
                n += 1
                mid = n
                await ws.send(json.dumps({"id": mid, "method": method, "params": params}))
                while True:
                    msg = json.loads(await ws.recv())
                    if msg.get("id") == mid:
                        if "error" in msg:
                            raise RuntimeError(f"{method}: {msg['error']}")
                        return msg.get("result", {})

            await send("Page.enable")
            await send(
                "Emulation.setDeviceMetricsOverride",
                width=1440, height=900, deviceScaleFactor=1.5, mobile=False,
            )
            await send("Page.navigate", url=URL)
            await asyncio.sleep(6.0)
            res = await send("Page.captureScreenshot", format="png", captureBeyondViewport=False)
            OUT.parent.mkdir(parents=True, exist_ok=True)
            OUT.write_bytes(base64.b64decode(res["data"]))
            print("saved", OUT, OUT.stat().st_size // 1024, "KB")
        return 0
    finally:
        proc.terminate()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
