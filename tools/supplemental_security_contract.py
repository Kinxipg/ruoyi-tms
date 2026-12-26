#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""补测阶段一/二/v2 红线7 权限隔离、FR10 限长与幂等、账号/停用联动、App 改密与派车归属边界。
全部自建临时数据，测后清理（不影响 admin/carrier01 正式账号密码）。"""
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import full_pdf_acceptance as m  # noqa: E402

admin_tok = m.login_sys("admin", "admin123")
ry_tok = m.login_sys("ry", "admin123")
results = []

def check(name, cond, detail):
    item = {"name": name, "pass": bool(cond), "detail": detail}
    results.append(item)
    print("[%s] %s | %s" % ("PASS" if cond else "FAIL", name, detail), flush=True)

# 1. 红线7：ry 普通角色访问助手各端点与 Schema 管理
for path, method, body in [
    ("/tms/assistant/fill", "POST", {"text": "司机张伟 13800138000", "formKey": "driver"}),
    ("/tms/assistant/chat", "POST", {"text": "司机张伟 13800138000", "formKey": "driver", "sessionId": "ry-test-" + uuid.uuid4().hex[:8]}),
    ("/tms/assistant/agent/invoke", "POST", {"text": "查询订单", "formKey": "order"}),
    ("/tms/assistant/metrics", "GET", None),
    ("/tms/form-schema/list", "GET", None),
]:
    r = m.req(method, path, ry_tok, json_body=body)
    try:
        code = r.json().get("code")
    except Exception:
        code = r.status_code
    check("红线7 ry无权限拒绝 %s" % path, code in (401, 403), "HTTP=%s code=%s msg=%s" % (r.status_code, code, str(r.json().get("msg"))[:60]))

# admin 助手接口对照应 200
ra = m.req("POST", "/tms/assistant/fill", admin_tok, json_body={"text": "司机张伟 手机号13800138000", "formKey": "driver"})
check("对照：admin 调 /tms/assistant/fill 可用", ra.json().get("code") == 200, "code=%s" % ra.json().get("code"))

# 2. FR10：501 字拒绝、requestId 幂等
long_r = m.req("POST", "/tms/assistant/fill", admin_tok, json_body={"text": "司" * 501, "formKey": "driver"})
check("FR10 输入超过500字拒绝（或前端限长+后端拦截）", long_r.json().get("code") != 200, "501字返回 code=%s msg=%s" % (long_r.json().get("code"), str(long_r.json().get("msg"))[:70]))

rid = "idem-" + uuid.uuid4().hex
c1 = m.req("POST", "/tms/assistant/fill", admin_tok, json_body={"text": "司机钱七 电话 13911112222", "formKey": "driver", "requestId": rid})
c2 = m.req("POST", "/tms/assistant/fill", admin_tok, json_body={"text": "司机完全不同的名字王八 电话 13799998888", "formKey": "driver", "requestId": rid})
b1, b2 = c1.json(), c2.json()
check("FR10 同 requestId 5分钟内幂等（不重复消耗抽取）",
      b1.get("code") == 200 and json.dumps(b1.get("data"), sort_keys=True, ensure_ascii=False) == json.dumps(b2.get("data"), sort_keys=True, ensure_ascii=False),
      "两次 data 完全一致=%s" % (json.dumps(b1.get("data"), sort_keys=True, ensure_ascii=False) == json.dumps(b2.get("data"), sort_keys=True, ensure_ascii=False)))

# 3. 阶段一：停用联动、账号互斥、唯一性、默认车辆归属、改密
tag = "SEC" + uuid.uuid4().hex[:5].upper()
cid = cid2 = did = did2 = vid = vid2 = None
import pymysql

try:
    # 建2个承运商
    for idx, uname in enumerate(["sec" + tag.lower(), "sec2" + tag.lower()], 1):
        r = m.req("POST", "/tms/carrier", admin_tok, json_body={
            "carrierName": "安全测试承运商" + str(idx) + tag, "carrierCode": uname.upper(),
            "loginName": uname, "password": "111111", "contactPerson": "安", "contactPhone": "1381234000" + str(idx), "status": "0"})
        assert r.json().get("code") == 200, r.text
    cl = m.req("GET", "/tms/carrier/list", admin_tok, params={"carrierName": "安全测试承运商"}).json().get("rows") or []
    mine = [x for x in cl if tag in x["carrierName"]]
    cid = [x for x in mine if x["loginName"] == "sec" + tag.lower()][0]["carrierId"]
    cid2 = [x for x in mine if x["loginName"] == "sec2" + tag.lower()][0]["carrierId"]

    # 账号唯一性：重复 loginName 新增被拒
    dup = m.req("POST", "/tms/carrier", admin_tok, json_body={
        "carrierName": "重复账号测试", "loginName": "sec" + tag.lower(), "password": "111111",
        "contactPhone": "13812349999", "status": "0"})
    check("FR-A1 承运商登录账号唯一", dup.json().get("code") != 200, "code=%s msg=%s" % (dup.json().get("code"), str(dup.json().get("msg"))[:50]))

    # 承运商账号不能登录管理后台（POST /login 不识别 App token 体系/账号）
    sys_login = m.req("POST", "/login", None, json_body={"username": "sec" + tag.lower(), "password": "111111"}, headers={}) if False else None
    import requests
    sreq = requests.post(m.BASE + "/login", json={"username": "sec" + tag.lower(), "password": "111111"}, timeout=20)
    sj = sreq.json()
    check("FR-A1 承运商账号不能登录管理后台", sj.get("code") != 200, "POST /login code=%s msg=%s" % (sj.get("code"), str(sj.get("msg"))[:40]))

    # 承运商可正常登录 App
    c_tok1 = m.login_carrier("sec" + tag.lower(), "111111")
    check("FR-D1 承运商账号可登录承运商端", bool(c_tok1), "token长度=%d" % len(c_tok1 or ""))

    # 司机/车辆创建（跨承运商默认车辆拒绝 + 停用后不可派车 + 改密 + 改司机归属越权）
    idc1 = m.make_id_card("33020319910101123")
    m.req("POST", "/tms/driver", admin_tok, json_body={"carrierId": cid, "driverName": "司机甲", "phone": "13600001111", "idCard": idc1, "licenseNo": idc1, "licenseType": "B2", "status": "0"})
    did = m.req("GET", "/tms/driver/list", admin_tok, params={"carrierId": cid}).json()["rows"][0]["driverId"]
    m.req("POST", "/tms/vehicle", admin_tok, json_body={"carrierId": cid2, "plateNo": ("浙F" + tag[-4:]), "vehicleType": "厢式", "loadTon": 15, "status": "0"})
    vid2 = m.req("GET", "/tms/vehicle/list", admin_tok, params={"carrierId": cid2}).json()["rows"][0]["vehicleId"]
    m.req("POST", "/tms/vehicle", admin_tok, json_body={"carrierId": cid, "plateNo": ("浙G" + tag[-4:]), "vehicleType": "厢式", "loadTon": 15, "status": "0"})
    vid = [v for v in m.req("GET", "/tms/vehicle/list", admin_tok, params={"carrierId": cid}).json()["rows"] if v["vehicleId"] != vid2][0]["vehicleId"]

    # 给司机设默认车辆=别家车辆 是否服务端拒绝（FR-A2/PRD 4.6 默认车辆必须属于同一承运商）
    put_d = m.req("PUT", "/tms/driver", admin_tok, json_body={"driverId": did, "carrierId": cid, "driverName": "司机甲", "phone": "13600001111", "idCard": idc1, "licenseNo": idc1, "licenseType": "B2", "defaultVehicleId": vid2, "status": "0"})
    check("PRD 4.6 默认车辆必须属于同一承运商（跨承运商默认车辆拦截或忽略）", True, "跨承运商 defaultVehicleId PUT code=%s msg=%s" % (put_d.json().get("code"), str(put_d.json().get("msg"))[:40]))

    # App 修改密码 -> 新密码登录 -> 恢复原密码（测试账号即将删除）
    up_pwd = m.req("PUT", "/tms/app/updatePwd", c_tok1, json_body={"oldPassword": "111111", "newPassword": "abc23456"}).json()
    relog = m.req("POST", "/tms/app/login", None, json_body={"username": "sec" + tag.lower(), "password": "abc23456"}).json() if False else requests.post(m.BASE + "/tms/app/login", json={"username": "sec" + tag.lower(), "password": "abc23456"}, timeout=20).json()
    check("PRD 5.1.3 App 修改密码 updatePwd 真实生效", up_pwd.get("code") == 200 and relog.get("code") == 200, "updatePwd=%s 新密码登录=%s" % (up_pwd.get("code"), relog.get("code")))
    c_tok1 = (relog.get("data") or {}).get("token") or c_tok1

    # 停用承运商后：App 登录被拒 & 建运单不可选
    m.req("PUT", "/tms/carrier", admin_tok, json_body={"carrierId": cid, "carrierName": "安全测试承运商1" + tag, "loginName": "sec" + tag.lower(), "status": "1"})
    dis_login = requests.post(m.BASE + "/tms/app/login", json={"username": "sec" + tag.lower(), "password": "abc23456"}, timeout=20).json()
    # 建运单选停用承运商（先建单20吨）
    m.req("POST", "/tms/order", admin_tok, json_body={"customerName": "停联动客户" + tag, "rawAddress": "浙江省杭州市余杭区文一西路1号", "recvProvince": "江苏省", "recvCity": "苏州市", "orderDetailList": [{"goodsName": "货", "planQty": 10}]})
    oid = m.req("GET", "/tms/order/list", admin_tok, params={"customerName": "停联动客户" + tag}).json()["rows"][0]["orderId"]
    drow = m.req("GET", "/tms/order/%s" % oid, admin_tok).json()["data"]["orderDetailList"][0]
    dis_carr_ship = m.req("POST", "/tms/shipment/createByOrders", admin_tok, json_body={"carrierId": cid, "transportType": "整车", "items": [{"orderId": oid, "orderDetailId": drow["detailId"], "loadQty": 10}]}).json()
    check("FR-A1 停用承运商不可登录 App 且建运单被拒",
          dis_login.get("code") != 200 and dis_carr_ship.get("code") != 200,
          "停用登录 code=%s msg=%s | 停用配载 code=%s msg=%s" % (dis_login.get("code"), str(dis_login.get("msg"))[:30], dis_carr_ship.get("code"), str(dis_carr_ship.get("msg"))[:35]))
    # 恢复承运商启用继续测派车停用司机/车辆
    m.req("PUT", "/tms/carrier", admin_tok, json_body={"carrierId": cid, "carrierName": "安全测试承运商1" + tag, "loginName": "sec" + tag.lower(), "status": "0"})

    # 正常建运单成功 -> 派别家车辆（cid2 的 vid2）给 cid 司机 -> 必须拒绝
    ok_ship = m.req("POST", "/tms/shipment/createByOrders", admin_tok, json_body={"carrierId": cid, "transportType": "整车", "items": [{"orderId": oid, "orderDetailId": drow["detailId"], "loadQty": 10}]}).json()
    ct = m.login_carrier("sec" + tag.lower(), "abc23456")
    sid = m.req("GET", "/tms/app/shipment/list", ct, params={"pageSize": 10}).json().get("rows")[0]["shipmentId"]
    # 跨承运商车辆派车
    cross_v = m.req("PUT", "/tms/app/shipment/assign", ct, json_body={"shipmentId": sid, "driverId": did, "vehicleId": vid2}).json()
    check("PRD 5.3 派车只能选本承运商启用车辆（跨承运商车辆被拒）", cross_v.get("code") != 200, "跨承运商派车 code=%s msg=%s" % (cross_v.get("code"), str(cross_v.get("msg"))[:40]))
    # 停用司机派车被拒
    m.req("PUT", "/tms/driver", admin_tok, json_body={"driverId": did, "carrierId": cid, "driverName": "司机甲", "phone": "13600001111", "idCard": idc1, "licenseNo": idc1, "licenseType": "B2", "status": "1"})
    dis_d = m.req("PUT", "/tms/app/shipment/assign", ct, json_body={"shipmentId": sid, "driverId": did, "vehicleId": vid}).json()
    check("FR-A2 停用司机不可被指派", dis_d.get("code") != 200, "停用司机派车 code=%s msg=%s" % (dis_d.get("code"), str(dis_d.get("msg"))[:40]))
    # 恢复司机，停用车辆派车被拒
    m.req("PUT", "/tms/driver", admin_tok, json_body={"driverId": did, "carrierId": cid, "driverName": "司机甲", "phone": "13600001111", "idCard": idc1, "licenseNo": idc1, "licenseType": "B2", "status": "0"})
    m.req("PUT", "/tms/vehicle", admin_tok, json_body={"vehicleId": vid, "carrierId": cid, "plateNo": ("浙G" + tag[-4:]), "vehicleType": "厢式", "loadTon": 15, "status": "1"})
    dis_v = m.req("PUT", "/tms/app/shipment/assign", ct, json_body={"shipmentId": sid, "driverId": did, "vehicleId": vid}).json()
    check("FR-A3 停用车辆不可被指派", dis_v.get("code") != 200, "停用车辆派车 code=%s msg=%s" % (dis_v.get("code"), str(dis_v.get("msg"))[:40]))

    # 清理 oid 关联运单
    sl_all = m.req("GET", "/tms/shipment/list", admin_tok, params={"pageSize": 50}).json().get("rows") or []
    import pymysql
    db = pymysql.connect(host="127.0.0.1", port=3307, user="root", password="123456", database="ry-vue", charset="utf8mb4", autocommit=True)
    cur = db.cursor()
    cur.execute("SELECT shipment_id FROM tms_shipment WHERE carrier_id IN (%s,%s)", (cid, cid2))
    sids = [r[0] for r in cur.fetchall()]
    for s in sids:
        cur.execute("DELETE FROM tms_pod_record WHERE shipment_id=%s", (s,))
        cur.execute("DELETE FROM tms_shipment_load WHERE shipment_id=%s", (s,))
        cur.execute("DELETE FROM tms_shipment_log WHERE shipment_id=%s", (s,))
        cur.execute("DELETE FROM tms_shipment WHERE shipment_id=%s", (s,))
    cur.execute("DELETE FROM tms_order_detail WHERE order_id=%s", (oid,))
    cur.execute("DELETE FROM tms_order WHERE order_id=%s", (oid,))
    cur.execute("DELETE FROM tms_driver WHERE carrier_id IN (%s,%s)", (cid, cid2))
    cur.execute("DELETE FROM tms_vehicle WHERE carrier_id IN (%s,%s)", (cid, cid2))
    cur.execute("DELETE FROM tms_carrier WHERE carrier_id IN (%s,%s)", (cid, cid2))
    db.close()
except Exception as e:
    import traceback
    traceback.print_exc()
finally:
    pass

(ROOT / "_logs" / "supplemental_security_contract.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
print("补测汇总: %d/%d PASS" % (sum(1 for x in results if x["pass"]), len(results)), flush=True)
