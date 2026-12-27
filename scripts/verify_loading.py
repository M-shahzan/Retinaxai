"""Visual & Functional Verification for RetinaXAI Analysis Loading Screen."""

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


def wait_for_server(timeout=20):
    for _ in range(timeout):
        try:
            with urllib.request.urlopen(f"{BASE_URL}/api/status", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(1)
    return False


def test_api_contracts():
    print("\n=== 1. Default JSON Contract vs Opt-In NDJSON Stream ===")
    # Default JSON
    req = urllib.request.Request(
        f"{BASE_URL}/api/analyze",
        data=json.dumps({"sample_file": "IDRiD_0001.jpg", "triage_policy": "screening"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as r:
        ct = r.headers.get("Content-Type", "")
        payload = json.loads(r.read().decode())
        print(f"Default: status={r.status}, ct={ct}, case={payload['case_id']}, dr={payload['diagnosis']['dr_label']}")
        assert "application/json" in ct

    # Stream NDJSON
    req2 = urllib.request.Request(
        f"{BASE_URL}/api/analyze",
        data=json.dumps({"sample_file": "IDRiD_0001.jpg", "triage_policy": "screening"}).encode(),
        headers={"Content-Type": "application/json", "X-RetinaXAI-Stream": "1"},
        method="POST",
    )
    events = []
    with urllib.request.urlopen(req2, timeout=45) as r:
        ct = r.headers.get("Content-Type", "")
        for line in r:
            line = line.decode().strip()
            if line:
                events.append(json.loads(line))
    stage_seq = [(e["stage"], e["status"]) for e in events if e["type"] == "stage"]
    print(f"Stream: ct={ct}, stages={stage_seq}, has_result={any(e['type']=='result' for e in events)}")
    assert "application/x-ndjson" in ct
    assert stage_seq == [
        ("validate", "processing"), ("validate", "complete"),
        ("preprocess", "processing"), ("preprocess", "complete"),
        ("inference", "processing"), ("inference", "complete"),
        ("explain", "processing"), ("explain", "complete"),
    ]


async def test_browser():
    sample_jpg = ROOT / "data" / "raw" / "IDRiD" / "Test" / "images" / "IDRiD_0001.jpg"
    tmp_dir = tempfile.mkdtemp()
    port = 9238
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
            await asyncio.sleep(1.5)

            # Upload real IDRiD_0001.jpg
            await cdp.set_files("#rxFileInput", [sample_jpg])
            await asyncio.sleep(0.6)

            # 2. Trigger real analysis and capture mid-flight loading screenshot
            print("\n=== 2. Live Real-Time Analysis Loading Screen (1440x900) ===")
            await cdp.evaluate("document.getElementById('rxAnalyzeBtn').click()")
            captured_mid = False
            saw_processing_states = set()
            for _ in range(80):
                await asyncio.sleep(0.12)
                snap = await cdp.evaluate("""({
                    inLoading: document.body.classList.contains('rx-state-loading'),
                    inResults: document.body.classList.contains('rx-state-results'),
                    sh: document.documentElement.scrollHeight,
                    ch: document.documentElement.clientHeight,
                    sw: document.documentElement.scrollWidth,
                    cw: document.documentElement.clientWidth,
                    scanSrcStartsBlob: (document.getElementById('rxScanImage')?.src || '').startsWith('blob:'),
                    states: Array.from(document.querySelectorAll('.rx-stage-row')).map(el => [el.dataset.stage, el.dataset.state])
                })""")
                if snap["inLoading"]:
                    for st, val in snap["states"]:
                        saw_processing_states.add((st, val))
                    # Capture once we reach inference/explain stage (matches reference visually!)
                    if not captured_mid and any(st in ("inference", "explain") and val == "processing" for st, val in snap["states"]):
                        captured_mid = True
                        print("Mid-flight snapshot:", json.dumps(snap, indent=2))
                        await cdp.screenshot("loading_1440_live.png")
                if snap["inResults"]:
                    break

            print("Captured mid-flight screenshot:", captured_mid)
            print("All observed live stage transitions:", sorted(saw_processing_states))
            res_check = await cdp.evaluate("""({
                inResults: document.body.classList.contains('rx-state-results'),
                dr: document.getElementById('rxDrGradeLabel').textContent,
                dme: document.getElementById('rxDmeLabel').textContent,
            })""")
            print("Auto-transitioned to Results:", res_check)

            # 3. Mobile 390x844 loading visual check + Error & Retry flow
            print("\n=== 3. Error Handling, Retry & Mobile Layout ===")
            await cdp.evaluate("document.getElementById('rxResetBtn').click()")
            await asyncio.sleep(0.4)
            await cdp.set_files("#rxFileInput", [sample_jpg])
            await asyncio.sleep(0.5)

            # Intercept fetch once to simulate network/server failure
            await cdp.evaluate("""
                window.__origFetch = window.fetch;
                window.__failOnce = true;
                window.fetch = function(url, opts) {
                    if (window.__failOnce && String(url).includes('/api/analyze')) {
                        window.__failOnce = false;
                        return Promise.reject(new Error('Simulated network timeout'));
                    }
                    return window.__origFetch.apply(this, arguments);
                };
            """)
            await cdp.evaluate("document.getElementById('rxAnalyzeBtn').click()")
            await asyncio.sleep(0.6)
            err_state = await cdp.evaluate("""({
                inLoading: document.body.classList.contains('rx-state-loading'),
                isStopped: document.getElementById('rxLoadingView').classList.contains('is-stopped'),
                isError: document.getElementById('rxLoadingView').classList.contains('is-error'),
                errorMsg: document.getElementById('rxLoadingErrorMsg').textContent,
                errorVisible: document.getElementById('rxLoadingErrorBox').classList.contains('is-visible'),
            })""")
            print("Error recovery state:", json.dumps(err_state, indent=2))
            await cdp.screenshot("loading_1440_error.png")

            # Click Retry Analysis (without re-uploading!) -> should succeed into Results!
            await cdp.evaluate("document.getElementById('rxRetryAnalysisBtn').click()")
            # Check mobile rendering quickly mid-retry if still loading
            await cdp.send("Emulation.setDeviceMetricsOverride", {
                "width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True
            })
            await asyncio.sleep(0.5)
            mob_shot = False
            for _ in range(80):
                await asyncio.sleep(0.2)
                st = await cdp.evaluate("({loading: document.body.classList.contains('rx-state-loading'), results: document.body.classList.contains('rx-state-results'), sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth})")
                if st["loading"] and not mob_shot:
                    mob_shot = True
                    print("Mobile loading overflow check:", st)
                    await cdp.screenshot("loading_390_mobile.png", full_page=True)
                if st["results"]:
                    print("Retry succeeded cleanly -> Results!")
                    break

            await cdp.close()
    finally:
        proc.terminate()
        proc.wait()


async def main():
    if not wait_for_server():
        raise RuntimeError("Flask server did not start in time")
    test_api_contracts()
    await test_browser()


if __name__ == "__main__":
    asyncio.run(main())
