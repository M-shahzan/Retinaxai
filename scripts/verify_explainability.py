"""Visual & Interactive Verification for Redesigned RetinaXAI Explainability Page."""

import asyncio
import base64
import json
import subprocess
import tempfile
import urllib.request
from pathlib import Path
import websockets

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BASE_URL = "http://127.0.0.1:5000"
ROOT = Path(__file__).resolve().parent.parent
OUT = Path(r"C:/Users/shahz/.gemini/antigravity/brain/a23305dd-c676-4080-b1b0-0e3c39b77237/scratch")
OUT.mkdir(parents=True, exist_ok=True)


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

    async def send(self, m, p=None):
        self.msg_id += 1
        mid = self.msg_id
        fut = asyncio.get_running_loop().create_future()
        self.pending[mid] = fut
        await self.ws.send(json.dumps({"id": mid, "method": m, "params": p or {}}))
        res = await fut
        if "error" in res:
            raise RuntimeError(f"CDP Error ({m}): {res['error']}")
        return res.get("result", {})

    async def ev(self, expr):
        res = await self.send("Runtime.evaluate", {"expression": expr, "returnByValue": True})
        return res.get("result", {}).get("value")

    async def set_files(self, selector, files):
        doc = await self.send("DOM.getDocument")
        node = await self.send("DOM.querySelector", {"nodeId": doc["root"]["nodeId"], "selector": selector})
        await self.send("DOM.setFileInputFiles", {"nodeId": node["nodeId"], "files": [str(f) for f in files]})

    async def screenshot(self, filename, full_page=False):
        params = {"format": "png"}
        if full_page:
            m = await self.send("Page.getLayoutMetrics")
            c = m["contentSize"]
            params["captureBeyondViewport"] = True
            params["clip"] = {"x": 0, "y": 0, "width": c["width"], "height": c["height"], "scale": 1}
        data = await self.send("Page.captureScreenshot", params)
        (OUT / filename).write_bytes(base64.b64decode(data["data"]))

    async def close(self):
        self._task.cancel()
        await self.ws.close()


