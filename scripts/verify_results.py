"""Visual & Interactive Verification for RetinaXAI Analysis Overview & Interpretability."""

import asyncio
import base64
import json
import subprocess
import tempfile
import urllib.request
from pathlib import Path
import websockets

CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BASE_URL = "http://127.0.0.1:5000"
ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = Path(r"C:/Users/shahz/.gemini/antigravity/brain/a23305dd-c676-4080-b1b0-0e3c39b77237/scratch")
OUT_DIR.mkdir(parents=True, exist_ok=True)


class CDPSession:
    def __init__(self, ws):
        self.ws = ws
        self.msg_id = 0
        self.pending = {}
        self.analyze_calls = []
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
                    url = msg["params"]["request"]["url"]
                    if "/api/analyze" in url:
                        self.analyze_calls.append(url)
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

    async def set_files(self, selector, file_paths):
        doc = await self.send("DOM.getDocument")
        node = await self.send("DOM.querySelector", {
            "nodeId": doc["root"]["nodeId"],
            "selector": selector,
        })
        await self.send("DOM.setFileInputFiles", {
            "nodeId": node["nodeId"],
            "files": [str(p) for p in file_paths],
        })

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


async def run():
    sample_jpg = ROOT / "data" / "raw" / "IDRiD" / "Test" / "images" / "IDRiD_0001.jpg"
    tmp_dir = tempfile.mkdtemp()
    port = 9241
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
        f"{BASE_URL}/workspace",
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
            await cdp.send("DOM.enable")
            await cdp.send("Network.enable")
            await cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False
            })
            await cdp.send("Page.reload")
            await asyncio.sleep(1.5)

            # Run real inference on IDRiD_0001.jpg
            await cdp.set_files("#rxFileInput", [sample_jpg])
            await asyncio.sleep(0.6)
            await cdp.evaluate("document.getElementById('rxAnalyzeBtn').click()")

            for _ in range(90):
                await asyncio.sleep(0.4)
                done = await cdp.evaluate("document.body.classList.contains('rx-state-results')")
                if done:
                    break
            await asyncio.sleep(0.6)

            ov = await cdp.evaluate("""({
                navTabs: Array.from(document.querySelectorAll('.rx-res-navtab')).map(a => a.textContent.trim()),
                caseId: document.getElementById('rxCaseIdBadge').textContent,
                viewerMeta: document.getElementById('rxViewerMeta').textContent,
                drLabel: document.getElementById('rxDrGradeLabel').textContent,
                drSub: document.getElementById('rxDrSubMeta').textContent,
                dmeScore: document.getElementById('rxDmeScore').textContent,
                dmeRisk: document.getElementById('rxDmeRiskText').textContent,
                barsCount: document.querySelectorAll('.rx-ov-bar-row').length,
                bars: Array.from(document.querySelectorAll('.rx-ov-bar-row')).map(r => [
                    r.querySelector('.rx-ov-bar-label').textContent,
                    r.querySelector('.rx-ov-bar-pct').textContent,
                    r.classList.contains('is-predicted')
                ]),
                sh: document.documentElement.scrollHeight,
                ch: document.documentElement.clientHeight,
                sw: document.documentElement.scrollWidth,
                cw: document.documentElement.clientWidth,
            })""")
            print("\n=== 1. Analysis Overview Tab (1440x900) ===")
            print(json.dumps(ov, indent=2))
            await cdp.screenshot("results_1440_overview.png")

            # Verify viewer mode + zoom preservation across right-panel tab switch
            cdp.analyze_calls.clear()
            await cdp.evaluate("document.querySelector('[data-layer=\"clahe\"]').click()")
            await cdp.evaluate("document.getElementById('rxZoomInBtn').click(); document.getElementById('rxZoomInBtn').click();")
            await asyncio.sleep(0.3)
            before_switch = await cdp.evaluate("""({
                activeLayer: document.querySelector('.rx-viewer-mode-btn.is-active').dataset.layer,
                transform: document.getElementById('rxActiveImg').style.transform,
                srcHash: document.getElementById('rxActiveImg').src.slice(0, 60) + document.getElementById('rxActiveImg').src.length
            })""")

            # Switch to Interpretability tab via click
            await cdp.evaluate("document.getElementById('rxTabInterpBtn').click()")
            await asyncio.sleep(0.4)
            after_switch = await cdp.evaluate("""({
                activeLayer: document.querySelector('.rx-viewer-mode-btn.is-active').dataset.layer,
                transform: document.getElementById('rxActiveImg').style.transform,
                srcHash: document.getElementById('rxActiveImg').src.slice(0, 60) + document.getElementById('rxActiveImg').src.length,
                interpVisible: !document.getElementById('rxTabInterpPanel').hidden,
                overviewHidden: document.getElementById('rxTabOverviewPanel').hidden,
                camLoaded: document.getElementById('rxInterpCamImg').naturalWidth > 0,
                urgency: document.getElementById('rxTriageUrgencyText').textContent,
                riskPill: document.getElementById('rxTriageRiskPill').textContent,
                recCount: document.querySelectorAll('#rxTriageRecommendations li').length,
                uncertaintyLen: document.getElementById('rxInterpUncertainty').textContent.length,
            })""")
            print("\n=== 2. Viewer Preservation & Interpretability Tab ===")
            print("Before switch:", before_switch)
            print("After switch: ", after_switch)
            print("Extra /api/analyze calls on tab switch:", len(cdp.analyze_calls))
            assert before_switch["activeLayer"] == after_switch["activeLayer"] == "clahe"
            assert before_switch["transform"] == after_switch["transform"]
            assert before_switch["srcHash"] == after_switch["srcHash"]
            assert len(cdp.analyze_calls) == 0

            # Capture Interpretability tab with Original unzoomed for clean visual check
            await cdp.evaluate("document.querySelector('[data-layer=\"original\"]').click(); document.getElementById('rxZoomResetBtn').click();")
            await asyncio.sleep(0.35)
            await cdp.screenshot("results_1440_interp.png")

            # Test keyboard ArrowLeft switches back to Overview
            await cdp.evaluate("""
                document.getElementById('rxTabInterpBtn').focus();
                document.getElementById('rxTabInterpBtn').dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
            """)
            await asyncio.sleep(0.2)
            kbd = await cdp.evaluate("({overviewSelected: document.getElementById('rxTabOverviewBtn').getAttribute('aria-selected'), activeEl: document.activeElement.id})")
            print("\n=== 3. Keyboard Tab Navigation ===", kbd)

            # Mobile 390x844
            await cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True
            })
            await asyncio.sleep(0.4)
            mob = await cdp.evaluate("({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, sh: document.documentElement.scrollHeight})")
            print("\n=== 4. Mobile 390x844 ===", mob)
            await cdp.screenshot("results_390_mobile.png", full_page=True)

            # Refresh persistence check
            await cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False
            })
            await cdp.send("Page.reload")
            await asyncio.sleep(1.5)
            ref = await cdp.evaluate("({inResults: document.body.classList.contains('rx-state-results'), meta: document.getElementById('rxViewerMeta').textContent, caseId: document.getElementById('rxCaseIdBadge').textContent})")
            print("\n=== 5. Refresh Persistence ===", ref)
            await cdp.close()
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    asyncio.run(run())
