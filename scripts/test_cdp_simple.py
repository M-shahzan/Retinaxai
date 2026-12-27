import asyncio
import json
import subprocess
import tempfile
import urllib.request
import websockets

CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

async def test_cdp():
    tmp_dir = tempfile.mkdtemp()
    proc = subprocess.Popen([
        CHROME_PATH,
        "--headless=new",
        "--remote-debugging-port=9222",
        f"--user-data-dir={tmp_dir}",
        "--no-first-run",
        "--no-default-browser-check"
    ])
    try:
        # Wait for CDP endpoint
        await asyncio.sleep(2)
        with urllib.request.urlopen("http://127.0.0.1:9222/json") as res:
            targets = json.loads(res.read().decode())
            print("Chrome targets:", len(targets))
            ws_url = targets[0]["webSocketDebuggerUrl"]
        
        async with websockets.connect(ws_url) as ws:
            # Enable Runtime & Page
            await ws.send(json.dumps({"id": 1, "method": "Page.enable"}))
            await ws.recv()
            await ws.send(json.dumps({"id": 2, "method": "Page.navigate", "params": {"url": "http://127.0.0.1:5000/"}}))
            res = await ws.recv()
            print("Navigate response:", res)
            await asyncio.sleep(1)
            # Evaluate document.title
            await ws.send(json.dumps({"id": 3, "method": "Runtime.evaluate", "params": {"expression": "document.title"}}))
            eval_res = json.loads(await ws.recv())
            print("Title:", eval_res["result"]["result"]["value"])
    finally:
        proc.terminate()
        proc.wait()

asyncio.run(test_cdp())
