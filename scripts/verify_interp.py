import asyncio, base64, json, subprocess, tempfile, urllib.request
from pathlib import Path
import websockets

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
OUT = Path(r"C:/Users/shahz/.gemini/antigravity/brain/a23305dd-c676-4080-b1b0-0e3c39b77237/scratch")
SAMPLE = Path(r"c:/ms/projects/final year project/retinaxai/data/raw/IDRiD/Test/images/IDRiD_0001.jpg")


async def run():
    tmp = tempfile.mkdtemp()
    proc = subprocess.Popen([
        CHROME, "--headless=new", "--remote-debugging-port=9246",
        f"--user-data-dir={tmp}", "--no-first-run", "--disable-extensions",
        "--disable-gpu", "http://127.0.0.1:5000/workspace"
    ])
    try:
        await asyncio.sleep(2.2)
        with urllib.request.urlopen("http://127.0.0.1:9246/json") as r:
            ws_url = next(t for t in json.loads(r.read().decode()) if t.get("type") == "page")["webSocketDebuggerUrl"]
        async with websockets.connect(ws_url, max_size=50 * 1024 * 1024) as ws:
            mid = 0

            async def send(m, p=None):
                nonlocal mid
                mid += 1
                await ws.send(json.dumps({"id": mid, "method": m, "params": p or {}}))
                while True:
                    msg = json.loads(await ws.recv())
                    if msg.get("id") == mid:
                        return msg.get("result", {})

            async def ev(expr):
                return (await send("Runtime.evaluate", {"expression": expr, "returnByValue": True})).get("result", {}).get("value")

            await send("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False})
            await send("Page.reload")
            await asyncio.sleep(1.5)
            doc = await send("DOM.getDocument")
            node = await send("DOM.querySelector", {"nodeId": doc["root"]["nodeId"], "selector": "#rxFileInput"})
            await send("DOM.setFileInputFiles", {"nodeId": node["nodeId"], "files": [str(SAMPLE)]})
            await asyncio.sleep(0.5)
            await ev("document.getElementById('rxAnalyzeBtn').click()")
            for _ in range(90):
                await asyncio.sleep(0.4)
                if await ev("document.body.classList.contains('rx-state-results')"):
                    break
            await ev("document.getElementById('rxTabInterpBtn').click()")
            await asyncio.sleep(0.4)
            m1440 = await ev("({sh: document.documentElement.scrollHeight, ch: document.documentElement.clientHeight, hasCam: !!document.getElementById('rxInterpCamImg')})")
            shot1 = await send("Page.captureScreenshot", {"format": "png"})
            (OUT / "interp_1440_clean.png").write_bytes(base64.b64decode(shot1["data"]))
            await send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 720, "deviceScaleFactor": 1, "mobile": False})
            await asyncio.sleep(0.35)
            m1280 = await ev("({sh: document.documentElement.scrollHeight, ch: document.documentElement.clientHeight})")
            shot2 = await send("Page.captureScreenshot", {"format": "png"})
            (OUT / "interp_1280_clean.png").write_bytes(base64.b64decode(shot2["data"]))
            print("1440x900:", m1440)
            print("1280x720:", m1280)
    finally:
        proc.terminate()
        proc.wait()


asyncio.run(run())
