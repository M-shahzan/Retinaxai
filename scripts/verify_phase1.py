"""RetinaXAI Phase 1 Verification Suite.

Tests:
1. All 5 page routes return HTTP 200 and expected HTML structures.
2. All static CSS and JS assets return HTTP 200.
3. Backend API endpoints (/api/status, /api/samples, /api/sample-image) return HTTP 200 with proper schema.
4. User correction compliance checks (no ISO/fake hospitals/doctor signatures, DME Risk Detected phrasing, activation-derived lesion labeling).
"""

import json
import sys
from pathlib import Path

# Ensure root in path
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.server import app, init_model

passed_tests = 0
failed_tests = 0


def assert_test(condition: bool, description: str):
    global passed_tests, failed_tests
    if condition:
        print(f"  [PASS] {description}")
        passed_tests += 1
    else:
        print(f"  [FAIL] {description}")
        failed_tests += 1


def run_verification():
    print("=" * 60)
    print("RetinaXAI Phase 1 Verification Test Suite")
    print("=" * 60)

    # Use Flask test client
    client = app.test_client()

    print("\n--- 1. Page Routes Verification ---")
    page_routes = [
        ("/", "RetinaXAI — Precision Retinal Intelligence Platform", "rxNavbarContainer"),
        ("/workspace", "Retinal Analysis Workspace", "rxDropzone"),
        ("/explainability", "Visual Explainability & Grad-CAM Attention", "rxQuadGrid"),
        ("/lesions", "Lesion Candidate Analysis", "rxCandidatesTableBody"),
        ("/report", "RetinaXAI Retinal Image Analysis Report", "rxReportSheet"),
    ]

    for route, expected_title_phrase, expected_element_id in page_routes:
        resp = client.get(route)
        assert_test(resp.status_code == 200, f"Route '{route}' returns HTTP 200")
        assert_test("text/html" in resp.content_type, f"Route '{route}' content-type is text/html")
        html_text = resp.get_data(as_text=True)
        assert_test(expected_title_phrase in html_text, f"Route '{route}' contains expected title phrase '{expected_title_phrase}'")
        assert_test(expected_element_id in html_text, f"Route '{route}' contains element id '{expected_element_id}'")

    print("\n--- 2. Static Assets Verification ---")
    static_assets = [
        "/css/design-tokens.css",
        "/css/components.css",
        "/css/print.css",
        "/js/analysis-state.js",
        "/js/api-client.js",
        "/js/navigation.js",
        "/js/pages/workspace.js",
        "/js/pages/explainability.js",
        "/js/pages/lesions.js",
        "/js/pages/report.js",
    ]

    for asset in static_assets:
        resp = client.get(asset)
        assert_test(resp.status_code == 200, f"Static asset '{asset}' returns HTTP 200")
        assert_test(len(resp.data) > 0, f"Static asset '{asset}' has non-zero size ({len(resp.data)} bytes)")

    print("\n--- 3. API Contract Regression Verification ---")
    # /api/status
    resp = client.get("/api/status")
    assert_test(resp.status_code == 200, "/api/status returns HTTP 200")
    status_data = resp.get_json()
    assert_test(status_data.get("status") == "online", "Status data has status == 'online'")
    assert_test("device" in status_data, "Status data contains device info")
    assert_test("model" in status_data, "Status data contains model info")

    # /api/samples
    resp = client.get("/api/samples")
    assert_test(resp.status_code == 200, "/api/samples returns HTTP 200")
    samples_data = resp.get_json()
    samples = samples_data.get("samples", [])
    assert_test(len(samples) > 0, f"/api/samples returns {len(samples)} curated sample cases")
    if samples:
        sample0 = samples[0]
        assert_test("id" in sample0 and "filename" in sample0 and "ground_truth" in sample0, "Sample object has required keys")
        sample_file = sample0["filename"]

        # /api/sample-image/<filename>
        img_resp = client.get(f"/api/sample-image/{sample_file}")
        assert_test(img_resp.status_code == 200, f"/api/sample-image/{sample_file} returns HTTP 200")
        assert_test("image/jpeg" in img_resp.content_type, f"/api/sample-image/{sample_file} returns image/jpeg")

    print("\n--- 4. User Corrections & Governance Compliance ---")
    # Check report.html does NOT contain ISO certification, doctor signatures, or fake hospital claims
    report_html = (ROOT / "src" / "web" / "report.html").read_text(encoding="utf-8")
    assert_test("ISO 13485" not in report_html and "ISO" not in report_html, "report.html has NO ISO certification claims")
    assert_test("Physician Signature" not in report_html and "Doctor Signature" not in report_html, "report.html has NO fabricated doctor signatures")
    assert_test("St. Jude" not in report_html and "General Hospital" not in report_html, "report.html has NO fabricated hospital names")
    assert_test("RESEARCH EVALUATION ONLY" in report_html, "report.html has prominent research evaluation notice")

    # Check DME terminology: "DME Risk Detected" and "No DME Risk Detected"
    assert_test("DME Risk Detected" in report_html and "No DME Risk Detected" in report_html, "report.html uses 'DME Risk Detected' / 'No DME Risk Detected'")
    workspace_html = (ROOT / "src" / "web" / "workspace.html").read_text(encoding="utf-8")
    workspace_js = (ROOT / "src" / "web" / "js" / "pages" / "workspace.js").read_text(encoding="utf-8")
    assert_test("DME Risk Detected" in workspace_js and "No DME Risk Detected" in workspace_js, "workspace.js uses approved DME terminology")

    # Check activation-derived lesion labeling
    lesions_html = (ROOT / "src" / "web" / "lesions.html").read_text(encoding="utf-8")
    assert_test("activation-derived" in lesions_html.lower(), "lesions.html clearly labels estimates as activation-derived")

    # Check analysis-state.js implements session-specific isolation, expiration, and request tokens
    state_js = (ROOT / "src" / "web" / "js" / "analysis-state.js").read_text(encoding="utf-8")
    assert_test("getSessionId" in state_js, "analysis-state.js implements tab-scoped session ID")
    assert_test("expiresAt" in state_js, "analysis-state.js implements expiration timestamps")
    assert_test("cleanupStaleRecords" in state_js, "analysis-state.js implements stale record cleanup")
    assert_test("createRequestToken" in state_js and "isRequestActive" in state_js, "analysis-state.js implements request tokens for race condition prevention")

    print("\n" + "=" * 60)
    print(f"Verification Summary: {passed_tests} PASSED, {failed_tests} FAILED")
    print("=" * 60)

    if failed_tests > 0:
        sys.exit(1)


if __name__ == "__main__":
    run_verification()