async def run():
    sample_jpg = ROOT / "data" / "raw" / "IDRiD" / "Test" / "images" / "IDRiD_0001.jpg"
    tmp = tempfile.mkdtemp()
    port = 9249
    proc = subprocess.Popen([
        CHROME, "--headless=new", f"--remote-debugging-port={port}",
        f"--user-data-dir={tmp}", "--no-first-run", "--disable-extensions",
        "--disable-gpu", f"{BASE_URL}/explainability"
    ])
    try:
        await asyncio.sleep(2.4)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json") as r:
            ws_url = next(t for t in json.loads(r.read().decode()) if t.get("type") == "page")["webSocketDebuggerUrl"]

        async with websockets.connect(ws_url, max_size=50 * 1024 * 1024) as ws:
            cdp = CDPSession(ws)
            await cdp.send("Page.enable")
            await cdp.send("Runtime.enable")
            await cdp.send("DOM.enable")
            await cdp.send("Network.enable")
            await cdp.send("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False})
            await cdp.send("Page.reload")
            await asyncio.sleep(1.2)

            # 1. Empty state check
            empty = await cdp.ev("({emptyVisible: document.getElementById('rxExpEmpty').classList.contains('is-visible'), navTabs: Array.from(document.querySelectorAll('.rx-res-navtab')).map(a => a.textContent.trim())})")
            print("\n=== 1. Empty State ===", empty)

            # 2. Run real inference on /workspace, then navigate to /explainability
            await cdp.send("Page.navigate", {"url": f"{BASE_URL}/workspace"})
            await asyncio.sleep(1.5)
            await cdp.set_files("#rxFileInput", [sample_jpg])
            await asyncio.sleep(0.5)
            await cdp.ev("document.getElementById('rxAnalyzeBtn').click()")
            for _ in range(90):
                await asyncio.sleep(0.4)
                if await cdp.ev("document.body.classList.contains('rx-state-results')"):
                    break

            cdp.analyze_calls.clear()
            await cdp.send("Page.navigate", {"url": f"{BASE_URL}/explainability"})
            await asyncio.sleep(1.5)

            state = await cdp.ev("""({
                navTabs: Array.from(document.querySelectorAll('.rx-res-navtab')).map(a => a.textContent.trim()),
                caseId: document.getElementById('rxCaseIdBadge').textContent,
                drPill: document.getElementById('rxDrContextPill').textContent,
                dmePill: document.getElementById('rxDmeContextPill').textContent,
                drMeta: document.getElementById('rxDrMeta').textContent,
                drSplit: document.getElementById('rxDrHandle').getAttribute('aria-valuenow'),
                dmeSplit: document.getElementById('rxDmeHandle').getAttribute('aria-valuenow'),
                opacity: document.getElementById('rxOpacityValue').textContent,
                drBaseLoaded: document.getElementById('rxDrBaseImg').naturalWidth > 0,
                drOvLoaded: document.getElementById('rxDrOverlayImg').naturalWidth > 0,
                dmeOvLoaded: document.getElementById('rxDmeOverlayImg').naturalWidth > 0,
                sh: document.documentElement.scrollHeight,
                ch: document.documentElement.clientHeight,
                sw: document.documentElement.scrollWidth,
                cw: document.documentElement.clientWidth,
            })""")
            print("\n=== 2. Model Attention Desktop (1440x900) ===")
            print(json.dumps(state, indent=2))
            print("Extra /api/analyze calls on navigation:", len(cdp.analyze_calls))
            assert len(cdp.analyze_calls) == 0
            assert state["navTabs"] == ["Overview", "Explainability", "Clinical Report"]
            await cdp.screenshot("explain_1440_desktop.png")

            # 3. Independent comparison slider keyboard test
            await cdp.ev("""
                const h = document.getElementById('rxDrHandle');
                h.focus();
                h.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', shiftKey: true, bubbles: true }));
                h.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
            """)
            sliders = await cdp.ev("({dr: document.getElementById('rxDrHandle').getAttribute('aria-valuenow'), dme: document.getElementById('rxDmeHandle').getAttribute('aria-valuenow')})")
            print("\n=== 3. Independent Sliders Test ===", sliders)
            assert sliders["dr"] == "64" and sliders["dme"] == "50"

            # 4. Shared opacity slider test
            await cdp.ev("""
                const s = document.getElementById('rxOpacitySlider');
                s.value = '80';
                s.dispatchEvent(new Event('input', { bubbles: true }));
            """)
            op = await cdp.ev("({label: document.getElementById('rxOpacityValue').textContent, drOp: document.getElementById('rxDrOverlayImg').style.opacity, dmeOp: document.getElementById('rxDmeOverlayImg').style.opacity})")
            print("\n=== 4. Shared Opacity Slider Test ===", op)
            assert op["drOp"] == "0.8" and op["dmeOp"] == "0.8"

            # 5. Synchronized base/overlay zoom + mode switch on DR viewer only
            await cdp.ev("""
                document.querySelector('#rxDrViewer [data-mode=\"clahe\"]').click();
                document.querySelector('#rxDrViewer [data-action=\"zoom-in\"]').click();
            """)
            sync = await cdp.ev("""({
                drLabel: document.getElementById('rxDrViewerLabel').textContent,
                dmeLabel: document.getElementById('rxDmeViewerLabel').textContent,
                drBaseTf: document.getElementById('rxDrBaseImg').style.transform,
                drOvTf: document.getElementById('rxDrOverlayImg').style.transform,
                dmeBaseTf: document.getElementById('rxDmeBaseImg').style.transform,
                drSplit: document.getElementById('rxDrHandle').getAttribute('aria-valuenow'),
            })""")
            print("\n=== 5. Layer Alignment & Viewer Independence ===", sync)
            assert sync["drBaseTf"] == sync["drOvTf"]
            assert sync["drBaseTf"] != sync["dmeBaseTf"]
            assert sync["drLabel"] == "CLAHE ↔ DR Attention"
            assert sync["dmeLabel"] == "Original ↔ DME Attention"

            # 6. Preserved Lesion Candidates tab check
            await cdp.ev("document.getElementById('rxTabLesionsBtn').click()")
            await asyncio.sleep(0.3)
            les = await cdp.ev("({visible: !document.getElementById('rxPanelLesions').hidden, count: document.getElementById('rxLesionCount').textContent, rows: document.querySelectorAll('#rxCandidatesTableBody tr').length})")
            print("\n=== 6. Preserved Lesion Candidates Tab ===", les)
            assert les["visible"] is True

            # 7. Mobile 390x844 vertical stack check (Model Attention tab)
            await cdp.ev("document.getElementById('rxTabAttentionBtn').click(); document.querySelector('#rxDrViewer [data-action=\"reset\"]').click(); document.querySelector('#rxDrViewer [data-mode=\"original\"]').click();")
            await cdp.send("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True})
            await asyncio.sleep(0.4)
            mob = await cdp.ev("({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, sh: document.documentElement.scrollHeight})")
            print("\n=== 7. Mobile 390x844 ===", mob)
            await cdp.screenshot("explain_390_mobile.png", full_page=True)

            await cdp.close()
    finally:
        proc.terminate()
        proc.wait()


asyncio.run(run())
