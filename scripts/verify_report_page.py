import asyncio
import base64
import json
import subprocess
import time
from pathlib import Path
import urllib.request
import websockets

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
OUT_DIR = Path(r"C:\Users\shahz\.gemini\antigravity\brain\a23305dd-c676-4080-b1b0-0e3c39b77237\scratch")
OUT_DIR.mkdir(parents=True, exist_ok=True)
PORT = 9229


async def cdp_send(ws, method, params=None, msg_id_box=None):
    msg_id_box[0] += 1
    mid = msg_id_box[0]
    await ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
    while True:
        raw = await ws.recv()
        data = json.loads(raw)
        if data.get("id") == mid:
            if "error" in data:
                raise RuntimeError(f"CDP {method} error: {data['error']}")
            return data.get("result", {})


async def evaluate(ws, expr, mid):
    res = await cdp_send(ws, "Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True}, mid)
    if "exceptionDetails" in res:
        raise RuntimeError(f"JS Exception: {res['exceptionDetails']}")
    return res.get("result", {}).get("value")


async def run():
    proc = subprocess.Popen([
        CHROME,
        "--headless=new",
        f"--remote-debugging-port={PORT}",
        "--window-size=1440,900",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--user-data-dir=" + str(OUT_DIR / "chrome_rep_profile"),
        "http://127.0.0.1:5000/workspace",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    try:
        for _ in range(30):
            try:
                tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json").read().decode())
                page = next((t for t in tabs if t["type"] == "page"), None)
                if page:
                    break
            except Exception:
                time.sleep(0.3)
        else:
            raise RuntimeError("Chrome CDP did not start")

        async with websockets.connect(page["webSocketDebuggerUrl"], max_size=50_000_000) as ws:
            mid = [0]
            await cdp_send(ws, "Page.enable", {}, mid)
            await cdp_send(ws, "Runtime.enable", {}, mid)
            await cdp_send(ws, "Network.enable", {}, mid)
            await cdp_send(ws, "Emulation.setDeviceMetricsOverride", {
                "width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False
            }, mid)

            # Wait for workspace to load samples
            for _ in range(40):
                ready = await evaluate(ws, "document.getElementById('rxSampleSelect') && document.getElementById('rxSampleSelect').options.length > 1", mid)
                if ready:
                    break
                await asyncio.sleep(0.25)

            # Select IDRiD_0001 and trigger analysis
            await evaluate(ws, """
                (function() {
                    const sel = document.getElementById('rxSampleSelect');
                    sel.value = 'IDRiD_0001.jpg';
                    sel.dispatchEvent(new Event('change', { bubbles: true }));
                })()
            """, mid)
            await asyncio.sleep(0.8)
            await evaluate(ws, "document.getElementById('rxAnalyzeBtn').click()", mid)

            # Wait for results view
            for _ in range(120):
                done = await evaluate(ws, "document.body.classList.contains('rx-state-results')", mid)
                if done:
                    break
                await asyncio.sleep(0.5)
            else:
                raise RuntimeError("Analysis did not finish in time")

            # Reset counter by navigating directly to /report and counting any analyze calls
            analyze_calls = 0
            await evaluate(ws, "window.__origFetch = window.fetch; window.__anaCalls = 0;", mid)
            await cdp_send(ws, "Page.navigate", {"url": "http://127.0.0.1:5000/report"}, mid)
            for _ in range(40):
                raw_visible = await evaluate(ws, "document.getElementById('rxReportSheet') && document.getElementById('rxReportSheet').classList.contains('is-visible')", mid)
                if raw_visible:
                    break
                await asyncio.sleep(0.25)
            await asyncio.sleep(0.8)

            # 1. DOM & Content Audit
            audit = await evaluate(ws, """
                (function() {
                    const txt = document.getElementById('rxReportSheet').innerText;
                    const secNums = Array.from(document.querySelectorAll('.rx-rep-sec-num')).map(e => e.textContent.trim());
                    const interp = document.getElementById('rxRepInterpText')?.textContent || '';
                    const recs = Array.from(document.querySelectorAll('#rxRepRecommendations li')).map(e => e.textContent).join(' | ');
                    const bannedRecTerms = ['anti-VEGF', 'Aflibercept', 'Ranibizumab', 'laser', 'Panretinal', 'PRP', 'HbA1c'];
                    const foundBannedRecs = bannedRecTerms.filter(t => (interp + ' ' + recs).toLowerCase().includes(t.toLowerCase()));
                    const figCount = document.querySelectorAll('.rx-rep-img-row figure').length;
                    const svgRects = document.querySelectorAll('#rxRepLesionSvg rect').length;
                    const tableRows = document.querySelectorAll('#rxRepCandidatesTable tr').length;
                    const drRows = document.querySelectorAll('#rxRepDrTable tr').length;
                    return {
                        secNums,
                        hasReturnToWorkspace: document.body.innerText.includes('Return to Workspace'),
                        hasSessionLabel: txt.toLowerCase().includes('session:'),
                        hasAutonomous: txt.includes('Autonomous Medical Research System'),
                        hasHardcodedFov: txt.includes('50° Digital Fundus'),
                        hasUndefinedOrNaN: /\\bundefined\\b|\\bNaN\\b/.test(txt),
                        foundBannedRecs,
                        figCount,
                        svgBoxes: svgRects / 2,
                        tableRows,
                        drRows,
                        caseId: document.getElementById('rxRepCaseId')?.textContent,
                        resolution: document.getElementById('rxRepResolution')?.textContent,
                        format: document.getElementById('rxRepFormat')?.textContent,
                        policy: document.getElementById('rxRepPolicy')?.textContent,
                        thresholds: document.getElementById('rxRepThresholds')?.textContent,
                        lesionCount: document.getElementById('rxRepLesionCount')?.textContent,
                        lesionArea: document.getElementById('rxRepLesionArea')?.textContent,
                        lesionOtsu: document.getElementById('rxRepLesionOtsu')?.textContent,
                        sumDr: document.getElementById('rxRepSumDr')?.textContent,
                        sumDme: document.getElementById('rxRepSumDmeScore')?.textContent,
                        version: document.getElementById('rxRepModelVersion')?.textContent,
                        analysisId: document.getElementById('rxRepAuditAnalysisId')?.textContent,
                        footerBrand: document.querySelector('.rx-rep-doc-footer-brand')?.textContent,
                        sw: document.documentElement.scrollWidth,
                        cw: document.documentElement.clientWidth
                    };
                })()
            """, mid)
            print("=== 1. Report DOM & Content Audit ===")
            print(json.dumps(audit, indent=2))

            assert audit["secNums"] == ["01", "02", "03", "04", "05", "06", "07", "08"], "Missing sections"
            assert not audit["hasReturnToWorkspace"], "Found Return to Workspace"
            assert not audit["hasSessionLabel"], "Found sessionId in report"
            assert not audit["hasAutonomous"], "Found Autonomous Medical Research System"
            assert not audit["hasHardcodedFov"], "Found hardcoded 50° FOV"
            assert not audit["hasUndefinedOrNaN"], "Found undefined or NaN"
            assert audit["foundBannedRecs"] == [], f"Found banned prescriptive terms: {audit['foundBannedRecs']}"
            assert audit["figCount"] == 3, "Expected exactly 3 explainability images"
            assert audit["drRows"] == 5, "Expected 5 DR rows"
            assert audit["sw"] == audit["cw"], "Horizontal overflow on desktop"

            # 2. Full-page Desktop Screenshot (top + full beyond viewport)
            shot_top = await cdp_send(ws, "Page.captureScreenshot", {"format": "png"}, mid)
            (OUT_DIR / "report_1440_top.png").write_bytes(base64.b64decode(shot_top["data"]))

            metrics = await cdp_send(ws, "Page.getLayoutMetrics", {}, mid)
            cs = metrics["contentSize"]
            shot_full = await cdp_send(ws, "Page.captureScreenshot", {
                "format": "png",
                "captureBeyondViewport": True,
                "clip": {"x": 0, "y": 0, "width": cs["width"], "height": cs["height"], "scale": 1}
            }, mid)
            (OUT_DIR / "report_1440_full.png").write_bytes(base64.b64decode(shot_full["data"]))

            # 3. Verify JSON Export payload directly
            exported = await evaluate(ws, """
                (function() {
                    let captured = null;
                    const origCreate = URL.createObjectURL;
                    const origClick = HTMLAnchorElement.prototype.click;
                    URL.createObjectURL = (blob) => {
                        captured = blob;
                        return 'blob:mock';
                    };
                    HTMLAnchorElement.prototype.click = function() {};
                    document.getElementById('rxExportJsonBtn').click();
                    URL.createObjectURL = origCreate;
                    HTMLAnchorElement.prototype.click = origClick;
                    return captured ? captured.text() : null;
                })()
            """, mid)
            exp_obj = json.loads(exported)
            print("\n=== 2. Exported JSON Verification ===")
            print("Keys:", list(exp_obj.keys()))
            assert "sessionId" not in exp_obj and "session_id" not in exp_obj, "sessionId leaked in JSON!"
            assert "images" not in exp_obj, "Base64 images leaked in JSON!"
            assert exp_obj["model_specifications"]["original_size_only_metrics"] is None
            print("Thresholds:", exp_obj["examination_metadata"]["applied_thresholds"])
            print("Candidates:", exp_obj["lesion_localization"]["num_candidates"])

            # 4. Generate real A4 PDF via Print stylesheet
            pdf_res = await cdp_send(ws, "Page.printToPDF", {
                "landscape": False,
                "printBackground": True,
                "preferCSSPageSize": True,
            }, mid)
            pdf_bytes = base64.b64decode(pdf_res["data"])
            pdf_path = OUT_DIR / "report_test.pdf"
            pdf_path.write_bytes(pdf_bytes)
            print(f"\n=== 3. A4 PDF Export === Wrote {len(pdf_bytes):,} bytes to {pdf_path}")
            import pypdf
            reader = pypdf.PdfReader(str(pdf_path))
            print(f"PDF Pages: {len(reader.pages)}")
            for i, pg in enumerate(reader.pages):
                ptxt = pg.extract_text() or ""
                has_secs = [s for s in ["01", "02", "03", "04", "05", "06", "07", "08"] if f"{s} " in ptxt]
                print(f"  Page {i+1}: chars={len(ptxt)}, mediaBox={pg.mediabox.width:.0f}x{pg.mediabox.height:.0f}pt, sections_found={has_secs}, has_nav={('Overview' in ptxt and 'New Analysis' in ptxt)}")

            # 5. Mobile 390x844 overflow check
            await cdp_send(ws, "Emulation.setDeviceMetricsOverride", {
                "width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True
            }, mid)
            await asyncio.sleep(0.4)
            mob = await evaluate(ws, "({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, sh: document.documentElement.scrollHeight})", mid)
            print("\n=== 4. Mobile 390x844 ===", mob)
            assert mob["sw"] <= 390, f"Mobile horizontal overflow: {mob}"

            shot_mob = await cdp_send(ws, "Page.captureScreenshot", {"format": "png"}, mid)
            (OUT_DIR / "report_390_mobile.png").write_bytes(base64.b64decode(shot_mob["data"]))

            print("\nALL REPORT VERIFICATION ASSERTIONS PASSED!")

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    asyncio.run(run())
