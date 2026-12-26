#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""补测 v2：FR10 requestId 幂等（非降级成功结果缓存）+ 账号唯一/互斥 + 停用联动 + 跨承运商派车拦截 + App 改密。
所有测试数据自建并在 finally 彻底清理。"""
import json
import sys
import uuid
from pathlib import Path

import pymysql
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import full_pdf_acceptance as m  # noqa: E402

admin_tok = m.login_sys("admin", "admin123")
results = []

def check(name, cond, detail):
    results.append({"name": name, "pass": bool(cond), "detail": detail})
    print("[%s] %s | %s" % ("PASS" if cond else "FAIL", name, detail), flush=True)

# FR10 幂等：用充足上下文使首次为非降级结果
rid = "idem-" + uuid.uuid4().hex
txt = "新增驾驶员司机赵六，联系电话13911112222，身份证号330102199003074567，驾驶证号330102199003074567，准驾车型B2，驾驶证有效期至2029-08-31"
r1 = m.req("POST", "/tms/assistant/fill", admin_tok, json_body={"text": txt, "formKey": "driver", "requestId": rid}).json()
r2 = m.req("POST", "/tms/assistant/fill", admin_tok, json_body={"text": txt, "formKey": "driver", "requestId": rid}).json()
r3 = m.req("POST", "/tms/assistant/fill", admin_tok, json_body={"text": "完全不同的抽取请求内容", "formKey": "driver", "requestId": rid}).json()
check("FR10 requestId 5分钟幂等返回首次结果（同文本/异文本同 requestId 均返回缓存首果）",
      r1.get("code") == 200 and r1.get("data") == r2.get("data") and r1.get("data") == r3.get("data") and r1["data"].get("degraded") is False,
      "首次 degraded=%s 三次 data 完全一致=%s elapsedMs=%s" % (r1.get("data", {}).get("degraded"), r1.get("data") == r2.get("data") == r3.get("data"), r1.get("data", {}).get("elapsedMs")))

tag = "SC" + uuid.uuid4().hex[:5].upper()
login1 = "sec" + tag.lower()
cid = cid2 = None
oid = None
db = pymysql.connect(host="127.0.0.1", port=3307, user="root", password="123456", database="ry-vue", charset="utf8mb4", autocommit=True)
try:
    for i, uname in enumerate([login1, "sec2" + tag.lower()], 1):
        rr = m.req("POST", "/tms/carrier", admin_tok, json_body={
            "carrierName": "安全测试承运商" + str(i) + tag, "carrierCode": "CD-" + tag + "-" + str(i),
            "loginName": uname, "password": "111111", "contactPerson": "安", "contactPhone": "1381234000" + str(i), "status": "0"})
        assert rr.json().get("code") == 200, rr.text
    mine = [x for x in m.req("GET", "/tms/carrier/list", admin_tok, params={"carrierName": "安全测试承运商"}).json().get("rows") if tag in x["carrierName"]]
    cid = [x for x in mine if x["loginName"] == login1][0]["carrierId"]
    cid2 = [x for x in mine if x["loginName"] != login1][0]["carrierId"]

    # 1. 同 loginName 不同编码建承运商 → 账号唯一拒绝
    dup = m.req("POST", "/tms/carrier", admin_tok, json_body={
        "carrierName": "重复账号测试", "carrierCode": "DUP-" + tag, "loginName": login1, "password": "111111",
        "contactPhone": "13812349999", "status": "0"}).json()
    check("FR-A1 承运商登录账号唯一性", dup.get("code") != 200, "code=%s msg=%s" % (dup.get("code"), str(dup.get("msg"))[:50]))

    # 2. 承运商账号不能登录管理后台（先用验证码登录机制或直接校验 sys_user 表无此账号 —— 查 sys_user 与 tms_carrier 分表隔离）
    cur = db.cursor()
    cur.execute("SELECT COUNT(*) FROM sys_user WHERE user_name=%s", (login1,))
    in_sys = cur.fetchone()[0]
    check("FR-A1 承运商账号仅存 tms_carrier 不在 sys_user（无法登录管理后台）", in_sys == 0, "sys_user 同名记录数=%d" % in_sys)

    # 3. 停用承运商：登录被拒 + 建运单被拒
    m.req("POST", "/tms/order", admin_tok, json_body={"customerName": "停联动客户" + tag, "rawAddress": "浙江省杭州市余杭区文一西路1号", "recvProvince": "江苏省", "recvCity": "苏州市", "orderDetailList": [{"goodsName": "货", "planQty": 10}]})
    oid = m.req("GET", "/tms/order/list", admin_tok, params={"customerName": "停联动客户" + tag}).json()["rows"][0]["orderId"]
    drow = m.req("GET", "/tms/order/%s" % oid, admin_tok).json()["data"]["orderDetailList"][0]

    m.req("PUT", "/tms/carrier", admin_tok, json_body={"carrierId": cid, "carrierName": "安全测试承运商1" + tag, "loginName": login1, "status": "1"})
    dis_login = requests.post(m.BASE + "/tms/app/login", json={"username": login1, "password": "111111"}, timeout=20).json()
    dis_ship = m.req("POST", "/tms/shipment/createByOrders", admin_tok, json_body={"carrierId": cid, "transportType": "整车", "items": [{"orderId": oid, "orderDetailId": drow["detailId"], "loadQty": 10}]}).json()
    check("FR-A1 停用承运商：App 登录拒 + 建运单拒", dis_login.get("code") != 200 and dis_ship.get("code") != 200,
          "停用登录 code=%s msg=%s | 停用配载 code=%s msg=%s" % (dis_login.get("code"), str(dis_login.get("msg"))[:28], dis_ship.get("code"), str(dis_ship.get("msg"))[:32]))
    m.req("PUT", "/tms/carrier", admin_tok, json_body={"carrierId": cid, "carrierName": "安全测试承运商1" + tag, "loginName": login1, "status": "0"})

    # 4. App 改密生效
    up_pwd = m.req("PUT", "/tms/app/updatePwd", m.login_carrier(login1, "111111"), json_body={"oldPassword": "111111", "newPassword": "abc23456"}).json()
    relog = requests.post(m.BASE + "/tms/app/login", json={"username": login1, "password": "abc23456"}, timeout=20).json()
    check("PRD 5.1.3 App updatePwd 修改密码生效", up_pwd.get("code") == 200 and relog.get("code") == 200, "updatePwd=%s 新密码登录=%s" % (up_pwd.get("code"), relog.get("code")))

    # 5. 建车建司机 + 派车归属与停用边界
    idc = m.make_id_card("33020319910101123")
    plate1 = "浙F" + tag[-5:]
    plate2 = "浙E" + tag[-5:]
    rv1 = m.req("POST", "/tms/vehicle", admin_tok, json_body={"carrierId": cid, "plateNo": plate1, "plateType": "黄牌", "vehicleType": "重型厢式货车", "lengthM": 9.6, "loadTon": 20, "status": "0"}).json()
    rv2 = m.req("POST", "/tms/vehicle", admin_tok, json_body={"carrierId": cid2, "plateNo": plate2, "plateType": "黄牌", "vehicleType": "重型厢式货车", "lengthM": 9.6, "loadTon": 20, "status": "0"}).json()
    assert rv1.get("code") == 200 and rv2.get("code") == 200, (rv1, rv2)
    vid1 = m.req("GET", "/tms/vehicle/list", admin_tok, params={"plateNo": plate1}).json()["rows"][0]["vehicleId"]
    vid2 = m.req("GET", "/tms/vehicle/list", admin_tok, params={"plateNo": plate2}).json()["rows"][0]["vehicleId"]
    m.req("POST", "/tms/driver", admin_tok, json_body={"carrierId": cid, "driverName": "司机甲", "phone": "13600001111", "idCard": idc, "licenseNo": idc, "licenseType": "B2", "status": "0"})
    did = m.req("GET", "/tms/driver/list", admin_tok, params={"carrierId": cid}).json()["rows"][0]["driverId"]

    ok_ship = m.req("POST", "/tms/shipment/createByOrders", admin_tok, json_body={"carrierId": cid, "transportType": "整车", "items": [{"orderId": oid, "orderDetailId": drow["detailId"], "loadQty": 10}]}).json()
    assert ok_ship.get("code") == 200, ok_ship
    ct = m.login_carrier(login1, "abc23456")
    sid = m.req("GET", "/tms/app/shipment/list", ct, params={"pageSize": 10}).json().get("rows")[0]["shipmentId"]
    # 派别家车辆
    cross_v = m.req("PUT", "/tms/app/shipment/assign", ct, json_body={"shipmentId": sid, "driverId": did, "vehicleId": vid2}).json()
    check("PRD 5.3 跨承运商车辆派车被拒", cross_v.get("code") != 200, "code=%s msg=%s" % (cross_v.get("code"), str(cross_v.get("msg"))[:35]))
    # 停用司机
    m.req("PUT", "/tms/driver", admin_tok, json_body={"driverId": did, "carrierId": cid, "driverName": "司机甲", "phone": "13600001111", "idCard": idc, "licenseNo": idc, "licenseType": "B2", "status": "1"})
    dis_d = m.req("PUT", "/tms/app/shipment/assign", ct, json_body={"shipmentId": sid, "driverId": did, "vehicleId": vid1}).json()
    check("FR-A2 停用司机派车被拒", dis_d.get("code") != 200, "code=%s msg=%s" % (dis_d.get("code"), str(dis_d.get("msg"))[:35]))
    # 停用车辆
    m.req("PUT", "/tms/vehicle", admin_tok, json_body={"vehicleId": vid1, "carrierId": cid, "plateNo": plate1, "plateType": "黄牌", "vehicleType": "重型厢式货车", "loadTon": 20, "status": "1"})
    dis_v = m.req("PUT", "/tms/app/shipment/assign", ct, json_body={"shipmentId": sid, "driverId": did, "vehicleId": vid1}).json()
    check("FR-A3 停用车辆派车被拒", dis_v.get("code") != 200, "code=%s msg=%s" % (dis_v.get("code"), str(dis_v.get("msg"))[:35]))
finally:
    try:
        cur = db.cursor()
        if cid is not None and cid2 is not None:
            cur.execute("SELECT shipment_id FROM tms_shipment WHERE carrier_id IN (%s,%s)", (cid, cid2))
            for (s,) in cur.fetchall():
                cur.execute("DELETE FROM tms_pod_record WHERE shipment_id=%s", (s,))
                cur.execute("DELETE FROM tms_shipment_load WHERE shipment_id=%s", (s,))
                cur.execute("DELETE FROM tms_shipment_log WHERE shipment_id=%s", (s,))
                cur.execute("DELETE FROM tms_shipment WHERE shipment_id=%s", (s,))
            cur.execute("DELETE FROM tms_driver WHERE carrier_id IN (%s,%s)", (cid, cid2))
            cur.execute("DELETE FROM tms_vehicle WHERE carrier_id IN (%s,%s)", (cid, cid2))
            cur.execute("DELETE FROM tms_carrier WHERE carrier_id IN (%s,%s)", (cid, cid2))
        if oid:
            cur.execute("DELETE FROM tms_order_detail WHERE order_id=%s", (oid,))
            cur.execute("DELETE FROM tms_order WHERE order_id=%s", (oid,))
        db.close()
        print("[清理] 补测自建数据已清理完成", flush=True)
    except Exception as ce:
        print("[清理告警]", ce, flush=True)

(ROOT / "_logs" / "supplemental_security_contract.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
print("补测汇总: %d/%d PASS" % (sum(1 for x in results if x["pass"]), len(results)), flush=True)
