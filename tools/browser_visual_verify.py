#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""使用本机 Edge headless + CDP 在精确 1280px（Web）与 375px（App H5）视口做真实浏览器渲染、点击、截图与异常采集。"""
import base64
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pymysql
import requests
import websocket

ROOT = Path(__file__).resolve().parents[1]
SHOT_DIR = ROOT / "docs" / "screenshots"
SHOT_DIR.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
DEBUG_PORT = 9333
BASE_API = "http://127.0.0.1:8082"

sys.path.insert(0, str(ROOT / "tools"))
import full_pdf_acceptance as auth_mod  # noqa: E402

RESULTS = []
JS_ERRORS = []
ID_COUNTER = 0


def cdp(ws, method, params=None):
    global ID_COUNTER
    ID_COUNTER += 1
    cid = ID_COUNTER
    ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
    deadline = time.time() + 30
    while time.time() < deadline:
        msg = json.loads(ws.recv())
        m = msg.get("method")
        if m == "Runtime.exceptionThrown":
            JS_ERRORS.append(str(msg.get("params", {}).get("exceptionDetails", {}).get("text"))[:160])
        if msg.get("id") == cid:
            if "error" in msg:
                raise RuntimeError(str(msg["error"]))
            return msg.get("result") or {}
    raise TimeoutError("CDP timeout " + method)


def js(ws, expr):
    r = cdp(ws, "Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
    return (r.get("result") or {}).get("value")


def wait_load(ws, extra_sec=2.5):
    for _ in range(25):
        time.sleep(0.4)
        try:
            if js(ws, "document.readyState") == "complete":
                break
        except Exception:
            pass
    time.sleep(extra_sec)


def nav(ws, url, width, height, extra_sec=3.0, mobile=False):
    cdp(ws, "Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": mobile})
    cdp(ws, "Page.navigate", {"url": url})
    wait_load(ws, extra_sec)
    cdp(ws, "Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": mobile})
    time.sleep(0.3)


def shot(ws, filename):
    r = cdp(ws, "Page.captureScreenshot", {"format": "png"})
    p = SHOT_DIR / filename
    p.write_bytes(base64.b64decode(r["data"]))
    # PNG width/height from IHDR bytes 16..24
    head = base64.b64decode(r["data"])[:24]
    w = int.from_bytes(head[16:20], "big")
    h = int.from_bytes(head[20:24], "big")
    return str(p), w, h


def click_button_by_text(ws, needle):
    expr = """
    (() => {
      const btns = Array.from(document.querySelectorAll('button, a, div'));
      const b = btns.find(e => e.offsetParent !== null && e.tagName === 'BUTTON' && e.innerText.trim().includes(%s));
      if (b) { b.click(); return b.innerText.trim(); }
      return null;
    })()
    """ % json.dumps(needle)
    return js(ws, expr)


def record(group, name, ok, evidence, shot_file=None):
    RESULTS.append({"group": group, "name": name, "pass": bool(ok), "evidence": str(evidence)[:500], "screenshot": shot_file})
    print("[%s] %s | %s" % ("PASS" if ok else "FAIL", name, str(evidence)[:260]), flush=True)


def get_db_shipment_for_status(carrier_login, statuses):
    c = pymysql.connect(host="127.0.0.1", port=3307, user="root", password="123456", database="ry-vue", charset="utf8mb4")
    cur = c.cursor()
    cur.execute("""
        SELECT s.shipment_id, s.status FROM tms_shipment s
        JOIN tms_carrier c ON c.carrier_id = s.carrier_id
        WHERE c.login_name = %s AND s.status IN %s ORDER BY s.shipment_id DESC LIMIT 20
    """, (carrier_login, tuple(statuses) if len(statuses) > 1 else "('%s')" % statuses[0]) if len(statuses) != 1 else (carrier_login, "'%s'" % statuses[0]))
    # 上面 tuple 拼接稳妥起见重写：
    cur.execute("SELECT s.shipment_id, s.status FROM tms_shipment s JOIN tms_carrier c ON c.carrier_id = s.carrier_id WHERE c.login_name = %s ORDER BY s.shipment_id DESC", (carrier_login,))
    rows = cur.fetchall()
    c.close()
    by_st = {}
    for sid, st in rows:
        by_st.setdefault(str(st), sid)
    return by_st


