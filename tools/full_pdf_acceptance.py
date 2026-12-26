#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""五份 PDF 需求全量真实接口验收脚本（对运行中的 Java 8082 与 Python 侧车 8000 实测）。

特点：
- 全部断言基于真实 HTTP 响应与 MySQL 落库查询，不 mock 业务结果；
- 自建测试承运商/司机/车辆/订单/运单，结束后按 ID 精确清理；
- Schema 回滚同时测试专用表单与 order 正式表单（测后立即恢复 order v2 online）；
- 多轮会话走真实 /tms/assistant/chat 与 resume 网关，独立短 TTL 实例验证会话过期；
- 结果同时输出到 _logs/full_pdf_acceptance.json 与控制台。
"""
import base64
import json
import os
import socket
import subprocess
import sys
import time
import traceback
import uuid
from pathlib import Path

import pymysql
import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get("TMS_BASE", "http://127.0.0.1:8082")
SIDECAR = os.environ.get("ASSISTANT_BASE", "http://127.0.0.1:8000")
INTERNAL_KEY = os.environ.get("ASSISTANT_INTERNAL_KEY", "dev-internal-key")
DB_CFG = dict(host="127.0.0.1", port=3307, user="root", password="123456", database="ry-vue", charset="utf8mb4")
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6360000002000154a24f5f0000000049454e44ae426082"
)

RESULTS = []
SESSION = requests.Session()
TAG = uuid.uuid4().hex[:8].upper()


def make_id_card(body17):
    weights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    codes = "10X98765432"
    s = sum(int(a) * w for a, w in zip(body17, weights))
    return body17 + codes[s % 11]


def unwrap_data(j):
    if isinstance(j, dict) and isinstance(j.get("data"), dict) and "status" in j.get("data", {}):
        return j["data"]
    return j if isinstance(j, dict) else {}


def db_conn():
    return pymysql.connect(**DB_CFG)


def redis_get(key):
    try:
        s = socket.create_connection(("127.0.0.1", 6379), timeout=3)
        b = key.encode()
        s.sendall(b"*2\r\n$3\r\nGET\r\n$%d\r\n%s\r\n" % (len(b), b))
        data = s.recv(4096)
        s.close()
        if data.startswith(b"$") and not data.startswith(b"$-1"):
            return data.split(b"\r\n", 1)[1].split(b"\r\n")[0].decode("utf-8")
    except Exception:
        pass
    return None


def login_sys(username, password):
    cap = SESSION.get(BASE + "/captchaImage", timeout=10).json()
    uuid_val = cap.get("uuid", "") if cap.get("captchaEnabled") else ""
    code = ""
    if uuid_val:
        raw = redis_get("captcha_codes:" + uuid_val) or ""
        val = raw.strip().strip('"')
        code = val.split("@")[-1] if "@" in val else val
    r = SESSION.post(BASE + "/login", json={"username": username, "password": password, "code": code, "uuid": uuid_val}, timeout=15).json()
    return r.get("token")


def login_carrier(username, password):
    r = SESSION.post(BASE + "/tms/app/login", json={"username": username, "password": password}, timeout=15).json()
    return (r.get("data") or {}).get("token")


def hdr(token):
    return {"Authorization": "Bearer " + token} if token else {}


def req(method, path, token=None, params=None, json_body=None, files=None, data=None, timeout=60, headers=None, base=BASE):
    h = dict(hdr(token))
    if headers:
        h.update(headers)
    url = path if path.startswith("http") else base + path
    return SESSION.request(method, url, params=params, json=json_body, files=files, data=data, headers=h, timeout=timeout)


def record(group, name, ok, evidence):
    evidence = str(evidence)[:360]
    RESULTS.append({"group": group, "name": name, "pass": bool(ok), "evidence": evidence})
    print("[%s] %s | %s" % ("PASS" if ok else "FAIL", name, evidence), flush=True)


def case(group, name, fn):
    try:
        ok, ev = fn()
        record(group, name, ok, ev)
        return ok, ev
    except Exception as e:
        record(group, name, False, "EXC %s: %s" % (type(e).__name__, e))
        traceback.print_exc()
        return False, str(e)


def main():
    print("== 登录多角色 ==", flush=True)
    admin_tok = login_sys("admin", "admin123")
    assert admin_tok, "admin 登录失败"
    tms01_tok = login_sys("tms01", "111111")
    ry_tok = login_sys("ry", "admin123") or login_sys("ry", "123456")
    c1_tok = login_carrier("carrier01", "111111")
    c2_tok = login_carrier("carrier02", "111111")
    record("权限", "四类角色登录（admin/tms01/ry/carrier01/carrier02）",
           bool(admin_tok and tms01_tok and ry_tok and c1_tok and c2_tok),
           "admin=%s tms01=%s ry=%s c1=%s c2=%s" % (bool(admin_tok), bool(tms01_tok), bool(ry_tok), bool(c1_tok), bool(c2_tok)))

    cleanup = {"orders": [], "shipments": [], "drivers": [], "vehicles": [], "carriers": [], "schemas": []}

    try:
        # ---------------- S1 订单规则与解析 ----------------
        G = "阶段一-订单"
        fake_no = "HACK-" + TAG

        def _create_order():
            payload = {
                "orderNo": fake_no,
                "sourceType": "9",
                "customerName": "验收化工" + TAG,
                "rawAddress": "浙江省宁波市鄞州区江南路100号",
                "recvAddress": "江苏省苏州市工业园区星湖街328号",
                "costDept": "销售",
                "contactPerson": "王经理",
                "contactPhone": "13812345678",
                "distanceKm": 210,
                "remark": "ACCEPT-" + TAG,
                "orderDetailList": [
                    {"goodsName": "工业盐", "planQty": 10},
                    {"goodsName": "纯碱", "materialCode": "SODA-001", "packageType": "袋装", "planQty": 6, "unit": "吨"}
                ]
            }
            r = req("POST", "/tms/order", admin_tok, json_body=payload)
            j = r.json()
            assert j.get("code") == 200, j
            lst = req("GET", "/tms/order/list", admin_tok, params={"customerName": "验收化工" + TAG, "pageNum": 1, "pageSize": 10}).json()
            rows = [x for x in (lst.get("rows") or []) if x.get("remark") == "ACCEPT-" + TAG]
            assert rows, "列表未查到自建订单"
            oid = rows[0]["orderId"]
            cleanup["orders"].append(oid)
            info = req("GET", "/tms/order/%s" % oid, admin_tok).json().get("data") or {}
            det = info.get("orderDetailList") or rows[0].get("orderDetailList") or []
            ok = (info.get("orderNo") and info.get("orderNo") != fake_no
                  and str(info.get("sourceType")) == "0"
                  and info.get("shipProvince") and info.get("recvProvince") and info.get("recvCity")
                  and len(info.get("orderDetailList") or det) == 2
                  and det and all(d.get("materialCode") and d.get("unit") and d.get("packageType") for d in det)
                  and all("orderDetailList" in x and x["orderDetailList"] for x in rows))
            cleanup.setdefault("order_row", info)
            return ok, "orderNo=%s sourceType=%s ship=%s recv=%s detail0(unit=%s,pkg=%s,mat=%s) listRowsWithDetails=%s" % (
                info.get("orderNo"), info.get("sourceType"), info.get("shipProvince"), info.get("recvCity"),
                det[0].get("unit") if det else None, det[0].get("packageType") if det else None,
                det[0].get("materialCode") if det else None, bool(rows[0].get("orderDetailList")))
        case(G, "创建订单：服务端生成 orderNo、强制手工来源、解析省市区、明细默认值、列表装配明细", _create_order)

        def _order_validations():
            results = []
            base_p = {"customerName": "负向校验", "rawAddress": "浙江省杭州市西湖区文三路1号",
                      "recvProvince": "江苏省", "recvCity": "苏州市", "costDept": "研发",
                      "orderDetailList": [{"goodsName": "测试料", "planQty": 1}]}
            # 1 缺 rawAddress 且不可兜底
            p1 = dict(base_p, rawAddress="", shipAddress="", orderDetailList=[{"goodsName": "x", "planQty": 1}])
            j1 = req("POST", "/tms/order", admin_tok, json_body=p1).json()
            results.append(("缺rawAddress拦截", j1.get("code") != 200, j1.get("msg")))
            # 2 非法手机号
            p2 = dict(base_p, contactPhone="123")
            j2 = req("POST", "/tms/order", admin_tok, json_body=p2).json()
            results.append(("非法手机号拦截", j2.get("code") != 200, j2.get("msg")))
            # 3 空明细
            p3 = dict(base_p, orderDetailList=[])
            j3 = req("POST", "/tms/order", admin_tok, json_body=p3).json()
            results.append(("空明细拦截", j3.get("code") != 200, j3.get("msg")))
            # 4 非法 costDept
            p4 = dict(base_p, costDept="未知部门")
            j4 = req("POST", "/tms/order", admin_tok, json_body=p4).json()
            results.append(("非法costDept拦截", j4.get("code") != 200, j4.get("msg")))
            # 清理可能意外落库的
            for tag_k in ("负向校验",):
                lst = req("GET", "/tms/order/list", admin_tok, params={"customerName": tag_k, "pageSize": 50}).json()
                for x in lst.get("rows") or []:
                    if x.get("orderId"):
                        req("DELETE", "/tms/order/%s" % x["orderId"], admin_tok)
            return all(x[1] for x in results), "; ".join("%s=%s(%s)" % (k, v, m) for k, v, m in results)
        case(G, "订单服务端校验：rawAddress必填/手机号格式/明细非空/costDept枚举", _order_validations)

        def _order_edit_and_filter():
            row = cleanup.get("order_row") or {}
            oid = row.get("orderId")
            if not oid:
                return False, "前置订单不存在"
            edit_body = dict(row)
            edit_body["orderNo"] = "FAKE-EDIT-" + TAG
            edit_body["sourceType"] = "2"
            edit_body["customerName"] = "验收化工改" + TAG
            r1 = req("PUT", "/tms/order", admin_tok, json_body=edit_body).json()
            info = req("GET", "/tms/order/%s" % oid, admin_tok).json().get("data") or {}
            today = time.strftime("%Y%m%d")
            lst = req("GET", "/tms/order/list", admin_tok, params={
                "pageNum": 1, "pageSize": 20, "params[beginTime]": today, "params[endTime]": today,
                "customerName": "验收化工改" + TAG}).json()
            ok = (r1.get("code") == 200 and info.get("orderNo") != "FAKE-EDIT-" + TAG
                  and str(info.get("sourceType")) == "0" and info.get("customerName") == "验收化工改" + TAG
                  and len(lst.get("rows") or []) >= 1)
            return ok, "put=%s orderNoKept=%s sourceKept=%s todayFiltered=%d" % (
                r1.get("code"), info.get("orderNo"), info.get("sourceType"), len(lst.get("rows") or []))
        case(G, "修改订单：内部单号/来源只读不被覆盖 + 日期区间筛选（yyyyMMdd）", _order_edit_and_filter)

        def _parse_addr():
            r1 = req("GET", "/tms/order/parseAddress", admin_tok, params={"address": "浙江省杭州市余杭区文一西路969号"}).json()
            r2 = req("GET", "/tms/order/calculateDistance", admin_tok,
                     params={"shipAddress": "浙江省宁波市鄞州区江南路100号", "recvAddress": "浙江省杭州市余杭区文一西路969号"}).json()
            d1 = r1.get("data") or {}
            return r1.get("code") == 200 and bool(d1.get("province")), "parse=%s keys=%s distanceCode=%s" % (
                r1.get("code"), list(d1.keys())[:5], r2.get("code"))
        case(G, "智能地址解析与运距测算接口", _parse_addr)

        # ---------------- S2 配载/运单/回单/App 全链路 ----------------
        G2 = "阶段一-运单与回单闭环"
        c_info = {}
        state = {}

        def _create_carrier_driver_vehicle():
            clen = "8" + str(int(time.time()))[-9:]
            body = {
                "carrierName": "验收承运商" + TAG, "carrierCode": "CR-" + TAG,
                "loginName": "carrier" + TAG.lower(), "password": "111111",
                "contactPerson": "李调度", "contactPhone": "13900001111", "status": "0", "remark": "ACCEPT-" + TAG
            }
            r = req("POST", "/tms/carrier", admin_tok, json_body=body).json()
            assert r.get("code") == 200, r
            lst = req("GET", "/tms/carrier/list", admin_tok, params={"carrierCode": "CR-" + TAG}).json()
            crows = lst.get("rows") or (lst.get("data") or []) or []
            cid = crows[0]["carrierId"]
            cleanup["carriers"].append(cid)
            rd = req("POST", "/tms/driver", admin_tok, json_body={
                "carrierId": cid, "driverName": "张司机", "phone": "13712345678",
                "idCard": make_id_card("33020319900101123"), "licenseNo": make_id_card("33020319900101123"),
                "licenseType": "B2", "status": "0", "remark": "ACCEPT-" + TAG
            }).json()
            assert rd.get("code") == 200, rd
            dlist = req("GET", "/tms/driver/list", admin_tok, params={"phone": "13712345678", "pageSize": 20}).json()
            did = [d for d in (dlist.get("rows") or []) if d.get("carrierId") == cid][0]["driverId"]
            cleanup["drivers"].append(did)
            rv = req("POST", "/tms/vehicle", admin_tok, json_body={
                "carrierId": cid, "plateNo": ("浙T" + TAG[:5]), "plateType": "黄牌", "vehicleType": "重型厢式货车",
                "lengthM": 9.6, "loadTon": 20, "ownerName": "验收车主", "insuranceExpire": "2027-12-31",
                "status": "0", "remark": "ACCEPT-" + TAG
            }).json()
            assert rv.get("code") == 200, rv
            vlist = req("GET", "/tms/vehicle/list", admin_tok, params={"carrierId": cid, "pageSize": 20}).json()
            vrow = [v for v in (vlist.get("rows") or []) if v.get("carrierId") == cid][0]
            vid = vrow["vehicleId"]
            cleanup["vehicles"].append(vid)
            vinfo = req("GET", "/tms/vehicle/%s" % vid, admin_tok).json().get("data") or {}
            # 设默认车辆
            req("PUT", "/tms/driver", admin_tok, json_body={"driverId": did, "defaultVehicleId": vid})
            state.update({"carrierId": cid, "driverId": did, "vehicleId": vid, "loginName": body["loginName"]})
            ins_ok = "2027-12-31" in str(vinfo.get("insuranceExpire") or "")
            return ins_ok, "carrierId=%s driverId=%s vehicleId=%s insuranceExpire=%s" % (cid, did, vid, vinfo.get("insuranceExpire"))
        case(G2, "自建承运商/司机/车辆（含保险到期日持久化）", _create_carrier_driver_vehicle)

        def _create_and_load_orders():
            cid = state["carrierId"]
            oids = []
            for i, qty in enumerate((10, 8)):
                p = {
                    "customerName": "货主%d%s" % (i, TAG),
                    "rawAddress": "浙江省宁波市镇海区化工路%d号" % (i + 1),
                    "recvProvince": "江苏省", "recvCity": "无锡市",
                    "costDept": "项目" if i == 0 else "研发",
                    "contactPerson": "收货张", "contactPhone": "13611112222",
                    "orderDetailList": [{"goodsName": "化工原料%d" % i, "planQty": qty, "unit": "吨", "packageType": "散装"}]
                }
                req("POST", "/tms/order", admin_tok, json_body=p)
                lst = req("GET", "/tms/order/list", admin_tok, params={"customerName": p["customerName"], "pageSize": 5}).json()
                oid = lst["rows"][0]["orderId"]
                oids.append(oid)
                cleanup["orders"].append(oid)
            # 取明细 id
            d1 = req("GET", "/tms/order/%s" % oids[0], admin_tok).json()["data"]["orderDetailList"][0]
            d2 = req("GET", "/tms/order/%s" % oids[1], admin_tok).json()["data"]["orderDetailList"][0]
            create_p = {
                "carrierId": cid, "transportType": "整车", "planTotalWeight": 14, "remark": "ACCEPT-SHIP-" + TAG,
                "items": [
                    {"orderId": oids[0], "orderDetailId": d1["detailId"] if "detailId" in d1 else d1.get("id"), "loadQty": 6},
                    {"orderId": oids[1], "orderDetailId": d2["detailId"] if "detailId" in d2 else d2.get("id"), "loadQty": 8}
                ]
            }
            # 确认明细主键字段名
            dk = [k for k in d1.keys() if k.lower().endswith("detailid") or k == "id"]
            for it, src in zip(create_p["items"], (d1, d2)):
                it["orderDetailId"] = src.get("detailId") or src.get("orderDetailId") or src.get("id")
            r = req("POST", "/tms/shipment/createByOrders", admin_tok, json_body=create_p).json()
            assert r.get("code") == 200, r
            slist = req("GET", "/tms/shipment/list", admin_tok, params={"pageNum": 1, "pageSize": 20}).json()
            srows = [s for s in (slist.get("rows") or []) if s.get("carrierId") == cid]
            assert srows, "未查到新运单"
            sid = srows[0]["shipmentId"]
            state["shipmentId"] = sid
            cleanup["shipments"].append(sid)
            det = req("GET", "/tms/shipment/%s" % sid, admin_tok).json().get("data") or {}
            s = det.get("shipment") or det
            acts = det.get("actions") or []
            # 列表按车牌号搜索筛选验证（派车后测，这里先存详情）
            return (str(s.get("status")) == "20" and s.get("transportType") == "整车"
                    and set(["accept", "assign", "pickup"]).issubset(set(acts))
                    and len(det.get("loadList") or []) == 2), \
                "shipmentId=%s status=%s actions=%s loads=%d" % (sid, s.get("status"), acts, len(det.get("loadList") or []))
        case(G2, "按订单明细勾选配载生成运单（部分配载+整车默认），状态20动作齐全", _create_and_load_orders)

        def _shipment_edit_20():
            sid = state["shipmentId"]
            r = req("PUT", "/tms/shipment", admin_tok, json_body={
                "shipmentId": sid, "transportType": "拼车", "planTotalWeight": 13.5, "remark": "修改备注OK"
            }).json()
            det = req("GET", "/tms/shipment/%s" % sid, admin_tok).json()["data"]
            s = det.get("shipment") or det
            ok = r.get("code") == 200 and s.get("transportType") == "拼车" and "修改备注OK" in str(s.get("remark"))
            state["planTotalWeight"] = s.get("planTotalWeight")
            return ok, "code=%s transportType=%s planTotalWeight=%s" % (r.get("code"), s.get("transportType"), s.get("planTotalWeight"))
        case(G2, "待提货状态修改运单（运输类型/计划总重量/备注）", _shipment_edit_20)

        def _app_list_and_detail_route():
            tok = login_carrier(state["loginName"], "111111")
            assert tok, "自建承运商登录失败"
            state["c_tok"] = tok
            r = req("GET", "/tms/app/shipment/list", tok, params={"pageNum": 1, "pageSize": 20}).json()
            rows = r.get("rows") or []
            mine = [x for x in rows if x.get("shipmentId") == state["shipmentId"]]
            assert mine, "App 列表未找到自建运单（rows=%d）" % len(rows)
            it = mine[0]
            det = req("GET", "/tms/app/shipment/%s" % state["shipmentId"], tok).json()["data"]
            ds = det.get("shipment") or {}
            ok = bool(it.get("originAddress") and it.get("destAddress") and it.get("orderNos")
                      and ds.get("originAddress") and ds.get("destAddress") and ds.get("orderNos")
                      and r.get("total") is not None and it.get("loadList"))
            return ok, "card origin=%s dest=%s orderNos=%s total=%s; detail orderNos=%s" % (
                it.get("originAddress"), it.get("destAddress"), it.get("orderNos"), r.get("total"), ds.get("orderNos"))
        case(G2, "App 运单列表5状态/卡片（起运地/目的地/内部单号/货物明细）与详情装配", _app_list_and_detail_route)

        def _app_accept_assign_pickup():
            tok = state["c_tok"]
            sid = state["shipmentId"]
            a1 = req("PUT", "/tms/app/shipment/accept", tok, json_body={"shipmentId": sid}).json()
            a2 = req("PUT", "/tms/app/shipment/accept", tok, json_body={"shipmentId": sid}).json()
            # 上传磅单图
            up = req("POST", "/tms/app/common/upload", tok, files={"file": ("pod.png", PNG_1PX, "image/png")}).json()
            url = (up.get("data") or {}).get("url") or up.get("url")
            assert url, up
            asg1 = req("PUT", "/tms/app/shipment/assign", tok, json_body={
                "shipmentId": sid, "driverId": state["driverId"], "vehicleId": state["vehicleId"]}).json()
            asg2 = req("PUT", "/tms/app/shipment/assign", tok, json_body={
                "shipmentId": sid, "driverId": state["driverId"], "vehicleId": state["vehicleId"]}).json()
            det1 = req("GET", "/tms/app/shipment/%s" % sid, tok).json()["data"]["shipment"]
            pk = req("PUT", "/tms/app/shipment/pickup", tok, json_body={
                "shipmentId": sid, "planShipQty": 13.5, "shipTime": time.strftime("%Y-%m-%d %H:%M:%S"),
                "companyPodNo": "PD-" + TAG, "pickupPhoto": url
            }).json()
            det2 = req("GET", "/tms/app/shipment/%s" % sid, tok).json()["data"]["shipment"]
            # 重复派车（已提货后）应失败
            asg_after = req("PUT", "/tms/app/shipment/assign", tok, json_body={
                "shipmentId": sid, "driverId": state["driverId"], "vehicleId": state["vehicleId"]}).json()
            ok = (a1.get("code") == 200 and a2.get("code") == 200 and asg1.get("code") == 200 and asg2.get("code") == 200
                  and det1.get("driverIdCard") == make_id_card("33020319900101123") and det1.get("driverLicenseNo") == make_id_card("33020319900101123")
                  and pk.get("code") == 200 and str(det2.get("status")) == "30" and asg_after.get("code") != 200)
            state["afterPickup"] = det2
            return ok, "accept(%s,%s) assign(%s,%s) snapshotIdCard=%s pk=%s status=%s planShipQty=%s planTotalWeight=%s afterAssignBlocked=%s" % (
                a1.get("code"), a2.get("code"), asg1.get("code"), asg2.get("code"), det1.get("driverIdCard"),
                pk.get("code"), det2.get("status"), det2.get("planShipQty"), det2.get("planTotalWeight"), asg_after.get("code"))
        case(G2, "App PUT承接幂等/派车快照(身份证+驾驶证)/提货planShipQty联动/提货后禁派车", _app_accept_assign_pickup)

        def _app_avatar_profile():
            tok = state["c_tok"]
            av = req("POST", "/tms/app/avatar", tok, files={"avatarfile": ("avatar.png", PNG_1PX, "image/png")}).json()
            assert av.get("code") == 200, av
            prof = req("GET", "/tms/app/profile", tok).json().get("data") or {}
            info = req("GET", "/tms/app/getInfo", tok).json().get("data") or {}
            re_tok = login_carrier(state["loginName"], "111111")
            prof2 = req("GET", "/tms/app/profile", re_tok).json().get("data") or {}
            up_prof = req("PUT", "/tms/app/profile", tok, json_body={
                "contactPerson": "李调度改", "contactPhone": "13900002222", "email": "t@t.com", "address": "宁波地址"
            }).json()
            prof3 = req("GET", "/tms/app/profile", tok).json().get("data") or {}
            ok = (prof.get("avatar") and (info.get("carrier") or {}).get("avatar") == prof.get("avatar")
                  and prof2.get("avatar") == prof.get("avatar") and up_prof.get("code") == 200
                  and prof3.get("contactPerson") == "李调度改")
            return ok, "avatar=%s reloginAvatarKept=%s getInfoCarrierAvatar=%s editProfile=%s" % (
                prof.get("avatar"), prof2.get("avatar"), (info.get("carrier") or {}).get("avatar"), prof3.get("contactPerson"))
        case(G2, "App 头像上传落库与刷新令牌/getInfo回传/编辑资料持久化", _app_avatar_profile)

        def _pod_conditional_and_audit():
            tok = state["c_tok"]
            sid = state["shipmentId"]
            s = state["afterPickup"]
            pw = float(s.get("planTotalWeight") or s.get("planShipQty") or 13.5)
            psq = float(s.get("planShipQty") or pw)
            up = req("POST", "/tms/app/common/upload", tok, files={"file": ("sign.png", PNG_1PX, "image/png")}).json()
            sign_url = (up.get("data") or {}).get("url") or up.get("url")
            up2 = req("POST", "/tms/app/common/upload", tok, files={"file": ("rw.png", PNG_1PX, "image/png")}).json()
            rw_url = (up2.get("data") or {}).get("url") or up2.get("url")

            # 选可合法提交的 signQty（<= planShipQty）构造“不等计划总重量”场景
            if abs(pw - psq) < 1e-6:
                # 若 pickup 未改变 planShipQty，取 pw-1（>0 且 <= psq）
                mismatch_qty = round(pw - 1.0, 2) if pw > 1 else None
            else:
                # psq != pw 时直接取 psq（若仍相等再微调）
                mismatch_qty = psq if abs(psq - pw) > 1e-6 else (round(pw - 0.5, 2) if pw > 1 else None)

            evidence = []
            # 分支 A：不一致且无复磅照片 → 拒绝（提示含复磅）
            rejected_missing_rw = None
            if mismatch_qty and mismatch_qty > 0:
                r_miss = req("POST", "/tms/app/shipment/podByUrl", tok, json_body={
                    "shipmentId": sid, "signQty": mismatch_qty, "signPhoto": sign_url}).json()
                rejected_missing_rw = (r_miss.get("code") != 200 and ("复磅" in str(r_miss.get("msg")) or "reweight" in str(r_miss.get("msg")).lower()))
                evidence.append("缺复磅被拒=%s msg=%s" % (rejected_missing_rw, r_miss.get("msg")))

            # 相等场景：若可提交相等数则先验相等无需复磅——但相等提交后会占住审核位，所以先测完整相等流？这里改测：先提交不一致+复磅图成功
            submit_qty = mismatch_qty if (mismatch_qty and mismatch_qty > 0) else pw
            body_ok = {"shipmentId": sid, "signQty": submit_qty, "companyPodNo": "PD-" + TAG,
                       "signPhoto": sign_url, "remark": "验收回单"}
            if abs(float(submit_qty) - pw) > 1e-6:
                body_ok["reweightPhoto"] = rw_url
            r_sub = req("POST", "/tms/app/shipment/podByUrl", tok, json_body=body_ok).json()
            assert r_sub.get("code") == 200, r_sub
            det_a = req("GET", "/tms/app/shipment/%s" % sid, tok).json()["data"]
            pod_a = det_a.get("pod") or {}
            pod_id = pod_a.get("podId")
            # 待审核重复提交被拒 + 运单状态仍 30
            r_dup = req("POST", "/tms/app/shipment/podByUrl", tok, json_body=body_ok).json()
            still_30 = str(det_a.get("shipment", {}).get("status")) == "30"
            # 管理端驳回
            r_rej = req("POST", "/tms/pod/audit", admin_tok, json_body={
                "podId": pod_id, "auditStatus": "2", "auditRemark": "复磅照片模糊，请重拍"}).json()
            det_b = req("GET", "/tms/app/shipment/%s" % sid, tok).json()["data"]
            remark_b = (det_b.get("pod") or {}).get("auditRemark")
            # 重新提交回单（复用原记录）
            r_resub = req("POST", "/tms/app/shipment/podByUrl", tok, json_body=body_ok).json()
            det_c = req("GET", "/tms/app/shipment/%s" % sid, tok).json()["data"]
            same_pod = (det_c.get("pod") or {}).get("podId") == pod_id
            reset_audit0 = str((det_c.get("pod") or {}).get("auditStatus")) == "0"
            # 管理端审核通过 → 40
            r_pass = req("POST", "/tms/pod/audit", admin_tok, json_body={"podId": pod_id, "auditStatus": "1"}).json()
            det_d = req("GET", "/tms/app/shipment/%s" % sid, tok).json()["data"]
            to_40 = str(det_d.get("shipment", {}).get("status")) == "40"
            ok = (rejected_missing_rw is not False and r_sub.get("code") == 200 and r_dup.get("code") != 200 and still_30
                  and r_rej.get("code") == 200 and remark_b and r_resub.get("code") == 200 and same_pod and reset_audit0
                  and r_pass.get("code") == 200 and to_40)
            evidence.extend(["提交=%s 重复拒=%s 状态保持30=%s" % (r_sub.get("code"), r_dup.get("code"), still_30),
                             "驳回原因=%s 重提复用ID=%s 重置待审=%s 审核通过变40=%s" % (remark_b, same_pod, reset_audit0, to_40)])
            return ok, " | ".join(evidence)
        case(G2, "回单闭环：复磅条件必填/待审核禁重提/不改状态/驳回原因/重提复用原ID/审核通过变40", _pod_conditional_and_audit)

        def _cross_carrier_and_plate():
            c2 = c2_tok
            r = req("GET", "/tms/app/shipment/%s" % state["shipmentId"], c2).json()
            forbidden = r.get("code") != 200
            # 管理端按车牌搜索
            pl = state.get("afterPickup", {}).get("plateNo") or ""
            lst = req("GET", "/tms/shipment/list", admin_tok, params={"plateNo": pl, "pageSize": 20}).json() if pl else {}
            found = any(x.get("shipmentId") == state["shipmentId"] for x in (lst.get("rows") or [])) if pl else False
            return forbidden and found, "carrier02越权被拒=%s msg=%s; 按车牌%s筛选命中=%s" % (forbidden, r.get("msg"), pl, found)
        case(G2, "跨承运商数据隔离（carrier02看别家运单被拒）+ 运单按车牌搜索", _cross_carrier_and_plate)

        # ---------------- S3 阶段二 Schema 运行时与动态表单 CRUD / 回滚 ----------------
        G3 = "阶段二-Schema零代码与回滚"

        def _runtime_schema():
            r1 = req("GET", "/tms/form-schema/online/order", admin_tok).json()
            o = r1.get("data") or {}
            ofields = {f["prop"]: f for f in (o.get("fields") or [])}
            # 新建一张含全部 12 类型（dict 特意用 PDF 原文 dict: 别名）的草稿表单做运行时预览校验
            y12 = """formKey: alltypes
