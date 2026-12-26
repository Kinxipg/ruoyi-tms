#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""验证 PRD 5.1.1 登录页《用户协议》《隐私协议》入口在 375px 真浏览器渲染并可点击弹窗。"""
import base64
import json
import subprocess
import time
from pathlib import Path

import requests
import websocket

ROOT = Path(__file__).resolve().parents[1]
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9356
SHOT = ROOT / "docs" / "screenshots" / "app-login-375.png"

proc = subprocess.Popen(
    [EDGE, "--headless=new", "--disable-gpu", f"--remote-debugging-port={PORT}",
     f"--user-data-dir={ROOT / '_tmp' / 'edge-login-375'}", "--no-first-run", "about:blank"],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
)
try:
    for _ in range(40):
        try:
            tabs = requests.get(f"http://127.0.0.1:{PORT}/json", timeout=2).json()
            page = next(t for t in tabs if t.get("type") == "page")
            break
        except Exception:
            time.sleep(0.3)
    ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=30)
    cid = 0

    def cdp(method, params=None):
        nonlocal_holder[0] += 1
        my_id = nonlocal_holder[0]
        ws.send(json.dumps({"id": my_id, "method": method, "params": params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get("id") == my_id:
                return m.get("result") or {}

    nonlocal_holder = [0]

    def js(expr):
        r = cdp("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        return (r.get("result") or {}).get("value")

    cdp("Page.enable")
    cdp("Runtime.enable")
    cdp("Emulation.setDeviceMetricsOverride", {"width": 375, "height": 812, "deviceScaleFactor": 1, "mobile": True})
    cdp("Page.navigate", {"url": "http://localhost:8091/#/pages/login"})
    time.sleep(6)
    js("localStorage.clear(); sessionStorage.clear();")
    cdp("Page.navigate", {"url": "http://localhost:8091/#/pages/login"})
    time.sleep(6)

    txt = js("document.body.innerText") or ""
    has_u = "用户协议" in txt
    has_p = "隐私协议" in txt
    clicked = js("""(() => {
      const nodes = Array.from(document.querySelectorAll('.agreement-link'));
      if (!nodes.length) return false;
      nodes[0].click();
      return true;
    })()""")
    time.sleep(1)
    modal_txt = js("document.body.innerText") or ""
    modal_ok = "本工作台仅供授权承运商" in modal_txt
    r = cdp("Page.captureScreenshot", {"format": "png"})
    SHOT.write_bytes(base64.b64decode(r["data"]))
    ws.close()
    ok = has_u and has_p and clicked and modal_ok
    print(json.dumps({"userAgreement": has_u, "privacyAgreement": has_p, "clicked": clicked, "modalOk": modal_ok, "screenshot": str(SHOT)}, ensure_ascii=False))
    print("RESULT:", "PASS" if ok else "FAIL")
finally:
    proc.terminate()
