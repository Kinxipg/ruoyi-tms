#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""阶段一核心 SQL/状态机铁证补测（评分 B1/B2/B3/B4/A4/FR-A3）：
部分配载→完全调度状态流转、删运单回退 dispatchedQty 并重算状态、有调度/运单删除保护、停用车辆独立拦截、车牌格式校验。
自建数据 finally 全量清理。"""
import json
import sys
import uuid
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import full_pdf_acceptance as m  # noqa: E402

admin_tok = m.login_sys("admin", "admin123")
out = []

def rec(name, ok, detail):
    out.append({"name": name, "pass": bool(ok), "detail": detail})
    print("[%s] %s | %s" % ("PASS" if ok else "FAIL", name, detail), flush=True)

db = pymysql.connect(host="127.0.0.1", port=3307, user="root", password="123456", database="ry-vue", charset="utf8mb4", autocommit=True)
cur = db.cursor()
tag = "SM" + uuid.uuid4().hex[:5].upper()
cid = did = None
sids, oids = [], []

def db_order(oid):
    cur.execute("SELECT dispatch_status FROM tms_order WHERE order_id=%s", (oid,))
    return cur.fetchone()

def db_details(oid):
    cur.execute("SELECT goods_name, plan_qty, dispatched_qty FROM tms_order_detail WHERE order_id=%s ORDER BY detail_id", (oid,))
    return [(r[0], float(r[1]), float(r[2])) for r in cur.fetchall()]

try:
    # 0. 车牌格式错误拒绝
    bad_plate = m.req("POST", "/tms/vehicle", admin_tok, json_body={"carrierId": 1, "plateNo": "INVALID123", "plateType": "黄牌", "vehicleType": "重型厢式货车", "loadTon": 20}).json()
    check1 = bad_plate.get("code") != 200
    rec("FR-A3 非法车牌格式服务端拒绝", check1, "code=%s msg=%s" % (bad_plate.get("code"), str(bad_plate.get("msg"))[:40]))

    # 建承运商/司机/车
    m.req("POST", "/tms/carrier", admin_tok, json_body={"carrierName": "状态机测试" + tag, "carrierCode": "SM-" + tag, "loginName": "sm" + tag.lower(), "password": "111111", "contactPhone": "13855556666", "status": "0"})
    cid = m.req("GET", "/tms/carrier/list", admin_tok, params={"carrierCode": "SM-" + tag}).json()["rows"][0]["carrierId"]
    plate = "浙D" + tag[-5:]
    m.req("POST", "/tms/vehicle", admin_tok, json_body={"carrierId": cid, "plateNo": plate, "plateType": "黄牌", "vehicleType": "重型厢式货车", "lengthM": 9.6, "loadTon": 20, "status": "0"})
    vid = m.req("GET", "/tms/vehicle/list", admin_tok, params={"plateNo": plate}).json()["rows"][0]["vehicleId"]
    idc = m.make_id_card("33020319920303123")
    m.req("POST", "/tms/driver", admin_tok, json_body={"carrierId": cid, "driverName": "孙司", "phone": "13611112222", "idCard": idc, "licenseNo": idc, "licenseType": "A2", "status": "0"})
    did = m.req("GET", "/tms/driver/list", admin_tok, params={"carrierId": cid}).json()["rows"][0]["driverId"]

    # 1. 单独停用车辆（司机保持启用）派车被拒
    m.req("POST", "/tms/order", admin_tok, json_body={"customerName": "车辆停用测试" + tag, "rawAddress": "浙江省杭州市西湖区文三路1号", "recvProvince": "江苏省", "recvCity": "南京市", "orderDetailList": [{"goodsName": "石子", "planQty": 20}]})
    oid0 = m.req("GET", "/tms/order/list", admin_tok, params={"customerName": "车辆停用测试" + tag}).json()["rows"][0]["orderId"]
    oids.append(oid0)
    d0 = m.req("GET", "/tms/order/%s" % oid0, admin_tok).json()["data"]["orderDetailList"][0]
    m.req("POST", "/tms/shipment/createByOrders", admin_tok, json_body={"carrierId": cid, "transportType": "整车", "items": [{"orderId": oid0, "orderDetailId": d0["detailId"], "loadQty": 20}]})
    s0 = m.req("GET", "/tms/shipment/list", admin_tok, params={"carrierId": cid, "pageSize": 50}).json()["rows"][0]["shipmentId"]
    sids.append(s0)
    ct = m.login_carrier("sm" + tag.lower(), "111111")
    m.req("PUT", "/tms/app/shipment/accept", ct, json_body={"shipmentId": s0})
    m.req("PUT", "/tms/vehicle", admin_tok, json_body={"vehicleId": vid, "carrierId": cid, "plateNo": plate, "plateType": "黄牌", "vehicleType": "重型厢式货车", "loadTon": 20, "status": "1"})
    dv = m.req("PUT", "/tms/app/shipment/assign", ct, json_body={"shipmentId": s0, "driverId": did, "vehicleId": vid}).json()
    m.req("PUT", "/tms/vehicle", admin_tok, json_body={"vehicleId": vid, "carrierId": cid, "plateNo": plate, "plateType": "黄牌", "vehicleType": "重型厢式货车", "loadTon": 20, "status": "0"})
    rec("FR-A3 独立验证：仅车辆停用（司机启用）派车被拒", dv.get("code") != 200 and ("车辆" in str(dv.get("msg")) or "车" in str(dv.get("msg"))), "code=%s msg=%s" % (dv.get("code"), dv.get("msg")))

    # 2. 两明细订单部分配载→完全配载→删运单回退全链路
    m.req("POST", "/tms/order", admin_tok, json_body={"customerName": "配载回算客户" + tag, "rawAddress": "浙江省宁波市北仑区明州路1号", "recvProvince": "江苏省", "recvCity": "苏州市", "orderDetailList": [
        {"goodsName": "钢材A", "planQty": 10, "packageType": "袋装", "unit": "吨"},
        {"goodsName": "钢板B", "planQty": 10, "packageType": "散装", "unit": "吨"}]})
    oid = m.req("GET", "/tms/order/list", admin_tok, params={"customerName": "配载回算客户" + tag}).json()["rows"][0]["orderId"]
    oids.append(oid)
    det = m.req("GET", "/tms/order/%s" % oid, admin_tok).json()["data"]["orderDetailList"]
    dA, dB = det[0]["detailId"], det[1]["detailId"]
    st0 = db_order(oid)[0]

    # 完全调度订单不可被订单选择器选走（后端 createByOrders 二次全配拒绝）
    m.req("POST", "/tms/shipment/createByOrders", admin_tok, json_body={"carrierId": cid, "transportType": "整车", "items": [{"orderId": oid, "orderDetailId": dA, "loadQty": 4}]})
    s1 = m.req("GET", "/tms/shipment/list", admin_tok, params={"carrierId": cid, "pageSize": 50}).json()["rows"][0]["shipmentId"]
    sids.append(s1)
    d_mid = db_details(oid)
    st1 = db_order(oid)[0]

    # 超额配载拒绝（剩余6吨配7吨）
    over = m.req("POST", "/tms/shipment/createByOrders", admin_tok, json_body={"carrierId": cid, "transportType": "整车", "items": [{"orderId": oid, "orderDetailId": dA, "loadQty": 7}]}).json()

    # 配满剩余（A 6吨 B 10吨）
    m.req("POST", "/tms/shipment/createByOrders", admin_tok, json_body={"carrierId": cid, "transportType": "整车", "items": [{"orderId": oid, "orderDetailId": dA, "loadQty": 6}, {"orderId": oid, "orderDetailId": dB, "loadQty": 10}]})
    s2 = [r["shipmentId"] for r in m.req("GET", "/tms/shipment/list", admin_tok, params={"carrierId": cid, "pageSize": 50}).json()["rows"] if r["shipmentId"] != s1 and r["shipmentId"] not in [s0]][0]
    sids.append(s2)
    d_full = db_details(oid)
    st_full = db_order(oid)[0]

    # 完全调度订单不可删（A4）
    del_full = m.req("DELETE", "/tms/order/%s" % oid, admin_tok).json()
    # 修改订单把已调度明细删除/清零被拒（FR-B1 P1）
    oobj = m.req("GET", "/tms/order/%s" % oid, admin_tok).json()["data"]
    oobj["orderDetailList"] = [x for x in oobj["orderDetailList"] if x["detailId"] != dB]
    put_del_detail = m.req("PUT", "/tms/order", admin_tok, json_body=oobj).json()

    # 删除运单 s2（未执行 20 态可删）→ 回退 A=4, B=0，状态回算部分调度
    dels2 = m.req("DELETE", "/tms/shipment/%s" % s2, admin_tok).json()
    sids.remove(s2)
    d_after_del2 = db_details(oid)
    st_after_del2 = db_order(oid)[0]

    # 删除运单 s1 → 全部回退 0，订单状态待调度
    dels1 = m.req("DELETE", "/tms/shipment/%s" % s1, admin_tok).json()
    sids.remove(s1)
    d_after_del1 = db_details(oid)
    st_after_del1 = db_order(oid)[0]

    # 清理 s0 / oid0（先验有运单订单不可删已在 del_full 体现）
    rec("B1/B3 建单累加与超额服务端拒绝", over.get("code") != 200 and st0 in ("0", "待调度") and st1 in ("1", "部分调度") and d_mid[0][2] == 4.0 and all(x[2] == 0 for x in d_mid[1:]) and d_full[0][2] == 10.0 and d_full[1][2] == 10.0 and st_full in ("2", "已完全调度"),
        "初始status=%s 明细=%s | 部分后status=%s 明细=%s | 超额拒msg=%s | 全配后status=%s 明细=%s" % (st0, [(x[0], x[2]) for x in db_details(oid)], st1, [(x[0], x[2]) for x in d_mid], over.get("msg"), st_full, [(x[0], x[2]) for x in d_full]))
    rec("A4 已完全调度订单删除与删除已调度明细服务端拦截", del_full.get("code") != 200 and put_del_detail.get("code") != 200,
        "删完全调度订单 code=%s msg=%s | 删已调度明细 code=%s msg=%s" % (del_full.get("code"), str(del_full.get("msg"))[:35], put_del_detail.get("code"), str(put_del_detail.get("msg"))[:35]))
    rec("B2/B4 删运单回退 dispatchedQty 并重算订单状态",
        dels2.get("code") == 200 and dels1.get("code") == 200 and st_after_del2 in ("1", "部分调度") and d_after_del2[0][2] == 4.0 and d_after_del2[1][2] == 0.0 and st_after_del1 in ("0", "待调度") and all(x[2] == 0.0 for x in d_after_del1),
        "删s2后 code=%s status=%s 明细=%s | 删s1后 code=%s status=%s 明细=%s" % (dels2.get("code"), st_after_del2, [(x[0], x[2]) for x in d_after_del2], dels1.get("code"), st_after_del1, [(x[0], x[2]) for x in d_after_del1]))
finally:
    try:
        for s in list(sids):
            cur.execute("SELECT shipment_id FROM tms_shipment WHERE shipment_id=%s", (s,))
            if cur.fetchone():
                cur.execute("DELETE FROM tms_pod_record WHERE shipment_id=%s", (s,))
                cur.execute("DELETE FROM tms_shipment_load WHERE shipment_id=%s", (s,))
                cur.execute("DELETE FROM tms_shipment_log WHERE shipment_id=%s", (s,))
                cur.execute("DELETE FROM tms_shipment WHERE shipment_id=%s", (s,))
        # 兜底按承运商清 s0 等
        if cid:
            cur.execute("SELECT shipment_id FROM tms_shipment WHERE carrier_id=%s", (cid,))
            for (s,) in cur.fetchall():
                cur.execute("DELETE FROM tms_pod_record WHERE shipment_id=%s", (s,))
                cur.execute("DELETE FROM tms_shipment_load WHERE shipment_id=%s", (s,))
                cur.execute("DELETE FROM tms_shipment_log WHERE shipment_id=%s", (s,))
                cur.execute("DELETE FROM tms_shipment WHERE shipment_id=%s", (s,))
        for o in oids:
            cur.execute("DELETE FROM tms_order_detail WHERE order_id=%s", (o,))
            cur.execute("DELETE FROM tms_order WHERE order_id=%s", (o,))
        if cid:
            cur.execute("DELETE FROM tms_driver WHERE carrier_id=%s", (cid,))
            cur.execute("DELETE FROM tms_vehicle WHERE carrier_id=%s", (cid,))
            cur.execute("DELETE FROM tms_carrier WHERE carrier_id=%s", (cid,))
        db.close()
        print("[清理] 状态机补测数据已清理完成", flush=True)
    except Exception as ce:
        print("[清理告警]", ce, flush=True)

(ROOT / "_logs" / "supplemental_state_machine_sql.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print("汇总: %d/%d PASS" % (sum(1 for x in out if x["pass"]), len(out)), flush=True)