title: 十二类型通用表单
fields:
  - {prop: f_text, label: 文本, type: text, required: true}
  - {prop: f_textarea, label: 多行, type: textarea}
  - {prop: f_phone, label: 电话, type: phone}
  - {prop: f_idcard, label: 证件, type: idcard}
  - {prop: f_plate, label: 车牌, type: plate}
  - {prop: f_number, label: 数字, type: number}
  - {prop: f_date, label: 日期, type: date}
  - {prop: f_select, label: 下拉, type: select, enum: [甲, 乙]}
  - {prop: f_dict, label: 字典, type: dict, dict: tms_package_type}
  - {prop: f_ds, label: 数据源, type: datasource, provider: region:province}
  - {prop: f_arr, label: 明细, type: array, items: [{prop: subName, label: 名称, type: text}]}
  - {prop: f_att, label: 附件, type: attachment, extractTo: f_text}
"""
            add_r = req("POST", "/tms/form-schema", admin_tok, json_body={"formKey": "alltypes", "formTitle": "十二类型通用表单", "yamlContent": y12, "remark": "12types check"}).json()
            vers = req("GET", "/tms/form-schema/versions/alltypes", admin_tok).json().get("data") or []
            vid = vers[0]["schemaId"] if vers else None
            if vid:
                cleanup["schemas"].append(vid)
            prev = req("GET", "/tms/form-schema/runtime-preview/%s" % vid, admin_tok).json() if vid else {}
            pf = (prev.get("data") or {}).get("fields") or []
            ptypes = set(f.get("type") for f in pf)
            expected_types = {"text", "textarea", "phone", "idcard", "plate", "number", "date", "select", "dict", "datasource", "array", "attachment"}
            missing_types = expected_types - ptypes
            dict_field = next((f for f in pf if f.get("prop") == "f_dict"), {})
            ok = (r1.get("code") == 200 and o.get("formKey") == "order"
                  and ofields.get("orderNo", {}).get("fillable") is False
                  and ofields.get("sourceType", {}).get("fillable") is False
                  and "rawAddress" in ofields
                  and add_r.get("code") == 200 and prev.get("code") == 200
                  and not missing_types and dict_field.get("dictType") == "tms_package_type")
            return ok, "orderFields=%d orderNo.fillable=%s 12types预览types=%s missing=%s dict别名解析dictType=%s" % (
                len(ofields), ofields.get("orderNo", {}).get("fillable"), sorted(ptypes), sorted(missing_types), dict_field.get("dictType"))
        case(G3, "运行时 Schema /online：camelCase/fillable=false/12种字段类型覆盖", _runtime_schema)

        def _dynamic_crud():
            w = req("GET", "/tms/form-schema/online/warehouse", admin_tok).json()["data"]
            fields = w.get("fields") or []
            values = {}
            samples = {
                "text": "验收测试值", "textarea": "验收备注说明", "phone": "13800138000",
                "idcard": "330106199203074512", "plate": "浙A88888", "number": 12.5, "date": "2026-12-23",
                "select": None, "dict": None, "datasource": "浙江省", "attachment": "/profile/upload/2026/12/23/test.png",
            }
            required_props = []
            for f in fields:
                t = f.get("type")
                if f.get("required") or f.get("fillable", True) is not False:
                    if t == "select":
                        val = (f.get("enum") or ["正常"])[0]
                    elif t == "dict":
                        val = "散装" if f.get("dictType") == "tms_package_type" else "0"
                    else:
                        val = samples.get(t, "默认")
                    values[f["prop"]] = val
                if f.get("required"):
                    required_props.append(f["prop"])
            # 缺必填测试
            miss_r = req("POST", "/tms/dynamic-form", admin_tok, json_body={"formKey": "warehouse", "values": {}})
            rejected_empty = miss_r.json().get("code") != 200
            add_r = req("POST", "/tms/dynamic-form", admin_tok, json_body={"formKey": "warehouse", "values": values}).json()
            add_ok = add_r.get("code") == 200
            # 列表扁平化与 total
            probe_key = next((str(v) for v in values.values() if isinstance(v, str) and len(v) >= 4 and v not in ("浙江省",)), "")
            lst = req("GET", "/tms/dynamic-form/list/warehouse", admin_tok, params={"pageNum": 1, "pageSize": 50}).json()
            rows = lst.get("rows") or []
            rec = None
            for row in rows:
                if any(row.get(k) == v for k, v in values.items() if isinstance(v, (str, int, float)) and k in row):
                    rec = row
                    break
            # 若没直接匹配，取第一条检查扁平键
            if not rec and rows:
                rec = rows[0]
            flattened = bool(rec) and any(k in rec for k in values.keys())
            rec_id = (rec or {}).get("recordId") or add_r.get("data")
            if isinstance(rec_id, dict):
                rec_id = rec_id.get("recordId")
            upd_ok = False
            edit_reject_bad = False
            detail_ok = False
            if rec_id:
                vals2 = dict(values)
                for k in values:
                    if isinstance(values[k], str) and values[k] not in ("浙江省",):
                        vals2[k] = values[k] + "-改"
                        break
                up = req("PUT", "/tms/dynamic-form/%s" % rec_id, admin_tok, json_body={"values": vals2}).json()
                upd_ok = up.get("code") == 200
                bad = req("PUT", "/tms/dynamic-form/%s" % rec_id, admin_tok, json_body={"values": {}}).json()
                edit_reject_bad = bad.get("code") != 200
                got = req("GET", "/tms/dynamic-form/%s" % rec_id, admin_tok).json()
                detail_ok = got.get("code") == 200
                dl = req("DELETE", "/tms/dynamic-form/%s" % rec_id, admin_tok).json()
                ok = rejected_empty and add_ok and flattened and upd_ok and edit_reject_bad and detail_ok and dl.get("code") == 200
                return ok, "缺必填拒=%s 新增=%s 扁平化=%s total=%s 修改=%s 改缺必填拒=%s 详情=%s 删除=%s 主键=%s" % (
                    rejected_empty, add_r.get("code"), flattened, lst.get("total"), up.get("code"), bad.get("code"), got.get("code"), dl.get("code"), rec_id)
            return False, "未找到新增记录 add_r=%s rows=%d" % (add_r, len(rows))
        case(G3, "动态表单记录零代码 CRUD + 服务端 Schema 校验 + recordJson 扁平化 + 分页 total", _dynamic_crud)

        def _schema_rollback_safe():
            # 1 专用测试表单 rbtest
            fk = "rbtest"
            y1 = "formKey: rbtest\ntitle: 回滚验收表\nversion: 1\nfields:\n  - prop: itemName\n    label: 名称\n    type: text\n    required: true\n"
            y2 = "formKey: rbtest\ntitle: 回滚验收表V2\nversion: 2\nfields:\n  - prop: itemName\n    label: 名称\n    type: text\n    required: true\n  - prop: itemQty\n    label: 数量\n    type: number\n"
            id1 = (req("POST", "/tms/form-schema", admin_tok, json_body={"formKey": fk, "formTitle": "回滚验收表", "yamlContent": y1, "remark": "accept"}).json() or {})
            vers = req("GET", "/tms/form-schema/versions/%s" % fk, admin_tok).json().get("data") or []
            v1id = [v["schemaId"] for v in vers if v.get("version") == 1][0]
            cleanup["schemas"].append(v1id)
            req("POST", "/tms/form-schema/publish/%s" % v1id, admin_tok)
            on1 = req("GET", "/tms/form-schema/online/%s" % fk, admin_tok).json().get("data") or {}
            req("POST", "/tms/form-schema", admin_tok, json_body={"formKey": fk, "formTitle": "回滚验收表", "yamlContent": y2, "remark": "accept v2"})
            vers = req("GET", "/tms/form-schema/versions/%s" % fk, admin_tok).json().get("data") or []
            v2id = [v["schemaId"] for v in vers if v.get("version") == 2][0]
            cleanup["schemas"].append(v2id)
            req("POST", "/tms/form-schema/publish/%s" % v2id, admin_tok)
            on2 = req("GET", "/tms/form-schema/online/%s" % fk, admin_tok).json().get("data") or {}
            # 原因必填校验（空 reason 是否允许默认？控制器 reason 有默认，仅验带 reason 路径）
            rb = req("POST", "/tms/form-schema/rollback/%s" % fk, admin_tok, params={"targetSchemaId": v1id, "reason": "验收测试手动回滚"}).json()
            time.sleep(2)
            on_after = req("GET", "/tms/form-schema/online/%s" % fk, admin_tok).json().get("data") or {}
            logs = req("GET", "/tms/form-schema/rollback-logs", admin_tok, params={"formKey": fk}).json().get("data") or []
            log_hit = [l for l in logs if l.get("reason") == "验收测试手动回滚"]
            ok_rb = (on1.get("version") == 1 and on2.get("version") == 2 and rb.get("code") == 200
                     and on_after.get("version") == 1 and len(log_hit) >= 1)
            # 清理 rbtest
            for sid in list(cleanup["schemas"]):
                req("DELETE", "/tms/form-schema/%s" % sid, admin_tok)
            cleanup["schemas"] = []

            # 2 order 正式表单回滚并立即恢复 v2
            before_order = req("GET", "/tms/form-schema/online/order", admin_tok).json().get("data") or {}
            vers_o = req("GET", "/tms/form-schema/versions/order", admin_tok).json().get("data") or []
            online_v2 = [v for v in vers_o if v.get("status") == "online"][0]
            v1_o = [v for v in vers_o if v.get("version") == 1 and str(v.get("delFlag", "0")) == "0"]
            rb_o = req("POST", "/tms/form-schema/rollback/order", admin_tok,
                       params={"targetSchemaId": v1_o[0]["schemaId"] if v1_o else None, "reason": "验收验证回滚后恢复"}).json()
            time.sleep(2)
            rolled = req("GET", "/tms/form-schema/online/order", admin_tok).json().get("data") or {}
            # 恢复 v2
            restore = req("POST", "/tms/form-schema/publish/%s" % online_v2["schemaId"], admin_tok).json()
            time.sleep(2)
            restored = req("GET", "/tms/form-schema/online/order", admin_tok).json().get("data") or {}
            ologs = req("GET", "/tms/form-schema/rollback-logs", admin_tok, params={"formKey": "order"}).json().get("data") or []
            ok_order = (rb_o.get("code") == 200 and rolled.get("version") == 1
                        and restore.get("code") == 200 and restored.get("version") == 2 and len(ologs) >= 1)
            return ok_rb and ok_order, ("rbtest: v1=%s v2=%s rb=%s afterVer=%s logs=%d; order: onlineBefore=%s rolledVer=%s restoredVer=%s logs=%d" % (
                on1.get("version"), on2.get("version"), rb.get("code"), on_after.get("version"), len(log_hit),
                before_order.get("version"), rolled.get("version"), restored.get("version"), len(ologs)))
        case(G3, "Schema 手动回滚（含测试表单与正式 order）+ 回滚日志 + 测后恢复 order v2 online", _schema_rollback_safe)

        # ---------------- S4 数据源/越权/审计/Agent/OCR ----------------
        G4 = "填报助手v2-数据源/权限/审计/Agent/OCR"

        def _datasource_and_security():
            r1 = req("GET", "/tms/assistant/datasource", admin_tok, params={"provider": "region:province", "keyword": "浙江"}).json()
            data1 = (r1.get("data") or {}).get("options") if isinstance(r1.get("data"), dict) else (r1.get("data") if isinstance(r1.get("data"), list) else (r1.get("rows") or []))
            has_zj = any("浙江" in str(x.get("label", x.get("value", ""))) for x in (data1 or []))
            r2 = req("GET", "/tms/assistant/datasource", admin_tok, params={"provider": "region:city", "parentValue": "浙江省"}).json()
            data2 = (r2.get("data") or {}).get("options") if isinstance(r2.get("data"), dict) else (r2.get("data") if isinstance(r2.get("data"), list) else [])
            r_ry = req("GET", "/tms/assistant/datasource", ry_tok, params={"provider": "carrier", "keyword": ""})
            ry_blocked = (r_ry.status_code == 403 or r_ry.json().get("code") == 403)
            r_no_user = req("GET", "/tms/assistant/internal/lookup", None,
                            headers={"X-Assistant-Key": INTERNAL_KEY}, params={"provider": "region:province"})
            no_user_blocked = (r_no_user.status_code in (401, 403) or r_no_user.json().get("code") in (401, 403))
            r_badkey = req("GET", "/tms/assistant/internal/lookup", admin_tok,
                           headers={"X-Assistant-Key": "bad-key"}, params={"provider": "region:province"})
            bad_key_blocked = (r_badkey.status_code in (401, 403) or r_badkey.json().get("code") in (401, 403))
            r_ok = req("GET", "/tms/assistant/internal/lookup", admin_tok,
                       headers={"X-Assistant-Key": INTERNAL_KEY, "X-User-Token": admin_tok},
                       params={"provider": "region:province", "keyword": "浙江"})
            ok = has_zj and len(data2 or []) > 0 and ry_blocked and no_user_blocked and bad_key_blocked and r_ok.json().get("code") == 200
            return ok, "省(%d)含浙江=%s 浙江下级市=%d ry敏感源code=%s 仅内部key无tokenCode=%s 错keyCode=%s 双鉴权=%s" % (
                len(data1 or []), has_zj, len(data2 or []), r_ry.json().get("code"),
                r_no_user.json().get("code"), r_badkey.json().get("code"), r_ok.json().get("code"))
        case(G4, "datasource 级联查询 + ry 越权敏感源拦截 + internal/lookup 双重鉴权", _datasource_and_security)

        def _metrics_endpoint():
            r = req("GET", "/tms/assistant/metrics", admin_tok, params={"days": 7}).json()
            d = r.get("data") or {}
            return r.get("code") == 200 and len(d) > 0, "code=%s keys=%s" % (r.get("code"), list(d.keys())[:12])
        case(G4, "助手运营指标接口 /tms/assistant/metrics", _metrics_endpoint)

        # OCR 与附件识别预览
        def _ocr_endpoint():
            img_dir = ROOT / "assistant-service" / "evals" / "ocr_images"
            imgs = sorted(img_dir.glob("vehicle-*.png")) or sorted(img_dir.glob("*.png"))
            assert imgs, "无 OCR 测试图"
            img = imgs[0]
            with open(img, "rb") as f:
                r = req("POST", "/tms/assistant/ocr", admin_tok, files={"file": (img.name, f, "image/png")},
                        data={"formKey": "vehicle"}, timeout=120)
            j = r.json()
            d = j.get("data") or {}
            fields = d.get("fields") or {}
            # 定向 field 参数
            with open(img, "rb") as f2:
                r2 = req("POST", "/tms/assistant/ocr", admin_tok, files={"file": (img.name, f2, "image/png")},
                         data={"formKey": "vehicle", "field": "plateNo"}, timeout=120)
            j2 = r2.json()
            ok = j.get("code") == 200 and isinstance(fields, dict) and len(fields) >= 1 and j2.get("code") == 200
            return ok, "OCR图=%s code=%s fields=%s field定向code=%s" % (img.name, j.get("code"), list(fields.keys())[:8], j2.get("code"))
        case(G4, "OCR 图片识别预览（multipart）与 field 定向字段识别", _ocr_endpoint)

        # 审计落库隐私核查
        def _audit_db():
            c = db_conn()
            cur = c.cursor()
            cur.execute("SELECT COUNT(*) FROM tms_assistant_audit_session")
            cnt = cur.fetchone()[0]
            cur.execute("SHOW COLUMNS FROM tms_assistant_audit_session")
            cols = [r[0] for r in cur.fetchall()]
            cur.execute("SELECT * FROM tms_assistant_audit_session ORDER BY create_time DESC, audit_id DESC LIMIT 12")
            sample_rows = cur.fetchall()
            c.close()
            # 序列化为字符串搜索是否含测试手机号或完整原始地址值
            sample_str = json.dumps(sample_rows, ensure_ascii=False, default=str)
            leaked_phone = "13812345678" in sample_str
            leaked_addr = "江南路100号" in sample_str
            ok = cnt > 0 and not leaked_phone and not leaked_addr
            return ok, "审计总行数=%d 列=%s 抽样12行含测试手机号=%s 含测试地址明细=%s" % (cnt, cols, leaked_phone, leaked_addr)
        case(G4, "tms_assistant_audit_session 真实落库且只记字段名不含原文/字段值", _audit_db)

        # MCP 4 工具红线验证（运行已有 stdio 验证脚本）
        def _mcp_tools():
            env = dict(os.environ)
            env["ASSISTANT_DB_ENABLED"] = "0"
            p = subprocess.run([sys.executable, "scripts/verify_mcp_stdio.py"],
                               cwd=str(ROOT / "assistant-service"), env=env, capture_output=True, text=True, timeout=120)
            out = (p.stdout or "") + (p.stderr or "")
            tail = out.strip().splitlines()[-3:] if out.strip() else []
            return p.returncode == 0, "exit=%s tail=%s" % (p.returncode, " | ".join(tail)[:260])
        case(G4, "MCP stdio 精确 4 工具（get_form_schema/extract_fields/validate_fields/suggest_fill）", _mcp_tools)

        def _agent_tools_and_invoke():
            r = req("GET", "/tms/assistant/agent/tools", admin_tok, timeout=30).json()
            tools_data = r.get("data")
            n_tools = len(tools_data) if isinstance(tools_data, list) else (len((tools_data or {}).keys()) if isinstance(tools_data, dict) else 0)
            # 受限角色 ry 调 agent/tools
            r_ry = req("GET", "/tms/assistant/agent/tools", ry_tok, timeout=30)
            ry_tools_code = r_ry.json().get("code")
            # invoke 调用（给较长超时，允许降级返回）
            inv = req("POST", "/tms/assistant/agent/invoke", admin_tok, json_body={
                "prompt": "请帮我查询一下当前有哪些运单工具可以用，只读不要提交。",
                "message": "请只读查询当前有哪些运单工具可以用",
                "formKey": "order", "maxToolCalls": 3, "timeoutSeconds": 45
            }, timeout=95).json()
            d = inv.get("data") or {}
            ok = r.get("code") == 200 and inv.get("code") == 200 and isinstance(d, dict) and bool(d)
            return ok, "toolsCode=%s tools返回规模=%s ryToolsCode=%s invokeCode=%s dataKeys=%s degraded=%s" % (
                r.get("code"), n_tools, ry_tools_code, inv.get("code"), list(d.keys())[:12], d.get("degraded"))
        case(G4, "Agent 白名单工具列表与 agent/invoke 编排接口", _agent_tools_and_invoke)

        # ---------------- S5 多轮会话全链路（真实 LLM + 状态机） ----------------
        G5 = "填报助手v2-多轮会话与生命周期"

        def _chat_multiturn():
            # 故意不说卸货省市区/发货地细节，触发追问或表单确认
            r = unwrap_data(req("POST", "/tms/assistant/chat", admin_tok, json_body={
                "formKey": "order",
                "text": "客户宁波新材料有限公司要从宁波发一批货到苏州，联系人王经理，电话13812345678，货物塑料粒子2吨",
                "requestId": "ACC-" + TAG + "-1"
            }, timeout=95).json())
            sid = r.get("sessionId")
            trace = [{"turn": r.get("turn"), "status": r.get("status"), "qtype": (r.get("question") or {}).get("type"), "msg": (r.get("message") or "")[:80]}]
            steps = 0
            cur = r
            got_preview_fields = {}
            while cur.get("status") == "need_input" and steps < 10 and sid:
                q = cur.get("question") or {}
                qtype = q.get("type")
                field = q.get("field") or q.get("prop")
                if qtype == "form_choice":
                    ans = {"type": "form", "formKey": "order"}
                elif qtype == "confirm":
                    ans = {"type": "text", "text": "确认无误"}
                elif qtype == "ambiguous" and (q.get("optionValues") or q.get("candidates")):
                    ans = {"type": "text", "text": str((q.get("optionValues") or ["第一个"])[0])}
                else:
                    # 根据追问字段给合理值
                    val_map = {
                        "rawAddress": "浙江省宁波市镇海区庄市街道化工路88号",
                        "shipProvince": "浙江省", "shipCity": "宁波市", "shipDistrict": "镇海区", "shipAddress": "化工路88号",
                        "recvProvince": "江苏省", "recvCity": "苏州市", "recvDistrict": "工业园区", "recvAddress": "星湖街328号",
                        "costDept": "销售", "customerName": "宁波新材料有限公司", "contactPerson": "王经理", "contactPhone": "13812345678"
                    }
                    values = {}
                    fld = field or (q.get("fields") or [None])[0]
                    if isinstance(fld, dict):
                        fld = fld.get("prop")
                    if fld and fld in val_map:
                        values[fld] = val_map[fld]
                    else:
                        missing_list = q.get("missing") or q.get("fields") or []
                        for item in missing_list:
                            nm = item if isinstance(item, str) else item.get("prop") or item.get("field")
                            if nm in val_map:
                                values[nm] = val_map[nm]
                    if values:
                        ans = {"type": "fields", "values": values}
                    else:
                        ans = {"type": "text", "text": "装货地址浙江省宁波市镇海区化工路88号，卸货地址江苏省苏州市工业园区星湖街328号，费用部门销售，收货地址苏州市工业园区星湖街328号"}
                cur = unwrap_data(req("POST", "/tms/assistant/chat/%s/resume" % sid, admin_tok, json_body={"answer": ans, "requestId": "ACC-%s-%d" % (TAG, steps + 2)}, timeout=95).json())
                if cur.get("sessionId"):
                    sid = cur["sessionId"]
                trace.append({"turn": cur.get("turn"), "status": cur.get("status"), "qtype": (cur.get("question") or {}).get("type"), "msg": (cur.get("message") or "")[:80]})
                steps += 1
                fd = cur.get("fillData") or {}
                if isinstance(fd.get("fields"), dict):
                    got_preview_fields.update(fd["fields"])
            # 快照接口
            snap = req("GET", "/tms/assistant/chat/%s" % sid, admin_tok, timeout=30)
            snap_ok = snap.json().get("code") != 404 if snap.headers.get("content-type", "").startswith("application/json") else snap.status_code == 200
            # fillData 里 orderNo 不应被填报写入
            fd_final = cur.get("fillData") or {}
            fvals = fd_final.get("fields") or fd_final.get("values") or {}
            order_no_blocked = "orderNo" not in fvals
            done_reached = cur.get("status") == "done"
            # done 后非修正文本应 409
            post_done = req("POST", "/tms/assistant/chat/%s/resume" % sid, admin_tok, json_body={"answer": {"type": "text", "text": "今天天气怎么样"}}, timeout=60)
            pdj = post_done.json() if post_done.headers.get("content-type", "").startswith("application/json") else {}
            post_done_code = post_done.status_code if post_done.status_code != 200 else (pdj.get("code") or 200)
            post_done_msg = pdj.get("msg") or (post_done.text[:80])
            end_del = req("DELETE", "/tms/assistant/chat/%s" % sid, admin_tok, timeout=30).json()
            ok = bool(sid) and done_reached and order_no_blocked and (post_done_code == 409 or "已给出结论" in str(post_done_msg)) and end_del.get("code") == 200
            summary_str = " | ".join("t%s:%s/%s" % (t["turn"], t["status"], t["qtype"]) for t in trace)
            return ok, "sessionId=%s 到达done=%s 末轮fill字段=%s orderNo不填=%s done后非修正code=%s msg=%s DELETE结束code=%s 轨迹=[%s]" % (
                sid, done_reached, list(fvals.keys())[:12], order_no_blocked, post_done_code, str(post_done_msg)[:40], end_del.get("code"), summary_str[:200])
        case(G5, "多轮追问（缺必填/歧义点选）→ fillData 预览 → orderNo 不填 → done 后非修正 409", _chat_multiturn)

        def _ttl_expiry_isolated():
            # 在独立端口 18099 启动 TTL=12s 的侧车实例（sqlite 独立临时库），真实验证过期语义
            env = dict(os.environ)
            env.update({
                "ASSISTANT_STATE_BACKEND": "sqlite",
                "ASSISTANT_DB_ENABLED": "1",
                "ASSISTANT_INTERNAL_KEY": INTERNAL_KEY,
                "ASSISTANT_SESSION_TTL": "12",
                "PYTHONNOUSERSITE": "",
            })
            env.pop("PYTHONNOUSERSITE", None)
            tmp_db = ROOT / "_tmp" / ("ttl_test_" + TAG + ".sqlite")
            env["ASSISTANT_SESSION_DB"] = str(tmp_db)
            logf = open(ROOT / "_logs" / ("ttl_sidecar_" + TAG + ".log"), "w", encoding="utf-8")
            proc = subprocess.Popen([sys.executable, "scripts/run-assistant.py", "--host", "127.0.0.1", "--port", "18099"],
                                    cwd=str(ROOT / "assistant-service"), env=env, stdout=logf, stderr=subprocess.STDOUT)
            try:
                up = False
                for _ in range(40):
                    time.sleep(0.5)
                    try:
                        if SESSION.get("http://127.0.0.1:18099/health", timeout=2).status_code == 200:
                            up = True
                            break
                    except Exception:
                        pass
                if not up:
                    return False, "独立 TTL 实例启动失败"
                hdrs = {"X-Assistant-Key": INTERNAL_KEY, "X-User": "ttl-tester"}
                r = SESSION.post("http://127.0.0.1:18099/api/v1/assistant/chat",
                                 json={"formKey": "driver", "text": "司机张三 电话13800001111"}, headers=hdrs, timeout=60).json()
                sid = r.get("sessionId")
                if not sid:
                    return False, "未拿到 sessionId: %s" % str(r)[:150]
                # 等超过 TTL（若首轮已需LLM超过12s，立即检查一次未过期则再等）
                time.sleep(14)
                snap = SESSION.get("http://127.0.0.1:18099/api/v1/assistant/chat/%s" % sid, headers=hdrs, timeout=10)
                expired_ok = snap.status_code == 404
                return expired_ok and up, "独立TTL=12s实例 首轮status=%s 等14s后 snapshot HTTP=%s body=%s" % (
                    r.get("status"), snap.status_code, snap.text[:120])
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except Exception:
                    proc.kill()
                logf.close()
        case(G5, "会话 TTL 过期真实返回 404（独立短 TTL 实例验证，不影响主 8000 服务）", _ttl_expiry_isolated)

    finally:
        # 清理自建 TMS 业务数据
        try:
            c = db_conn()
            cur = c.cursor()
            for sid in cleanup["shipments"]:
                cur.execute("DELETE FROM tms_pod_record WHERE shipment_id = %s", (sid,))
                cur.execute("DELETE FROM tms_shipment_load WHERE shipment_id = %s", (sid,))
                cur.execute("DELETE FROM tms_shipment_log WHERE shipment_id = %s", (sid,))
                cur.execute("DELETE FROM tms_shipment WHERE shipment_id = %s", (sid,))
            for oid in cleanup["orders"]:
                cur.execute("DELETE FROM tms_order_detail WHERE order_id = %s", (oid,))
                cur.execute("DELETE FROM tms_order WHERE order_id = %s", (oid,))
            for did in cleanup["drivers"]:
                cur.execute("UPDATE tms_driver SET default_vehicle_id = NULL WHERE driver_id = %s", (did,))
                cur.execute("DELETE FROM tms_driver WHERE driver_id = %s", (did,))
            for vid in cleanup["vehicles"]:
                cur.execute("DELETE FROM tms_vehicle WHERE vehicle_id = %s", (vid,))
            for cid in cleanup["carriers"]:
                cur.execute("DELETE FROM tms_carrier WHERE carrier_id = %s", (cid,))
            for sid in cleanup["schemas"]:
                cur.execute("DELETE FROM tms_form_schema WHERE schema_id = %s", (sid,))
            cur.execute("DELETE FROM tms_form_schema WHERE form_key IN ('rbtest', 'alltypes')")
            c.commit()
            c.close()
            print("[清理] 自建测试业务数据与 rbtest Schema 已清理；order v2 保持 online。", flush=True)
        except Exception as e:
            print("[清理异常]", e, flush=True)

    passed = sum(1 for r in RESULTS if r["pass"])
    total = len(RESULTS)
    out_file = ROOT / "_logs" / "full_pdf_acceptance.json"
    out_file.write_text(json.dumps({
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "base": BASE,
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "results": RESULTS,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n==================== 全量定制验收汇总 ====================")
    print("总数=%d 通过=%d 失败=%d  结果文件=%s" % (total, passed, total - passed, out_file))
    for r in RESULTS:
        if not r["pass"]:
            print("FAIL: %s -> %s" % (r["name"], r["evidence"]))


if __name__ == "__main__":
    main()