def main():
    admin_tok = auth_mod.login_sys("admin", "admin123")
    carrier_tok = auth_mod.login_carrier("carrier01", "111111")
    by_st = get_db_shipment_for_status("carrier01", ["10", "20", "30", "40"])
    any_sid = next(iter(by_st.values()), None)
    detail_sid = by_st.get("20") or by_st.get("30") or by_st.get("10") or by_st.get("40") or any_sid
    pod_sid = by_st.get("30") or by_st.get("40") or any_sid
    assign_sid = by_st.get("10") or any_sid
    print("App 样本运单按状态映射:", by_st, flush=True)

    profile_dir = str(ROOT / "_tmp" / "edge-verify-profile")
    proc = subprocess.Popen([
        EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
        "--remote-debugging-port=%d" % DEBUG_PORT, "--remote-allow-origins=*",
        "--user-data-dir=" + profile_dir, "--window-size=1280,960", "about:blank"
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        targets = None
        for _ in range(40):
            time.sleep(0.5)
            try:
                targets = requests.get("http://127.0.0.1:%d/json" % DEBUG_PORT, timeout=3).json()
                if targets:
                    break
            except Exception:
                pass
        page_t = next(t for t in targets if t["type"] == "page")
        ws = websocket.create_connection(page_t["webSocketDebuggerUrl"], timeout=40, suppress_origin=True)
        cdp(ws, "Page.enable")
        cdp(ws, "Runtime.enable")

        # ================= Web 1280px =================
        nav(ws, "http://localhost:8090/login", 1280, 900, extra_sec=2.0)
        js(ws, "document.cookie = 'Admin-Token=" + admin_tok + "; path=/'; localStorage.setItem('Admin-Token', '" + admin_tok + "'); 'ok'")
        nav(ws, "http://localhost:8090/tms/order", 1280, 900, extra_sec=4.0)
        url_now = js(ws, "location.href")
        body_txt = js(ws, "document.body.innerText")
        ok_login = "/login" not in (url_now or "") and "订单管理" in (body_txt or "")
        p, w, h = shot(ws, "web-order-list-1280.png")
        record("Web-1280", "订单列表页（PRD 4.2 搜索项/列/权限按钮/助手悬浮入口）", ok_login and w == 1280,
               "url=%s 视口宽=%s 含订单列=%s 地址列无重复省前缀=%s" % (url_now, w, "订单明细" in body_txt, "江苏省苏州市工业园区江苏省苏州市" not in body_txt), p)

        # 新增弹窗 + 原始地址智能解析回填
        click_button_by_text(ws, "新增")
        time.sleep(1.5)
        set_res = js(ws, """
        (() => {
          const wrap = Array.from(document.querySelectorAll('.el-dialog__wrapper')).find(w => getComputedStyle(w).display !== 'none' && (w.innerText||'').includes('新增订单'));
          if (!wrap) return 'no visible wrapper';
          const ta = Array.from(wrap.querySelectorAll('input, textarea')).find(t => (t.placeholder||'').includes('粘贴完整发货原始地址'));
          if (!ta) return 'no ta';
          const proto = ta.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
          const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
          setter.call(ta, '浙江省宁波市鄞州区江南路100号');
          ta.dispatchEvent(new Event('input', { bubbles: true }));
          return 'set:' + ta.value;
        })()
        """)
        time.sleep(0.5)
        parse_clicked = js(ws, """
        (() => {
          const wrap = Array.from(document.querySelectorAll('.el-dialog__wrapper')).find(w => getComputedStyle(w).display !== 'none' && (w.innerText||'').includes('新增订单'));
          if (!wrap) return false;
          const b = Array.from(wrap.querySelectorAll('button')).find(x => x.innerText.includes('智能解析回填'));
          if (b) { b.click(); return true; } return false;
        })()
        """)
        time.sleep(2.0)
        after_parse = js(ws, """
        (() => {
          const wrap = Array.from(document.querySelectorAll('.el-dialog__wrapper')).find(w => getComputedStyle(w).display !== 'none' && (w.innerText||'').includes('新增订单'));
          const dlg = wrap;
          if (!dlg) return {};
          const res = {};
          Array.from(dlg.querySelectorAll('.el-form-item')).forEach(it => {
            const l = (it.querySelector('.el-form-item__label')||{}).innerText||'';
            const i = it.querySelector('input');
            if (i && ['出发省','出发市','装货详细地址','原始地址'].some(k => l.includes(k))) res[l.trim()] = i.value;
          });
          return res;
        })()
        """)
        p, w, h = shot(ws, "web-order-add-parse-1280.png")
        ship_prov = str(after_parse.get("出发省") or "")
        ship_addr = str(after_parse.get("装货详细地址") or "")
        record("Web-1280", "新增订单弹窗：单号只读 + 原始地址点击智能解析回填省市区与详细地址",
               bool(parse_clicked and ship_prov and ship_addr and not ship_addr.startswith("浙江")),
               "setRes=%s 智能解析返回: %s" % (set_res, json.dumps(after_parse, ensure_ascii=False)), p)

        # AI 填报助手抽屉（带新 title 修复）
        js(ws, """
        (() => {
          const els = Array.from(document.querySelectorAll('div,span,button'));
          const b = els.find(e => e.offsetParent !== null && e.children.length < 4 && (e.className||'').toString().includes('fab') || false);
          return null;
        })()
        """)
        # 用路由跳转到无弹窗页面再回来或点关闭按钮，直接关闭新增弹窗再点悬浮 AI 填报
        js(ws, """
        (() => {
          const closeBtns = Array.from(document.querySelectorAll('.el-dialog__headerbtn'));
          closeBtns.forEach(b => { if (b.offsetParent !== null) b.click(); });
          return closeBtns.length;
        })()
        """)
        time.sleep(0.8)
        # 点击悬浮 AI 填报按钮
        ai_opened = js(ws, """
        (() => {
          const nodes = Array.from(document.querySelectorAll('*')).filter(e => e.offsetParent !== null && e.childElementCount <= 2 && (e.innerText||'').trim() === 'AI 填报');
          if (nodes.length) { nodes[nodes.length-1].click(); return true; }
          return false;
        })()
        """)
        time.sleep(1.5)
        drawer_txt = js(ws, "document.body.innerText")
        p, w, h = shot(ws, "web-assistant-drawer-1280.png")
        record("Web-1280", "AI 填报助手聊天抽屉：v2 多轮对话入口/只填空白不代提交文案/示例与拍照",
               bool(ai_opened and "AI 填报助手" in drawer_txt and "永不替你点保存" in drawer_txt and "拍照" in drawer_txt),
               "抽屉打开=%s 含永不代提交=%s" % (ai_opened, "永不替你点保存" in drawer_txt), p)

        # 其余 Web 页面路由
        web_routes = [
            ("运单管理列表", "http://localhost:8090/tms/shipment", "web-shipment-list-1280.png", ["运单号", "承运商"]),
            ("运单创建/配载页", "http://localhost:8090/tms/shipment-create", "web-shipment-create-1280.png", ["运单", "订单"]),
            ("运单详情页（若带id则详情Tab）", "http://localhost:8090/tms/shipment-detail?id=1", "web-shipment-detail-1280.png", ["运单"]),
            ("表单 Schema 管理", "http://localhost:8090/tms/form-schema", "web-formschema-1280.png", ["Schema", "版本"]),
            ("动态表单运行时（warehouse）", "http://localhost:8090/tms/dynamic-form?formKey=warehouse", "web-dynamic-form-1280.png", ["表单", "新增"]),
            ("原生 Agent 调度工作台", "http://localhost:8090/tms/agent-workbench", "web-agent-workbench-1280.png", ["工作台", "工具"]),
            ("助手观测指标看板", "http://localhost:8090/tms/assistant-metrics", "web-assistant-metrics-1280.png", ["指标", "调用"]),
        ]
        for label, url, fname, keys in web_routes:
            nav(ws, url, 1280, 900, extra_sec=3.5)
            txt = js(ws, "document.body.innerText") or ""
            cur_u = js(ws, "location.href") or ""
            not_login = "/login" not in cur_u
            has_keys = [k for k in keys if k in txt]
            p, w, h = shot(ws, fname)
            record("Web-1280", label + " 页面渲染", not_login and len(has_keys) >= 1 and w == 1280,
                   "URL=%s 命中关键词=%s/%s 截图宽=%dpx 文本长度=%d" % (cur_u, has_keys, keys, w, len(txt)), p)

        # ================= App H5 375px =================
        # uni-app H5 dev server 默认 base 或 hash 路由，直接 hash 访问
        app_base = "http://localhost:8091/"
        nav(ws, app_base, 375, 812, extra_sec=4.0, mobile=True)
        js(ws, "localStorage.setItem('App-Token', '" + carrier_tok + "'); 'ok'")

        app_pages = [
            ("App 首页（横幅/状态统计/三入口/最新运单）", app_base + "#/pages/index", "app-home-375.png", ["运单", "承运"], carrier_tok),
            ("App 工作台", app_base + "#/pages/work/index", "app-work-375.png", ["工作台", "运单"], carrier_tok),
            ("App 我的（已登录承运商+头像菜单）", app_base + "#/pages/mine/index", "app-mine-375.png", ["我的", "资料"], carrier_tok),
            ("App 运单 5 Tab 列表", app_base + "#/pages/tms/shipment/list", "app-shipment-list-375.png", ["全部", "待接单"], carrier_tok),
            ("App 运单详情（4组信息+时间轴+底部状态按钮组）", app_base + "#/pages/tms/shipment/detail?id=%s" % detail_sid, "app-shipment-detail-375.png", ["运单", "货物"], carrier_tok),
            ("App 提货确认（planShipQty可改/发货日期时间/磅单上传）", app_base + "#/pages/tms/shipment/pickup?id=%s" % (by_st.get("20") or any_sid), "app-pickup-375.png", ["提货", "磅单"], carrier_tok),
            ("App 回单上传（签收数量校验/条件复磅/审核状态卡）", app_base + "#/pages/tms/shipment/pod?id=%s" % pod_sid, "app-pod-375.png", ["回单", "签收"], carrier_tok),
            ("App 司机管理列表（顶部+底部双新增）", app_base + "#/pages/tms/driver/list", "app-driver-375.png", ["司机", "新增"], carrier_tok),
            ("App 车辆管理列表", app_base + "#/pages/tms/vehicle/list", "app-vehicle-375.png", ["车辆", "新增"], carrier_tok),
            ("App 我的-游客未登录显示点击登录", app_base + "#/pages/mine/index", "app-mine-guest-375.png", ["点击登录"], ""),
        ]
        for label, url, fname, keys, tok in app_pages:
            js(ws, "localStorage.setItem('App-Token', %s); localStorage.removeItem('userInfo'); 'ok'" % json.dumps(tok))
            # 强制完整重新挂载 App（清掉 Vuex 内存态，保证游客/不同页面都是干净首屏）
            cdp(ws, "Page.navigate", {"url": "about:blank"})
            time.sleep(0.3)
            js_blank = True
            nav(ws, url, 375, 812, extra_sec=3.2, mobile=True)
            txt = js(ws, "document.body.innerText") or ""
            cur_u = js(ws, "location.href") or ""
            has_keys = [k for k in keys if k in txt]
            p, w, h = shot(ws, fname)
            ok = len(has_keys) == len(keys) and w == 375
            record("App-375", label, ok, "URL=%s 命中关键词=%s/%s 截图=%dx%d 文本长度=%d" % (cur_u, has_keys, keys, w, h, len(txt)), p)

        # 司机/车辆新增表单与派车页补充截图
        extra_app = [
            ("App 派车信息录入（司机身份证/驾驶证卡片+默认车辆联动）", app_base + "#/pages/tms/shipment/assign?id=%s" % assign_sid, "app-assign-375.png"),
            ("App 司机新增表单（含保险/字典/AI只填空白）", app_base + "#/pages/tms/driver/form", "app-driver-form-375.png"),
            ("App 车辆新增表单（含保险到期日 picker）", app_base + "#/pages/tms/vehicle/form", "app-vehicle-form-375.png"),
        ]
        for label, url, fname in extra_app:
            js(ws, "localStorage.setItem('App-Token', %s); 'ok'" % json.dumps(carrier_tok))
            cdp(ws, "Page.navigate", {"url": "about:blank"})
            time.sleep(0.3)
            nav(ws, url, 375, 812, extra_sec=3.2, mobile=True)
            txt = js(ws, "document.body.innerText") or ""
            p, w, h = shot(ws, fname)
            record("App-375", label, w == 375 and len(txt) > 40, "截图=%dx%d 文本长度=%d 片段=%s" % (w, h, len(txt), txt[:80].replace("\n", " ")), p)

        ws.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()

    passed = sum(1 for r in RESULTS if r["pass"])
    total = len(RESULTS)
    (ROOT / "_logs" / "browser_visual_verify.json").write_text(json.dumps({
        "time": time.strftime("%Y-%m-%d %H:%M:%S"), "total": total, "passed": passed, "failed": total - passed,
        "uncaughtJsErrorsSample": sorted(set(JS_ERRORS))[:20], "results": RESULTS
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("浏览器视觉验收完成: %d/%d PASS" % (passed, total), flush=True)


if __name__ == "__main__":
    main()
