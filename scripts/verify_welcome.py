"""Visual & Functional Verification for Redesigned RetinaXAI Welcome Page."""

import asyncio
import base64
import json
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
import websockets

CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BASE_URL = "http://127.0.0.1:5000"
OUT_DIR = Path(r"C:/Users/shahz/.gemini/antigravity/brain/a23305dd-c676-4080-b1b0-0e3c39b77237/scratch")
OUT_DIR.mkdir(parents=True, exist_ok=True)


class CDPSession:
    def __init__(self, ws):
        self.ws = ws
        self.msg_id = 0
        self.pending = {}
        self.requests = []
        self._task = asyncio.create_task(self._listen())

    async def _listen(self):
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                if "id" in msg and msg["id"] in self.pending:
                    fut = self.pending.pop(msg["id"])
                    if not fut.done():
                        fut.set_result(msg)
                elif msg.get("method") == "Network.requestWillBeSent":
                    self.requests.append(msg["params"]["request"]["url"])
        except Exception:
            pass

    async def send(self, method, params=None):
        self.msg_id += 1
        mid = self.msg_id
        fut = asyncio.get_running_loop().create_future()
        self.pending[mid] = fut
        payload = {"id": mid, "method": method}
        if params:
            payload["params"] = params
        await self.ws.send(json.dumps(payload))
        res = await fut
        if "error" in res:
            raise RuntimeError(f"CDP Error ({method}): {res['error']}")
        return res.get("result", {})

    async def evaluate(self, expr, await_promise=False):
        res = await self.send("Runtime.evaluate", {
            "expression": expr,
            "returnByValue": True,
            "awaitPromise": await_promise,
        })
        return res.get("result", {}).get("value")

    async def screenshot(self, filename, full_page=False):
        params = {"format": "png"}
        if full_page:
            metrics = await self.send("Page.getLayoutMetrics")
            content = metrics["contentSize"]
            params["captureBeyondViewport"] = True
            params["clip"] = {
                "x": 0,
                "y": 0,
                "width": content["width"],
                "height": content["height"],
                "scale": 1,
            }
        data = await self.send("Page.captureScreenshot", params)
        (OUT_DIR / filename).write_bytes(base64.b64decode(data["data"]))

    async def close(self):
        self._task.cancel()
        await self.ws.close()


def wait_for_server(timeout=20):
    for _ in range(timeout):
        try:
            with urllib.request.urlopen(f"{BASE_URL}/api/status", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(1)
    return False


async def run():
    if not wait_for_server():
        raise RuntimeError("Flask server did not start in time")
    print("[+] Flask server is reachable.")

    tmp_dir = tempfile.mkdtemp()
    port = 9231
    proc = subprocess.Popen([
        CHROME_PATH,
        "--headless=new",
        f"--remote-debugging-port={port}",
        f"--user-data-dir={tmp_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-gpu",
        "--window-size=1440,900",
        f"{BASE_URL}/",
    ])
    try:
        await asyncio.sleep(2.5)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json") as res:
            targets = json.loads(res.read().decode())
            page = next(t for t in targets if t.get("type") == "page")

        async with websockets.connect(page["webSocketDebuggerUrl"], max_size=50 * 1024 * 1024) as ws:
            cdp = CDPSession(ws)
            await cdp.send("Page.enable")
            await cdp.send("Runtime.enable")
            await cdp.send("Network.enable")

            # Wait for animations to finish and check desktop 1440x900
            await cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False
            })
            await cdp.send("Page.reload")
            await asyncio.sleep(2.0)

            checks = await cdp.evaluate("""({
                title: document.title,
                hasHeader: !!document.querySelector('header, .rx-header, #rxNavbarContainer'),
                hasFooter: !!document.querySelector('footer, .rx-footer, #rxFooterContainer'),
                scrollHeight: document.documentElement.scrollHeight,
                clientHeight: document.documentElement.clientHeight,
                scrollWidth: document.documentElement.scrollWidth,
                clientWidth: document.documentElement.clientWidth,
                imgLoaded: document.querySelector('.rx-welcome-retina-img')?.complete && document.querySelector('.rx-welcome-retina-img')?.naturalWidth > 0,
                imgNatural: [document.querySelector('.rx-welcome-retina-img')?.naturalWidth, document.querySelector('.rx-welcome-retina-img')?.naturalHeight],
                pills: Array.from(document.querySelectorAll('.rx-ann-pill')).map(el => ({
                    text: el.textContent.trim(),
                    rect: el.getBoundingClientRect().toJSON()
                })),
                ctaHref: document.getElementById('rxBeginAnalysisBtn')?.getAttribute('href'),
                stageRect: document.querySelector('.rx-welcome-stage')?.getBoundingClientRect().toJSON()
            })""")
            print("\n=== Desktop 1440x900 ===")
            print(json.dumps(checks, indent=2))
            analyze_calls = [u for u in cdp.requests if "/api/analyze" in u]
            print("Analyze API calls on /:", len(analyze_calls))
            await cdp.screenshot("welcome_1440x900.png")

            # Laptop 1280x720
            await cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": 1280, "height": 720, "deviceScaleFactor": 1, "mobile": False
            })
            await asyncio.sleep(0.5)
            m1280 = await cdp.evaluate("({sh: document.documentElement.scrollHeight, ch: document.documentElement.clientHeight, sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth})")
            print("\n=== Laptop 1280x720 ===", m1280)
            await cdp.screenshot("welcome_1280x720.png")

            # Tablet 1024x768
            await cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": 1024, "height": 768, "deviceScaleFactor": 1, "mobile": False
            })
            await asyncio.sleep(0.5)
            m1024 = await cdp.evaluate("({sh: document.documentElement.scrollHeight, ch: document.documentElement.clientHeight, sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth})")
            print("\n=== Tablet 1024x768 ===", m1024)
            await cdp.screenshot("welcome_1024x768.png")

            # Mobile 390x844
            await cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True
            })
            await asyncio.sleep(0.6)
            m390 = await cdp.evaluate("({sh: document.documentElement.scrollHeight, ch: document.documentElement.clientHeight, sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth})")
            print("\n=== Mobile 390x844 ===", m390)
            await cdp.screenshot("welcome_390x844.png", full_page=True)

            # Verify CTA click navigates to /workspace WITH existing navbar
            await cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False
            })
            await asyncio.sleep(0.3)
            await cdp.evaluate("document.getElementById('rxBeginAnalysisBtn').click()")
            await asyncio.sleep(1.5)
            nav_check = await cdp.evaluate("""({
                pathname: window.location.pathname,
                hasWorkspaceHeader: !!document.querySelector('.rx-header'),
                hasDropzone: !!document.getElementById('rxDropzone')
            })""")
            print("\n=== After Clicking 'Begin Analysis' ===", nav_check)
            await cdp.close()
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    asyncio.run(run())
