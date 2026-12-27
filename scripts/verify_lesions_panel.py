"""Visual & Interactive Verification for RetinaXAI Lesion Candidates Redesign."""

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
    port = 9253
    proc = subprocess.Popen([
        CHROME, "--headless=new", f"--remote-debugging-port={port}",
        f"--user-data-dir={tmp}", "--no-first-run", "--disable-extensions",
        "--disable-gpu", f"{BASE_URL}/workspace"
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
            await asyncio.sleep(1.4)

            # Run real inference on IDRiD_0001.jpg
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

            # Click Lesion Candidates tab
            await cdp.ev("document.getElementById('rxTabLesionsBtn').click()")
            await asyncio.sleep(0.5)

            # 1. Default Candidate Analysis state
            ov = await cdp.ev("""({
                count: document.getElementById('rxLcTotalCount').textContent,
                area: document.getElementById('rxLcTotalArea').textContent,
                footer: document.getElementById('rxExpFooterText').textContent,
                svgBoxes: document.querySelectorAll('#rxLcSvg .rx-lc-box-group').length,
                tableRows: document.querySelectorAll('#rxLcTableBody tr').length,
                methodExpanded: document.getElementById('rxLcMethodBtn').getAttribute('aria-expanded'),
                mediaSize: [document.getElementById('rxLcMedia').offsetWidth, document.getElementById('rxLcMedia').offsetHeight],
                sh: document.documentElement.scrollHeight,
                ch: document.documentElement.clientHeight,
                sw: document.documentElement.scrollWidth,
                cw: document.documentElement.clientWidth,
                meta: document.getElementById('rxLcMeta').textContent,
            })""")
            print("\n=== 1. Default Candidate Analysis (1440x900) ===")
            print(json.dumps(ov, indent=2))
            assert ov["svgBoxes"] == ov["tableRows"] > 0
            await cdp.screenshot("lesions_1440_overview.png")

            # 2. Click Candidate #1 in table -> Selected Candidate state + auto-focus
            await cdp.ev("document.querySelector('#rxLcTableBody tr[data-id=\"1\"]').click()")
            await asyncio.sleep(0.5)
            await cdp.ev("document.getElementById('rxLcTechBtn').click()")
            await asyncio.sleep(0.35)
            sel1 = await cdp.ev("""({
                title: document.getElementById('rxLcSelTitle').textContent,
                estimate: document.getElementById('rxLcSelEstimate').textContent,
                peak: document.getElementById('rxLcSelPeak').textContent,
                area: document.getElementById('rxLcSelArea').textContent,
                interp: document.getElementById('rxLcSelInterpretation').textContent,
                techText: document.getElementById('rxLcTechList').innerText,
                selClass: document.querySelector('.rx-lc-box-group[data-id=\"1\"]').classList.contains('is-selected'),
                dimmedCount: document.querySelectorAll('.rx-lc-box-group.is-dimmed').length,
                zoomTf: document.getElementById('rxLcMedia').style.transform,
                overviewHidden: !document.getElementById('rxLcStateOverview').classList.contains('is-active'),
            })""")
            print("\n=== 2. Selected Candidate #1 (with real bbox & centroid!) ===")
            print(json.dumps(sel1, indent=2))
            assert "N/A" not in sel1["techText"] and "undefined" not in sel1["techText"]
            assert "1472, 930, 203, 168" in sel1["techText"]
            assert sel1["overviewHidden"] is True
            assert sel1["selClass"] is True
            # Collapse tech details for clean reference screenshot
            await cdp.ev("document.getElementById('rxLcTechBtn').click()")
            await asyncio.sleep(0.3)
            await cdp.screenshot("lesions_1440_selected.png")

            # 3. Click bounding box #2 directly inside SVG -> switches with distinct text
            await cdp.ev("document.querySelector('.rx-lc-box-group[data-id=\"2\"]').dispatchEvent(new MouseEvent('click', { bubbles: true }))")
            await asyncio.sleep(0.4)
            sel2 = await cdp.ev("({title: document.getElementById('rxLcSelTitle').textContent, interp: document.getElementById('rxLcSelInterpretation').textContent})")
            print("\n=== 3. Switched via SVG Bounding Box #2 ===", sel2["title"])
            assert sel2["title"] == "Candidate #2"
            assert sel2["interp"] != sel1["interp"]

            # 4. Overlay controls: hide heatmap disables opacity slider; hide boxes hides SVG; mode switch keeps selection
            await cdp.ev("""
                const hm = document.getElementById('rxLcToggleHeatmap');
                hm.checked = false;
                hm.dispatchEvent(new Event('change'));
                document.querySelector('#rxLcModes [data-mode=\"clahe\"]').click();
            """)
            ctrl = await cdp.ev("""({
                opacityDisabled: document.getElementById('rxLcOpacitySlider').disabled,
                hmHidden: document.getElementById('rxLcHeatmapImg').classList.contains('is-hidden'),
                stillSelected: document.getElementById('rxLcSelTitle').textContent,
            })""")
            print("\n=== 4. Overlay Controls & Mode Preservation ===", ctrl)
            assert ctrl["opacityDisabled"] is True and ctrl["hmHidden"] is True and ctrl["stillSelected"] == "Candidate #2"
            await cdp.ev("const hm=document.getElementById('rxLcToggleHeatmap'); hm.checked=true; hm.dispatchEvent(new Event('change')); document.querySelector('#rxLcModes [data-mode=\"original\"]').click();")

            # 5. Escape / Back button restores overview panel and overview zoom
            await cdp.ev("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))")
            await asyncio.sleep(0.4)
            back = await cdp.ev("({overviewActive: document.getElementById('rxLcStateOverview').classList.contains('is-active'), zoomTf: document.getElementById('rxLcMedia').style.transform, analyzeCalls: 0})")
            print("\n=== 5. Escape -> Restores Overview & Zoom ===", back, "Extra /api/analyze:", len(cdp.analyze_calls))
            assert back["overviewActive"] is True and len(cdp.analyze_calls) == 0

            # 6. Mobile 390x844
            await cdp.send("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True})
            await asyncio.sleep(0.4)
            mob = await cdp.ev("({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, sh: document.documentElement.scrollHeight})")
            print("\n=== 6. Mobile 390x844 ===", mob)
            await cdp.screenshot("lesions_390_mobile.png", full_page=True)

            await cdp.close()
    finally:
        proc.terminate()
        proc.wait()


asyncio.run(run())
