"""Visual & Functional Verification for Redesigned RetinaXAI Upload Page."""

import asyncio
import base64
import json
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from PIL import Image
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
        self._task = asyncio.create_task(self._listen())

    async def _listen(self):
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                if "id" in msg and msg["id"] in self.pending:
                    fut = self.pending.pop(msg["id"])
                    if not fut.done():
                        fut.set_result(msg)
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
    # Create temporary invalid format file & non-fundus blue PNG for validation tests
    bad_txt = OUT_DIR / "notes.txt"
    bad_txt.write_text("not an image", encoding="utf-8")
    blue_png = OUT_DIR / "not_fundus_blue.png"
    Image.new("RGB", (320, 240), (30, 120, 230)).save(blue_png)
    sample_jpg = ROOT / "data" / "raw" / "IDRiD" / "Test" / "images" / "IDRiD_0001.jpg"

    tmp_dir = tempfile.mkdtemp()
    port = 9235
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

            await cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False
            })
            await cdp.send("Page.reload")
            await asyncio.sleep(2.0)

            # 1. Collapsed Upload State (1440x900)
            s1 = await cdp.evaluate("""({
                bodyClass: document.body.className,
                navbarDisplay: getComputedStyle(document.getElementById('rxNavbarContainer')).display,
                resultsDisplay: getComputedStyle(document.getElementById('rxResultsView')).display,
                advancedExpanded: document.getElementById('rxAdvancedToggle').getAttribute('aria-expanded'),
                submitDisabled: document.getElementById('rxAnalyzeBtn').disabled,
                sampleCount: document.getElementById('rxSampleSelect').options.length - 1,
                scrollHeight: document.documentElement.scrollHeight,
                clientHeight: document.documentElement.clientHeight,
                scrollWidth: document.documentElement.scrollWidth,
                clientWidth: document.documentElement.clientWidth,
            })""")
            print("\n=== 1. Empty Upload State (Collapsed) ===")
            print(json.dumps(s1, indent=2))
            await cdp.screenshot("upload_1440_collapsed.png")

            # 2. Expanded Advanced Settings (1440x900) — compare with reference
            await cdp.evaluate("document.getElementById('rxAdvancedToggle').click()")
            await asyncio.sleep(0.5)
            s2 = await cdp.evaluate("""({
                expanded: document.getElementById('rxAdvancedToggle').getAttribute('aria-expanded'),
                scrollHeight: document.documentElement.scrollHeight,
                clientHeight: document.documentElement.clientHeight,
                policyValue: document.getElementById('rxTriagePolicy').value,
            })""")
            print("\n=== 2. Expanded Advanced Settings ===")
            print(json.dumps(s2, indent=2))
            await cdp.screenshot("upload_1440_expanded.png")

            # 3. Mobile 390x844 (Expanded settings)
            await cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True
            })
            await asyncio.sleep(0.4)
            s3 = await cdp.evaluate("({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, sh: document.documentElement.scrollHeight})")
            print("\n=== 3. Mobile 390x844 Expanded ===", s3)
            await cdp.screenshot("upload_390_expanded.png", full_page=True)

            # Switch back to desktop for interactive tests
            await cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False
            })
            await asyncio.sleep(0.3)

            # 4. Unsupported file format validation
            await cdp.set_files("#rxFileInput", [bad_txt])
            await asyncio.sleep(0.4)
            s4 = await cdp.evaluate("""({
                previewVisible: document.getElementById('rxUploadPreview').classList.contains('is-visible'),
                statusText: document.getElementById('rxPreviewStatusText').textContent,
                submitDisabled: document.getElementById('rxAnalyzeBtn').disabled,
            })""")
            print("\n=== 4. Invalid Format (.txt) ===")
            print(json.dumps(s4, indent=2))

            # 5. Model Information modal
            await cdp.evaluate("document.getElementById('rxModelInfoBtn').click()")
            await asyncio.sleep(0.35)
            s5 = await cdp.evaluate("""({
                open: document.getElementById('rxModelInfoModal').classList.contains('is-open'),
                model: document.getElementById('rxModalModel').textContent,
                device: document.getElementById('rxModalDevice').textContent,
                checkpoint: document.getElementById('rxModalCheckpoint').textContent,
            })""")
            print("\n=== 5. Model Info Modal ===", s5)
            await cdp.screenshot("upload_model_modal.png")
            await cdp.evaluate("document.getElementById('rxModelInfoClose').click()")
            await asyncio.sleep(0.25)

            # 6. Upload non-fundus blue PNG & click Run Analysis -> backend validation error
            await cdp.set_files("#rxFileInput", [blue_png])
            await asyncio.sleep(0.5)
            await cdp.evaluate("document.getElementById('rxAnalyzeBtn').click()")
            await asyncio.sleep(3.5)
            s6 = await cdp.evaluate("""({
                bodyClass: document.body.className,
                statusText: document.getElementById('rxPreviewStatusText').textContent,
                isError: document.getElementById('rxPreviewStatus').classList.contains('is-error'),
                submitDisabled: document.getElementById('rxAnalyzeBtn').disabled,
            })""")
            print("\n=== 6. Non-Fundus Backend Rejection ===")
            print(json.dumps(s6, indent=2))

            # 7. Upload real IDRiD_0001.jpg preview screenshot
            await cdp.set_files("#rxFileInput", [sample_jpg])
            await asyncio.sleep(0.7)
            s7 = await cdp.evaluate("""({
                filename: document.getElementById('rxPreviewFilename').textContent,
                resolution: document.getElementById('rxPreviewResolution').textContent,
                size: document.getElementById('rxPreviewSize').textContent,
                statusText: document.getElementById('rxPreviewStatusText').textContent,
                submitDisabled: document.getElementById('rxAnalyzeBtn').disabled,
            })""")
            print("\n=== 7. Valid File Preview (IDRiD_0001.jpg) ===")
            print(json.dumps(s7, indent=2))
            await cdp.screenshot("upload_1440_preview.png")

            # 8. Click Run Analysis -> enters preserved Results State with navbar
            await cdp.evaluate("document.getElementById('rxAnalyzeBtn').click()")
            for _ in range(40):
                await asyncio.sleep(0.5)
                in_res = await cdp.evaluate("document.body.classList.contains('rx-state-results')")
                if in_res:
                    break
            s8 = await cdp.evaluate("""({
                bodyClass: document.body.className,
                navbarVisible: getComputedStyle(document.getElementById('rxNavbarContainer')).display !== 'none',
                drLabel: document.getElementById('rxDrGradeLabel').textContent,
                dmeLabel: document.getElementById('rxDmeLabel').textContent,
            })""")
            print("\n=== 8. Analysis Completed -> Results State ===")
            print(json.dumps(s8, indent=2))

            # 9. Click New Analysis -> cleanly resets back to empty Upload State
            await cdp.evaluate("document.getElementById('rxResetBtn').click()")
            await asyncio.sleep(0.6)
            s9 = await cdp.evaluate("""({
                bodyClass: document.body.className,
                navbarDisplay: getComputedStyle(document.getElementById('rxNavbarContainer')).display,
                dropzoneHidden: document.getElementById('rxDropzone').classList.contains('is-hidden'),
                submitDisabled: document.getElementById('rxAnalyzeBtn').disabled,
            })""")
            print("\n=== 9. Reset -> Clean Upload State ===")
            print(json.dumps(s9, indent=2))

            await cdp.close()
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    asyncio.run(run())
