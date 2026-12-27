import asyncio
import json
import subprocess
import tempfile
import urllib.request
import websockets

CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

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
                        listener(msg)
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

    async def close(self):
        self._listener_task.cancel()
        await self.ws.close()

async def test():
    tmp_dir = tempfile.mkdtemp()
    proc = subprocess.Popen([
        CHROME_PATH,
        "--headless=new",
        "--remote-debugging-port=9223",
        f"--user-data-dir={tmp_dir}",
        "--no-first-run",
        "--no-default-browser-check"
    ])
    try:
        await asyncio.sleep(2)
        with urllib.request.urlopen("http://127.0.0.1:9223/json") as res:
            targets = json.loads(res.read().decode())
            ws_url = targets[0]["webSocketDebuggerUrl"]

        async with websockets.connect(ws_url) as ws:
            cdp = CDPSession(ws)
            await cdp.send("Page.enable")
            await cdp.send("Page.navigate", {"url": "http://127.0.0.1:5000/"})
            await asyncio.sleep(1.5)
            title = await cdp.evaluate("document.title")
            print("Successfully evaluated document.title:", title)
            await cdp.close()
    finally:
        proc.terminate()
        proc.wait()

asyncio.run(test())
