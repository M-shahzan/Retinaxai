"""RetinaXAI Comprehensive Browser-Level Verification Suite.

Automates actual browser execution in Chrome via Chrome DevTools Protocol (CDP)
for all 13 test scenarios specified in Phase 1 verification requirements.
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
import websockets

CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BASE_URL = "http://127.0.0.1:5000"
ROOT = Path(__file__).resolve().parent.parent

results = []

class CDPSession:
    def __init__(self, ws):
        self.ws = ws
        self.msg_id = 0
        self.pending = {}
        self.event_listeners = []
        self._listener_task = asyncio.create_task(self._listen())

    async def _listen(self):
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                if "id" in msg and msg["id"] in self.pending:
                    fut = self.pending.pop(msg["id"])
                    if not fut.done():
                        fut.set_result(msg)
                elif "method" in msg:
                    for listener in self.event_listeners:
                        try:
                            listener(msg)
                        except Exception:
                            pass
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
            "awaitPromise": await_promise
        })
        result_obj = res.get("result", {})
        if result_obj.get("subtype") == "error":
            raise RuntimeError(f"JS Error: {result_obj.get('description')}")
        return result_obj.get("value")

    async def navigate(self, url, wait_seconds=1.5):
        await self.send("Page.navigate", {"url": url})
        await asyncio.sleep(wait_seconds)

    async def reload(self, wait_seconds=1.5):
        await self.send("Page.reload")
        await asyncio.sleep(wait_seconds)

    async def close(self):
        self._listener_task.cancel()
        await self.ws.close()


def record_result(scenario_num, name, expected, actual, passed, bug=None):
    results.append({
        "scenario": scenario_num,
        "name": name,
        "expected": expected,
        "actual": actual,
        "status": "PASS" if passed else "FAIL",
        "bug": bug or "None"
    })
    status_str = "[PASS]" if passed else "[FAIL]"
    print(f"\n{status_str} Scenario {scenario_num}: {name}")
    print(f"       Expected: {expected}")
    print(f"       Actual:   {actual}")
    if bug:
        print(f"       Bug:      {bug}")


async def run_browser_tests():
    print("=" * 70)
    print("RetinaXAI Browser-Level Automated Test Execution")
    print("=" * 70)

    # Verify Flask is up
    try:
        with urllib.request.urlopen(f"{BASE_URL}/api/status") as res:
            pass
    except Exception as e:
        print(f"[!] Error: Flask server is not reachable at {BASE_URL}: {e}")
        sys.exit(1)

    tmp_dir = tempfile.mkdtemp()
    port = 9226
    chrome_proc = subprocess.Popen([
        CHROME_PATH,
        "--headless=new",
        f"--remote-debugging-port={port}",
        f"--user-data-dir={tmp_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-gpu",
        f"{BASE_URL}/workspace"
    ])

    try:
        await asyncio.sleep(2.5)

        # Connect to browser target with type == page
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json") as res:
            targets = json.loads(res.read().decode())
            page_target = next(t for t in targets if t.get("type") == "page")
            ws_url = page_target["webSocketDebuggerUrl"]

        ws = await websockets.connect(ws_url, max_size=50 * 1024 * 1024)
        cdp = CDPSession(ws)
        await cdp.send("Page.enable")
        await cdp.send("Runtime.enable")
        await cdp.send("Network.enable")

        # Network request tracker
        api_analyze_requests = []
        def on_network_request(msg):
            if msg.get("method") == "Network.requestWillBeSent":
                req_url = msg.get("params", {}).get("request", {}).get("url", "")
                if "/api/analyze" in req_url:
                    api_analyze_requests.append(req_url)

        cdp.event_listeners.append(on_network_request)

        # -------------------------------------------------------------
        # Scenario 1: Upload a valid retinal image and complete inference
        # -------------------------------------------------------------
        # Wait for samples to populate in rxSampleSelect
        await cdp.evaluate("""
            new Promise((resolve) => {
                const check = () => {
                    const select = document.getElementById('rxSampleSelect');
                    if (select && select.options.length > 1) {
                        select.value = 'IDRiD_0001.jpg';
                        select.dispatchEvent(new Event('change'));
                        resolve(true);
                    } else {
                        setTimeout(check, 50);
                    }
                };
                check();
            })
        """, await_promise=True)
        await asyncio.sleep(0.5)

        # Click analyze button
        await cdp.evaluate("document.getElementById('rxAnalyzeBtn').click()")
        
        # Poll for completion (up to 30 seconds)
        analysis_done = False
        for _ in range(60):
            await asyncio.sleep(0.5)
            has_analysis = await cdp.evaluate("AnalysisState.hasActiveAnalysis()")
            if has_analysis:
                analysis_done = True
                break

        case_id = await cdp.evaluate("document.getElementById('rxCaseIdBadge').textContent")
        dr_text = await cdp.evaluate("document.getElementById('rxDrGradeLabel').textContent")
        dme_text = await cdp.evaluate("document.getElementById('rxDmeLabel').textContent")
        active_analysis_id = await cdp.evaluate("AnalysisState.get().then(s => s ? s.analysisId : null)", await_promise=True)

        s1_pass = analysis_done and "IDRiD_0001" in case_id and "Moderate NPDR" in dr_text and dme_text == "DME Risk Detected"
        record_result(
            1, "Upload valid retinal image & complete inference",
            "Inference completes with Case ID: IDRiD_0001, DR: Moderate NPDR, DME: DME Risk Detected, images stored",
            f"Done={analysis_done}, Case={case_id}, DR={dr_text}, DME={dme_text}, AnalysisId={active_analysis_id}",
            s1_pass
        )

        # -------------------------------------------------------------
        # Scenario 2: Navigate from Workspace to Explainability, Lesions, Report
        # -------------------------------------------------------------
        await cdp.navigate(f"{BASE_URL}/explainability", wait_seconds=1.5)
        exp_empty_disp = await cdp.evaluate("document.getElementById('rxExpEmpty').style.display")
        exp_content_disp = await cdp.evaluate("document.getElementById('rxExpContent').style.display")
        s2_exp = exp_empty_disp == "none" and exp_content_disp == "flex"

        await cdp.navigate(f"{BASE_URL}/lesions", wait_seconds=1.5)
        les_empty_disp = await cdp.evaluate("document.getElementById('rxLesionEmpty').style.display")
        les_content_disp = await cdp.evaluate("document.getElementById('rxLesionContent').style.display")
        s2_les = les_empty_disp == "none" and les_content_disp == "flex"

        await cdp.navigate(f"{BASE_URL}/report", wait_seconds=1.5)
        rep_empty_disp = await cdp.evaluate("document.getElementById('rxReportEmpty').style.display")
        rep_sheet_disp = await cdp.evaluate("document.getElementById('rxReportSheet').style.display")
        s2_rep = rep_empty_disp == "none" and rep_sheet_disp == "block"

        s2_pass = s2_exp and s2_les and s2_rep
        record_result(
            2, "Navigate from Workspace to Explainability, Lesions, and Report",
            "Each page displays active analysis content and hides empty state fallback",
            f"Explainability={exp_content_disp}, Lesions={les_content_disp}, Report={rep_sheet_disp}",
            s2_pass
        )

        # -------------------------------------------------------------
        # Scenario 3: Confirm all pages display results from the same analysis
        # -------------------------------------------------------------
        rep_analysis_id = await cdp.evaluate("AnalysisState.get().then(s => s ? s.analysisId : null)", await_promise=True)
        rep_dr = await cdp.evaluate("document.getElementById('rxRepDrGrade').textContent")
        rep_dme = await cdp.evaluate("document.getElementById('rxRepDmeStatus').textContent")

        await cdp.navigate(f"{BASE_URL}/explainability", wait_seconds=1.0)
        exp_analysis_id = await cdp.evaluate("AnalysisState.get().then(s => s ? s.analysisId : null)", await_promise=True)

        await cdp.navigate(f"{BASE_URL}/lesions", wait_seconds=1.0)
        les_analysis_id = await cdp.evaluate("AnalysisState.get().then(s => s ? s.analysisId : null)", await_promise=True)

        s3_pass = (active_analysis_id == exp_analysis_id == les_analysis_id == rep_analysis_id) and ("Moderate NPDR" in rep_dr) and (rep_dme == "DME Risk Detected")
        record_result(
            3, "Confirm all pages display results from same analysis",
            f"analysisId is identical across all pages ({active_analysis_id}) with consistent diagnosis",
            f"Workspace={active_analysis_id}, Exp={exp_analysis_id}, Lesions={les_analysis_id}, Report={rep_analysis_id}, RepDME={rep_dme}",
            s3_pass
        )

        # -------------------------------------------------------------
        # Scenario 4: Confirm navigation does not trigger additional inference requests
        # -------------------------------------------------------------
        api_analyze_requests.clear()
        # Navigate through all pages
        await cdp.navigate(f"{BASE_URL}/workspace", wait_seconds=1.0)
        await cdp.navigate(f"{BASE_URL}/explainability", wait_seconds=1.0)
        await cdp.navigate(f"{BASE_URL}/lesions", wait_seconds=1.0)
        await cdp.navigate(f"{BASE_URL}/report", wait_seconds=1.0)
        await cdp.navigate(f"{BASE_URL}/workspace", wait_seconds=1.0)

        nav_requests_count = len(api_analyze_requests)
        s4_pass = (nav_requests_count == 0)
        record_result(
            4, "Navigation does not trigger additional inference requests",
            "0 requests sent to /api/analyze during inter-page navigation",
            f"{nav_requests_count} requests to /api/analyze intercepted",
            s4_pass
        )

        # -------------------------------------------------------------
        # Scenario 5: Refresh each analysis-dependent page & verify restoration
        # -------------------------------------------------------------
        # Refresh on /workspace
        await cdp.navigate(f"{BASE_URL}/workspace", wait_seconds=1.0)
        await cdp.reload(wait_seconds=1.5)
        ws_restored = await cdp.evaluate("AnalysisState.hasActiveAnalysis() && document.getElementById('rxWorkspaceResults').style.display === 'flex'")

        # Refresh on /explainability
        await cdp.navigate(f"{BASE_URL}/explainability", wait_seconds=1.0)
        await cdp.reload(wait_seconds=1.5)
        exp_restored = await cdp.evaluate("AnalysisState.hasActiveAnalysis() && document.getElementById('rxExpContent').style.display === 'flex'")

        # Refresh on /lesions
        await cdp.navigate(f"{BASE_URL}/lesions", wait_seconds=1.0)
        await cdp.reload(wait_seconds=1.5)
        les_restored = await cdp.evaluate("AnalysisState.hasActiveAnalysis() && document.getElementById('rxLesionContent').style.display === 'flex'")

        # Refresh on /report
        await cdp.navigate(f"{BASE_URL}/report", wait_seconds=1.0)
        await cdp.reload(wait_seconds=1.5)
        rep_restored = await cdp.evaluate("AnalysisState.hasActiveAnalysis() && document.getElementById('rxReportSheet').style.display === 'block'")

        s5_pass = ws_restored and exp_restored and les_restored and rep_restored
        record_result(
            5, "Refresh each analysis-dependent page and verify state restoration",
            "All pages restore analysis state from sessionStorage & IndexedDB upon page refresh",
            f"Workspace={ws_restored}, Explainability={exp_restored}, Lesions={les_restored}, Report={rep_restored}",
            s5_pass
        )

        # -------------------------------------------------------------
        # Scenario 6: Test browser back and forward navigation
        # -------------------------------------------------------------
        # We are on /report. Navigate back to /lesions
        await cdp.evaluate("window.history.back()")
        await asyncio.sleep(1.5)
        les_url = await cdp.evaluate("window.location.pathname")
        les_has_data = await cdp.evaluate("AnalysisState.hasActiveAnalysis() && document.getElementById('rxLesionContent').style.display === 'flex'")

        # Navigate back to /explainability
        await cdp.evaluate("window.history.back()")
        await asyncio.sleep(1.5)
        exp_url = await cdp.evaluate("window.location.pathname")
        exp_has_data = await cdp.evaluate("AnalysisState.hasActiveAnalysis() && document.getElementById('rxExpContent').style.display === 'flex'")

        # Navigate forward to /lesions
        await cdp.evaluate("window.history.forward()")
        await asyncio.sleep(1.5)
        fwd_url = await cdp.evaluate("window.location.pathname")
        fwd_has_data = await cdp.evaluate("AnalysisState.hasActiveAnalysis()")

        s6_pass = (les_has_data and exp_has_data and fwd_has_data and "/lesions" in fwd_url)
        record_result(
            6, "Test browser back and forward navigation",
            "History back and forward navigations retain state seamlessly without degradation",
            f"Back1={les_url} (data={les_has_data}), Back2={exp_url} (data={exp_has_data}), Forward={fwd_url} (data={fwd_has_data})",
            s6_pass
        )

        # -------------------------------------------------------------
        # Scenario 7: Open second independent tab & verify first tab intact
        # -------------------------------------------------------------
        # Create second tab
        create_target_res = await cdp.send("Target.createTarget", {"url": f"{BASE_URL}/workspace"})
        tab2_target_id = create_target_res["targetId"]

        # Get WebSocket URL for Tab 2
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json") as res:
            tab_targets = json.loads(res.read().decode())
            tab2_ws_url = next(t["webSocketDebuggerUrl"] for t in tab_targets if t["id"] == tab2_target_id)

        ws2 = await websockets.connect(tab2_ws_url, max_size=50 * 1024 * 1024)
        cdp2 = CDPSession(ws2)
        await cdp2.send("Page.enable")
        await cdp2.send("Runtime.enable")
        await asyncio.sleep(2.0)

        tab2_has_analysis = await cdp2.evaluate("AnalysisState.hasActiveAnalysis()")
        tab2_empty_disp = await cdp2.evaluate("document.getElementById('rxWorkspaceEmpty').style.display")

        # Now check Tab 1 again
        tab1_has_analysis = await cdp.evaluate("AnalysisState.hasActiveAnalysis()")
        tab1_analysis_id = await cdp.evaluate("AnalysisState.get().then(s => s ? s.analysisId : null)", await_promise=True)
        tab1_img_src = await cdp.evaluate("AnalysisState.get().then(s => Boolean(s && s.images && s.images.original && s.images.original.length > 100))", await_promise=True)

        s7_pass = (tab2_has_analysis is False) and (tab2_empty_disp == "flex") and (tab1_has_analysis is True) and (tab1_img_src is True)
        record_result(
            7, "Open second independent tab and verify first tab remains intact",
            "Tab 2 starts in empty state; Tab 1 analysis, metadata, and IndexedDB images remain 100% intact",
            f"Tab2 hasAnalysis={tab2_has_analysis} (emptyDisp={tab2_empty_disp}), Tab1 hasAnalysis={tab1_has_analysis} (imgIntact={tab1_img_src})",
            s7_pass
        )

        await cdp2.close()
        await cdp.send("Target.closeTarget", {"targetId": tab2_target_id})

        # -------------------------------------------------------------
        # Scenario 8: Reset analysis & verify previous results cleared
        # -------------------------------------------------------------
        await cdp.navigate(f"{BASE_URL}/workspace", wait_seconds=1.5)
        # Click reset button
        await cdp.evaluate("document.getElementById('rxResetBtn').click()")
        await asyncio.sleep(1.0)

        reset_has_analysis = await cdp.evaluate("AnalysisState.hasActiveAnalysis()")
        reset_stored_id = await cdp.evaluate("sessionStorage.getItem('rx_active_analysis_id')")
        reset_empty_disp = await cdp.evaluate("document.getElementById('rxWorkspaceEmpty').style.display")
        reset_res_disp = await cdp.evaluate("document.getElementById('rxWorkspaceResults').style.display")
        
        # Check IndexedDB to verify record was deleted
        idb_record_exists = await cdp.evaluate(f"""
            new Promise((resolve) => {{
                const req = indexedDB.open('RetinaXAI_AnalysisDB', 1);
                req.onsuccess = (e) => {{
                    const db = e.target.result;
                    const tx = db.transaction('analysis_cache', 'readonly');
                    const getReq = tx.objectStore('analysis_cache').get('{active_analysis_id}');
                    getReq.onsuccess = () => resolve(Boolean(getReq.result));
                    getReq.onerror = () => resolve(false);
                }};
                req.onerror = () => resolve(false);
            }})
        """, await_promise=True)

        s8_pass = (reset_has_analysis is False) and (reset_stored_id is None) and (reset_empty_disp == "flex") and (reset_res_disp == "none") and (idb_record_exists is False)
        record_result(
            8, "Reset analysis and verify previous results and images are cleared",
            "AnalysisState cleared, sessionStorage purged, IndexedDB record deleted, empty state restored",
            f"hasAnalysis={reset_has_analysis}, storedId={reset_stored_id}, emptyDisp={reset_empty_disp}, idbExists={idb_record_exists}",
            s8_pass
        )

        # -------------------------------------------------------------
        # Scenario 9: Select different image while running & discard outdated responses
        # -------------------------------------------------------------
        # Create token 1
        t1 = await cdp.evaluate("AnalysisState.createRequestToken()")
        # Immediately create token 2 (superseding token 1)
        t2 = await cdp.evaluate("AnalysisState.createRequestToken()")
        
        # Verify token 1 is inactive and token 2 is active
        t1_active = await cdp.evaluate(f"AnalysisState.isRequestActive({t1})")
        t2_active = await cdp.evaluate(f"AnalysisState.isRequestActive({t2})")

        # Attempt to save with obsolete token 1
        save_res = await cdp.evaluate(f"""
            AnalysisState.save({{ case_id: 'OBSELETE_CASE', diagnosis: {{ dr_grade: 0 }} }}, {t1})
        """, await_promise=True)

        stored_case_after_obsolete = await cdp.evaluate("sessionStorage.getItem('rx_active_analysis_id')")
        s9_pass = (t1_active is False) and (t2_active is True) and (save_res is None) and (stored_case_after_obsolete is None)
        record_result(
            9, "Discard outdated responses when superseded",
            "Obsolete request token is rejected; save() returns null; no corrupted or stale state saved",
            f"token1_active={t1_active}, token2_active={t2_active}, save_res={save_res}, storedId={stored_case_after_obsolete}",
            s9_pass
        )

        # -------------------------------------------------------------
        # Scenario 10: Simulate missing or corrupted IndexedDB records
        # -------------------------------------------------------------
        # Save a valid analysis first
        test_ana_id = await cdp.evaluate("""
            AnalysisState.save({
                case_id: 'CORRUPTION_TEST',
                diagnosis: { dr_grade: 2, dr_label: 'Moderate NPDR', dr_confidence: 88, dme_status: 1, dme_probability: 85 },
                triage: { urgency: 'Referral', explanation: 'Test explanation', recommendations: ['Follow up'] },
                images: { original: 'data:image/jpeg;base64,samplebase64data' }
            })
        """, await_promise=True)

        # Manually clear the IndexedDB store to simulate missing image record
        await cdp.evaluate("""
            new Promise((resolve) => {
                const req = indexedDB.open('RetinaXAI_AnalysisDB', 1);
                req.onsuccess = (e) => {
                    const db = e.target.result;
                    const tx = db.transaction('analysis_cache', 'readwrite');
                    tx.objectStore('analysis_cache').clear();
                    tx.oncomplete = () => resolve(true);
                };
            })
        """, await_promise=True)

        # Retrieve state via get()
        recovered_state = await cdp.evaluate("AnalysisState.get()", await_promise=True)
        recovered_case = recovered_state.get("case_id") if recovered_state else None
        has_original_img = bool(recovered_state.get("images", {}).get("original")) if recovered_state else False

        # Reload workspace to verify page renders metadata without crashing
        await cdp.reload(wait_seconds=1.5)
        ws_no_crash = await cdp.evaluate("document.getElementById('rxWorkspaceResults').style.display === 'flex' && document.getElementById('rxCaseIdBadge').textContent === 'CORRUPTION_TEST'")

        s10_pass = (recovered_case == "CORRUPTION_TEST") and ws_no_crash
        record_result(
            10, "Simulate missing or corrupted IndexedDB records",
            "Gracefully handles missing IDB images, preserves diagnosis metadata, UI renders without crashing",
            f"RecoveredCase={recovered_case}, hasImage={has_original_img}, workspaceRenderedNoCrash={ws_no_crash}",
            s10_pass
        )

        # -------------------------------------------------------------
        # Scenario 11: Verify graceful handling of storage failures & expired records
        # -------------------------------------------------------------
        # Set expiration to past
        await cdp.evaluate("""
            (() => {
                const meta = JSON.parse(sessionStorage.getItem('rx_analysis_metadata'));
                meta.expiresAt = Date.now() - 5000; // Expired 5 seconds ago
                sessionStorage.setItem('rx_analysis_metadata', JSON.stringify(meta));
            })()
        """)
        expired_get = await cdp.evaluate("AnalysisState.get()", await_promise=True)
        expired_cleared = await cdp.evaluate("AnalysisState.hasActiveAnalysis()")

        # Test corrupted JSON handling
        await cdp.evaluate("sessionStorage.setItem('rx_analysis_metadata', '{corrupted json string!!')")
        corrupted_get = await cdp.evaluate("AnalysisState.get()", await_promise=True)
        corrupted_cleared = await cdp.evaluate("AnalysisState.hasActiveAnalysis()")

        s11_pass = (expired_get is None) and (expired_cleared is False) and (corrupted_get is None) and (corrupted_cleared is False)
        record_result(
            11, "Graceful handling of storage failures and expired records",
            "Expired records (expiresAt < now) and corrupted JSON are caught, purged, and safely return null",
            f"ExpiredResult={expired_get} (cleared={expired_cleared}), CorruptedResult={corrupted_get} (cleared={corrupted_cleared})",
            s11_pass
        )

        # -------------------------------------------------------------
        # Scenario 12: Open analysis-dependent pages without active analysis & verify empty states
        # -------------------------------------------------------------
        await cdp.evaluate("AnalysisState.clear()", await_promise=True)

        await cdp.navigate(f"{BASE_URL}/explainability", wait_seconds=1.0)
        e12_exp = await cdp.evaluate("document.getElementById('rxExpEmpty').style.display === 'flex' && document.getElementById('rxExpContent').style.display === 'none'")

        await cdp.navigate(f"{BASE_URL}/lesions", wait_seconds=1.0)
        e12_les = await cdp.evaluate("document.getElementById('rxLesionEmpty').style.display === 'flex' && document.getElementById('rxLesionContent').style.display === 'none'")

        await cdp.navigate(f"{BASE_URL}/report", wait_seconds=1.0)
        e12_rep = await cdp.evaluate("document.getElementById('rxReportEmpty').style.display === 'flex' && document.getElementById('rxReportSheet').style.display === 'none'")

        s12_pass = e12_exp and e12_les and e12_rep
        record_result(
            12, "Open analysis-dependent pages without active analysis",
            "All analysis-dependent pages display clean empty states with callout buttons back to Workspace",
            f"ExplainabilityEmpty={e12_exp}, LesionsEmpty={e12_les}, ReportEmpty={e12_rep}",
            s12_pass
        )

        # -------------------------------------------------------------
        # Scenario 13: Verify Home page does not trigger inference
        # -------------------------------------------------------------
        api_analyze_requests.clear()
        await cdp.navigate(f"{BASE_URL}/", wait_seconds=2.0)
        home_title = await cdp.evaluate("document.title")
        home_nav_count = len(api_analyze_requests)

        s13_pass = (home_nav_count == 0) and ("RetinaXAI" in home_title)
        record_result(
            13, "Home page does not trigger inference",
            "Visiting Home (/) triggers 0 requests to /api/analyze; static demo preview renders without model execution",
            f"Home requests to /api/analyze: {home_nav_count}, Title='{home_title}'",
            s13_pass
        )

        await cdp.close()

    finally:
        chrome_proc.terminate()
        chrome_proc.wait()

    print("\n" + "=" * 70)
    passed_count = sum(1 for r in results if r["status"] == "PASS")
    failed_count = sum(1 for r in results if r["status"] == "FAIL")
    print(f"Total Scenarios: {len(results)} | Passed: {passed_count} | Failed: {failed_count}")
    print("=" * 70)

    # Save results to JSON for verification report
    report_file = ROOT / "outputs" / "browser_verification_report.json"
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"[+] Saved structured report to {report_file}")

    if failed_count > 0:
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(run_browser_tests())
