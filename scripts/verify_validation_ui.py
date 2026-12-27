import asyncio
import base64
import json
import subprocess
import time
from pathlib import Path
import urllib.request
from PIL import Image
import websockets

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
ROOT = Path(r"c:\ms\projects\final year project\retinaxai")
OUT_DIR = Path(r"C:\Users\shahz\.gemini\antigravity\brain\a23305dd-c676-4080-b1b0-0e3c39b77237\scratch")
OUT_DIR.mkdir(parents=True, exist_ok=True)
PORT = 9231


async def cdp_send(ws, method, params=None, mid=None):
    mid[0] += 1
    m = mid[0]
    await ws.send(json.dumps({"id": m, "method": method, "params": params or {}}))
    while True:
        data = json.loads(await ws.recv())
        if data.get("id") == m:
            if "error" in data:
                raise RuntimeError(f"CDP {method} error: {data['error']}")
            return data.get("result", {})


async def evaluate(ws, expr, mid):
    res = await cdp_send(ws, "Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True}, mid)
    return res.get("result", {}).get("value")


async def run():
    # Wait for server to come up
    for _ in range(40):
        try:
            urllib.request.urlopen("http://127.0.0.1:5000/api/status", timeout=2)
            break
        except Exception:
            time.sleep(0.5)
    else:
        raise RuntimeError("Flask server did not start on port 5000")

    # Create a tiny invalid blue non-retinal test image
    bad_img = OUT_DIR / "invalid_blue_test.png"
    Image.new("RGB", (300, 300), (40, 120, 220)).save(bad_img)

    proc = subprocess.Popen([
        CHROME,
        "--headless=new",
        f"--remote-debugging-port={PORT}",
        "--window-size=1440,900",
        "--disable-gpu",
        "--no-first-run",
        "--user-data-dir=" + str(OUT_DIR / "chrome_val_profile"),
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
            await cdp_send(ws, "DOM.enable", {}, mid)
            await cdp_send(ws, "Emulation.setDeviceMetricsOverride", {
                "width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False
            }, mid)

            await asyncio.sleep(1.2)

            # 1. Valid image preview (READY highlighted banner)
            doc = await cdp_send(ws, "DOM.getDocument", {}, mid)
            node = await cdp_send(ws, "DOM.querySelector", {"nodeId": doc["root"]["nodeId"], "selector": "#rxFileInput"}, mid)
            await cdp_send(ws, "DOM.setFileInputFiles", {
                "nodeId": node["nodeId"],
                "files": [str(ROOT / "data" / "raw" / "IDRiD" / "Test" / "images" / "IDRiD_0001.jpg")]
            }, mid)
            await asyncio.sleep(0.8)
            ready_info = await evaluate(ws, "({txt: document.getElementById('rxPreviewStatusText')?.innerText, cls: document.getElementById('rxPreviewStatus')?.className, cardCls: document.getElementById('rxUploadPreview')?.className})", mid)
            print("=== 1. Ready State ===", ready_info)
            shot1 = await cdp_send(ws, "Page.captureScreenshot", {"format": "png"}, mid)
            (OUT_DIR / "validation_ready.png").write_bytes(base64.b64decode(shot1["data"]))

            # 2. Invalid non-retinal blue image -> Run Analysis -> Simplified & highlighted INVALID banner
            doc = await cdp_send(ws, "DOM.getDocument", {}, mid)
            node = await cdp_send(ws, "DOM.querySelector", {"nodeId": doc["root"]["nodeId"], "selector": "#rxFileInput"}, mid)
            await cdp_send(ws, "DOM.setFileInputFiles", {
                "nodeId": node["nodeId"],
                "files": [str(bad_img)]
            }, mid)
            await asyncio.sleep(0.6)
            await evaluate(ws, "document.getElementById('rxAnalyzeBtn').click()", mid)
            for _ in range(40):
                await asyncio.sleep(0.3)
                is_err = await evaluate(ws, "document.getElementById('rxPreviewStatus')?.classList.contains('is-error') && document.body.classList.contains('rx-state-upload')", mid)
                if is_err:
                    break
            await asyncio.sleep(0.4)
            err_info = await evaluate(ws, "({txt: document.getElementById('rxPreviewStatusText')?.innerText, cls: document.getElementById('rxPreviewStatus')?.className, cardCls: document.getElementById('rxUploadPreview')?.className, btnDisabled: document.getElementById('rxAnalyzeBtn')?.disabled})", mid)
            print("=== 2. Invalid State ===", err_info)
            assert err_info["btnDisabled"] is True
            assert "hemoglobin" not in err_info["txt"].lower()
            assert "r/b ratio" not in err_info["txt"].lower()

            shot2 = await cdp_send(ws, "Page.captureScreenshot", {"format": "png"}, mid)
            (OUT_DIR / "validation_invalid.png").write_bytes(base64.b64decode(shot2["data"]))
            print("ALL VALIDATION UI CHECKS PASSED!")

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    asyncio.run(run())
