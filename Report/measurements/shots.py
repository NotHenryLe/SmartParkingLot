#!/usr/bin/env python3
"""The screenshots of the report, taken from the throwaway stack with a headless Chrome.

    python Report/measurements/shots.py        # after stack.py up --frontend, e07_photos.py and the mock

Logs in over the API with the stack's own generated password, puts the tokens where the page keeps them
and saves each page as Report/figures/ui-<name>.png. Chrome gets its own empty profile, removed at the end.
"""

import base64
import json
import subprocess
import sys
import tempfile
import time
import urllib.request

import common
import httpx
import stack
from websockets.sync.client import connect

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PORT = 40999
PAGES = {
    "board": ("/board", 1600, 900), "live": ("/admin", 1500, 1330), "review": ("/admin/review", 1500, 760),
    "sessions": ("/admin/sessions", 1500, 860), "comparison": ("/admin/comparison", 1500, 1000),
    "analytics": ("/admin/analytics", 1500, 1000), "recognition": ("/admin/recognition", 1500, 980),
}

#: Chooses "closed" in the status filter the way React notices it.
CLOSED_ONLY = """(() => {
  const s = [...document.querySelectorAll('select')].find(x => [...x.options].some(o => o.value === 'closed'));
  Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(s, 'closed');
  s.dispatchEvent(new Event('change', {bubbles: true}));
})()"""


class Page:
    def __init__(self) -> None:
        for _ in range(50):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=2))
                break
            except OSError:
                time.sleep(0.2)
        self.ws = connect(next(t for t in tabs if t["type"] == "page")["webSocketDebuggerUrl"], max_size=None)
        self.n = 0

    def call(self, method: str, **params) -> dict:
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while (answer := json.loads(self.ws.recv(timeout=60))).get("id") != self.n:
            pass
        if "error" in answer:
            raise RuntimeError(f"{method}: {answer['error']}")
        return answer["result"]


def main() -> int:
    names = sys.argv[1:] or list(PAGES)
    s = stack.state()
    web = f"http://localhost:{stack.PORTS['FRONTEND_PORT']}"
    login = httpx.post(s["api"] + "/api/v1/auth/login", json={
        "username": s["admin_username"], "password": s["admin_password"]}).raise_for_status().json()
    user = httpx.get(s["api"] + "/api/v1/auth/me", headers={"Authorization": f"Bearer {login['access_token']}"}).json()
    kept = {"spl.access": login["access_token"], "spl.refresh": login["refresh_token"], "spl.user": json.dumps(user)}
    script = ";".join(f"localStorage.setItem({json.dumps(k)}, {json.dumps(v)})" for k, v in kept.items())
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        chrome = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={PORT}", "--hide-scrollbars",
                                   "--no-first-run", f"--user-data-dir={profile}", "--remote-allow-origins=*", "about:blank"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            page = Page()
            page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light"}])
            page.call("Page.navigate", url=web + "/login")
            time.sleep(3)
            page.call("Runtime.evaluate", expression=script)
            for name in names:
                path, width, height = PAGES[name]
                page.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1.5, mobile=False)
                page.call("Page.navigate", url=web + path)
                time.sleep(5)
                if name == "sessions":  # the vehicles that have left: only these have an exit and a fee
                    page.call("Runtime.evaluate", expression=CLOSED_ONLY)
                time.sleep(3)
                shot = page.call("Page.captureScreenshot", format="png")["data"]
                out = common.HERE.parent / "figures" / f"ui-{name}.png"
                out.write_bytes(base64.b64decode(shot))
                print(out.name, flush=True)
            page.call("Browser.close")
        finally:
            try:
                chrome.wait(10)
            except subprocess.TimeoutExpired:
                chrome.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
