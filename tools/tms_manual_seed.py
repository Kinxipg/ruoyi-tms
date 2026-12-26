#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 TMS 手工测试补充一批数据（幂等检查：发现同标记数据会拒绝重复执行）。

生成内容（全部带备注 MARK，方便检索）：
  * 5 个承运商（附登录账号，可登录承运商端）
  * 每个承运商 1 辆车 + 1 名司机
  * 5 张待调度订单（每张 2 条明细），用于走「建运单」
  * 5 张已配载订单（各 1 条明细，生成 5 张待提货运单），用于走运单流程

用法：python tools/tms_manual_seed.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8082"
TOKEN = (ROOT / ".admin_token").read_text(encoding="utf-8-sig").strip()
HEADERS = {"Authorization": "Bearer " + TOKEN}
MARK = "手工测试-20261222"
RESULT_FILE = ROOT / "_tmp" / "tms_manual_seed_result.json"
PASSWORD = "Test@123456"

WEIGHTS = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
CHECK = ["1", "0", "X", "9", "8", "7", "6", "5", "4", "3", "2"]


def make_id_card(area: str, birth: str, seq: str) -> str:
    """按 GB 11643 算法生成 18 位身份证号。"""
    base = area + birth + seq
    assert len(base) == 17
    return base + CHECK[sum(int(base[i]) * WEIGHTS[i] for i in range(17)) % 11]


def api(method: str, path: str, **kwargs):
    resp = requests.request(method, BASE + path, headers=HEADERS, timeout=120, **kwargs)
    if resp.status_code != 200:
        raise RuntimeError("%s %s HTTP %s: %s" % (method, path, resp.status_code, resp.text[:500]))
    try:
        payload = resp.json()
    except ValueError:
        raise RuntimeError("%s %s 非 JSON: %s" % (method, path, resp.text[:500]))
    if payload.get("code") != 200:
        raise RuntimeError("%s %s 业务失败: code=%s msg=%s"
                           % (method, path, payload.get("code"), payload.get("msg")))
    return payload


def list_rows(kind: str, page_size: int = 1000):
    payload = api("GET", "/tms/%s/list" % kind,
                  params={"pageNum": 1, "pageSize": page_size})
    return payload.get("rows") or []


def check_clean():
    carriers = list_rows("carrier")
    hit = [c for c in carriers if str(c.get("carrierCode") or "").startswith("HANDTEST-")
           or c.get("remark") == MARK]
    if hit:
        raise SystemExit("检测到已存在的手工测试承运商，拒绝重复执行：%s"
                         % ", ".join(str(c.get("carrierCode")) for c in hit))
    drivers = list_rows("driver")
    hit = [d for d in drivers if str(d.get("phone") or "").startswith("13800002")]
    if hit:
        raise SystemExit("检测到已存在的手工测试司机手机号，拒绝重复执行。")
    orders = api("GET", "/tms/order/list",
                 params={"pageNum": 1, "pageSize": 1, "orderNo": "HANDTEST"}).get("total")
    if orders:
        raise SystemExit("检测到已存在 HANDTEST 订单，拒绝重复执行。")


CARRIER_SEEDS = [
    ("宁波迅捷测试物流有限公司", "HANDTEST-C01", "林晓峰", "13800001001", "handtest01",
     "浙江省宁波市鄞州区测试大道1号", "91330200HANDTEST01", 9, "月结"),
    ("上海安达测试运输有限公司", "HANDTEST-C02", "周雨桐", "13800001002", "handtest02",
     "上海市浦东新区测试路2号", "91310115HANDTEST02", 9, "月结"),
    ("广州粤通测试物流有限公司", "HANDTEST-C03", "陈志强", "13800001003", "handtest03",
     "广东省广州市黄埔区测试路3号", "91440112HANDTEST03", 6, "现结"),
    ("成都蜀运测试物流有限公司", "HANDTEST-C04", "赵文博", "13800001004", "handtest04",
     "四川省成都市双流区测试路4号", "91510116HANDTEST04", 9, "月结"),
    ("武汉长江测试运输有限公司", "HANDTEST-C05", "孙佳怡", "13800001005", "handtest05",
     "湖北省武汉市东西湖区测试路5号", "91420112HANDTEST05", 6, "现结"),
]

VEHICLE_SEEDS = [
    ("浙B9T001", "重型厢式货车", 9.6, 18.0, "浙江省宁波市"),
    ("沪A9T002", "重型半挂牵引车", 17.5, 30.0, "上海市浦东新区"),
    ("粤A9T003", "重型厢式货车", 13.0, 28.0, "广东省广州市"),
    ("川A9T004", "轻型厢式货车", 4.2, 4.5, "四川省成都市"),
    ("鄂A9T005", "重型自卸货车", 10.0, 25.0, "湖北省武汉市"),
]

DRIVER_SEEDS = [
    ("何志远", "13800002001", "330203", "19880101", "001", "A2"),
    ("徐小明", "13800002002", "310115", "19920202", "002", "B2"),
    ("黄海涛", "13800002003", "440112", "19860603", "003", "A2"),
    ("罗建平", "13800002004", "510116", "19950704", "004", "C1"),
    ("郑伟华", "13800002005", "420112", "19930905", "005", "A1"),
]

# 前 5 张待调度（两张明细），后 5 张会整单配载成运单
ORDER_SEEDS = [
    ("手工测试客户01-华东", "浙江省", "宁波市", "鄞州区", "浙江省宁波市鄞州区科技路100号",
     "江苏省", "苏州市", "工业园区", "江苏省苏州市工业园区星湖街200号", "测试联系人01",
     "13800003001", 210.5,
     [("冷轧钢板", "打托", 12.5, "吨"), ("钢卷", "打托", 8.5, "吨")]),
    ("手工测试客户02-华东", "浙江省", "杭州市", "余杭区", "浙江省杭州市余杭区文一西路300号",
     "上海市", "上海市", "浦东新区", "上海市浦东新区张江路400号", "测试联系人02",
     "13800003002", 180.0,
     [("工业尿素", "袋装", 32, "吨"), ("复合肥", "袋装", 18, "吨")]),
    ("手工测试客户03-华南", "广东省", "广州市", "黄埔区", "广东省广州市黄埔区开发大道500号",
     "广东省", "深圳市", "南山区", "广东省深圳市南山区科技南路600号", "测试联系人03",
     "13800003003", 115.0,
     [("聚丙烯颗粒", "吨桶", 18, "吨")]),
    ("手工测试客户04-西南", "四川省", "成都市", "双流区", "四川省成都市双流区物流大道700号",
     "重庆市", "重庆市", "渝北区", "重庆市渝北区空港大道800号", "测试联系人04",
     "13800003004", 310.0,
     [("铝箔卷", "打托", 8.5, "吨")]),
    ("手工测试客户05-华中", "湖北省", "武汉市", "东西湖区", "湖北省武汉市东西湖区走马岭路900号",
     "湖南省", "长沙市", "雨花区", "湖南省长沙市雨花区万家丽路1000号", "测试联系人05",
     "13800003005", 350.0,
     [("纯碱", "袋装", 25, "吨")]),
    ("手工测试客户06-华东", "江苏省", "南京市", "江宁区", "江苏省南京市江宁区双龙大道111号",
     "浙江省", "杭州市", "萧山区", "浙江省杭州市萧山区市心路222号", "测试联系人06",
     "13800003006", 260.0,
     [("螺纹钢", "捆", 30, "吨")]),
    ("手工测试客户07-华东", "山东省", "青岛市", "黄岛区", "山东省青岛市黄岛区疏港路333号",
     "江苏省", "无锡市", "梁溪区", "江苏省无锡市梁溪区人民路444号", "测试联系人07",
     "13800003007", 480.0,
     [("汽车轮胎", "打托", 15, "吨")]),
    ("手工测试客户08-华东", "浙江省", "温州市", "瓯海区", "浙江省温州市瓯海区瓯海大道555号",
     "福建省", "厦门市", "思明区", "福建省厦门市思明区环岛路666号", "测试联系人08",
     "13800003008", 340.0,
     [("家具板材", "打托", 22.5, "吨")]),
    ("手工测试客户09-华中", "河南省", "郑州市", "金水区", "河南省郑州市金水区农业路777号",
     "湖北省", "武汉市", "洪山区", "湖北省武汉市洪山区珞瑜路888号", "测试联系人09",
     "13800003009", 510.0,
     [("聚氯乙烯", "吨桶", 14, "吨")]),
    ("手工测试客户10-华北", "河北省", "石家庄市", "长安区", "河北省石家庄市长安区建设大街999号",
     "北京市", "北京市", "朝阳区", "北京市朝阳区建国路101号", "测试联系人10",
     "13800003010", 290.0,
     [("玉米淀粉", "袋装", 28, "吨")]),
]


def create_carriers():
    out = []
    for i, (name, code, contact, phone, login, address, license_no, tax, settle) in enumerate(CARRIER_SEEDS):
        body = {
            "carrierName": name, "carrierCode": code, "contactPerson": contact,
            "contactPhone": phone, "email": "%s@example.com" % login,
            "address": address, "licenseNo": license_no,
            "contractStart": "2026-01-01", "contractEnd": "2028-12-31",
            "settleType": settle, "taxRate": tax, "invoiceType": "增值税专用发票",
            "loginName": login, "password": PASSWORD, "status": "0", "remark": MARK,
        }
        api("POST", "/tms/carrier", json=body)
        out.append({"index": i, "carrierName": name, "carrierCode": code,
                    "loginName": login, "password": PASSWORD})
    rows = list_rows("carrier")
    by_code = {str(r.get("carrierCode")): r for r in rows if str(r.get("carrierCode", "")).startswith("HANDTEST-")}
    if len(by_code) != len(CARRIER_SEEDS):
        raise RuntimeError("承运商创建后数量异常: %s" % sorted(by_code))
    for item in out:
        row = by_code[item["carrierCode"]]
        item.update({"carrierId": row["carrierId"], "carrierName": row["carrierName"]})
    print("[carrier] 已创建 %d 个: %s" % (len(out), ", ".join("%s(id=%s)" % (x["carrierName"], x["carrierId"]) for x in out)))
    return out


def create_vehicles(carriers):
    for i, (plate, vtype, length, load, origin) in enumerate(VEHICLE_SEEDS):
        c = carriers[i]
        body = {
            "carrierId": c["carrierId"], "plateNo": plate, "plateType": "黄牌",
            "vehicleType": vtype, "lengthM": length, "loadTon": load,
            "ownerName": c["carrierName"], "roadTransportNo": "%s测试运输%03d" % (origin, i + 1),
            "insuranceExpire": "2027-12-31", "status": "0", "remark": MARK,
        }
        api("POST", "/tms/vehicle", json=body)
    rows = list_rows("vehicle")
    by_plate = {str(r.get("plateNo")): r for r in rows if str(r.get("plateNo", "")).startswith(("浙B9T", "沪A9T", "粤A9T", "川A9T", "鄂A9T"))}
    if len(by_plate) != len(VEHICLE_SEEDS):
        raise RuntimeError("车辆创建后数量异常: %s" % sorted(by_plate))
    out = []
    for i, seed in enumerate(VEHICLE_SEEDS):
        row = by_plate[seed[0]]
        out.append({"vehicleId": row["vehicleId"], "plateNo": row["plateNo"],
                    "carrierId": row["carrierId"], "vehicleType": row.get("vehicleType")})
    print("[vehicle] 已创建 %d 辆: %s" % (len(out), ", ".join("%s(id=%s)" % (x["plateNo"], x["vehicleId"]) for x in out)))
    return out


def create_drivers(carriers, vehicles):
    for i, (name, phone, area, birth, seq, license_type) in enumerate(DRIVER_SEEDS):
        id_card = make_id_card(area, birth, seq)
        body = {
            "carrierId": carriers[i]["carrierId"], "driverName": name, "phone": phone,
            "idCard": id_card, "licenseNo": id_card, "licenseType": license_type,
            "licenseExpire": "2029-12-31", "defaultVehicleId": vehicles[i]["vehicleId"],
            "status": "0", "remark": MARK,
        }
        api("POST", "/tms/driver", json=body)
    rows = list_rows("driver")
    by_phone = {str(r.get("phone")): r for r in rows if str(r.get("phone", "")).startswith("13800002")}
    if len(by_phone) != len(DRIVER_SEEDS):
        raise RuntimeError("司机创建后数量异常: %s" % sorted(by_phone))
    out = []
    for i, seed in enumerate(DRIVER_SEEDS):
        row = by_phone[seed[1]]
        out.append({"driverId": row["driverId"], "driverName": row["driverName"],
                    "phone": row["phone"], "carrierId": row["carrierId"],
                    "idCard": row["idCard"], "licenseType": row["licenseType"]})
    print("[driver] 已创建 %d 名: %s" % (len(out), ", ".join("%s(id=%s)" % (x["driverName"], x["driverId"]) for x in out)))
    return out


def create_orders():
    out = []
    for i, seed in enumerate(ORDER_SEEDS):
        (customer, sp, sc, sd, sa, rp, rc, rd, ra, contact, phone, distance, details) = seed
        body = {
            "orderNo": "HANDTEST-20261222-%03d" % (i + 1), "sourceType": "0",
            "customerName": customer,
            "shipProvince": sp, "shipCity": sc, "shipDistrict": sd, "shipAddress": sa,
            "recvProvince": rp, "recvCity": rc, "recvDistrict": rd, "recvAddress": ra,
            "contactPerson": contact, "contactPhone": phone, "distanceKm": distance,
            "remark": MARK,
            "orderDetailList": [
                {"goodsName": g, "packageType": p, "planQty": q, "unit": u}
                for (g, p, q, u) in details
            ],
        }
        payload = api("POST", "/tms/order", json=body)
        data = payload.get("data") or {}
        order_id = data.get("orderId")
        if not order_id:
            raise RuntimeError("新增订单没有返回 orderId: %s" % str(data)[:200])
        detail = api("GET", "/tms/order/%s" % order_id).get("data") or {}
        line = {"orderId": order_id, "orderNo": body["orderNo"], "customerName": customer,
                "detailIds": [d["detailId"] for d in detail.get("orderDetailList") or []]}
        out.append(line)
    print("[order] 已创建 %d 张: %s" % (len(out), ", ".join("%s(id=%s)" % (x["orderNo"], x["orderId"]) for x in out)))
    return out


def create_shipments(orders, carriers):
    """把后 5 张订单整单配载，生成 5 张待提货运单（状态 20）。"""
    out = []
    for i in range(5, 10):
        order = orders[i]
        detail = api("GET", "/tms/order/%s" % order["orderId"]).get("data") or {}
        items = []
        total = 0.0
        for d in detail.get("orderDetailList") or []:
            qty = float(d.get("planQty") or 0) - float(d.get("dispatchedQty") or 0)
            items.append({"orderId": order["orderId"], "orderDetailId": d["detailId"], "loadQty": qty})
            total += qty
        body = {"carrierId": carriers[i - 5]["carrierId"], "transportType": "公路",
                "planTotalWeight": total, "remark": MARK, "items": items}
        payload = api("POST", "/tms/shipment/createByOrders", json=body)
        shipment = payload.get("data") or {}
        if not shipment.get("shipmentId"):
            raise RuntimeError("生成运单没有返回 shipmentId: %s" % str(shipment)[:200])
        out.append({"shipmentId": shipment["shipmentId"], "shipmentNo": shipment["shipmentNo"],
                    "orderId": order["orderId"], "status": str(shipment.get("status"))})
    print("[shipment] 已创建 %d 张待提货运单: %s"
          % (len(out), ", ".join("%s(id=%s)" % (x["shipmentNo"], x["shipmentId"]) for x in out)))
    return out


def main():
    print("目标: %s  标记: %s" % (BASE, MARK))
    check_clean()
    carriers = create_carriers()
    vehicles = create_vehicles(carriers)
    drivers = create_drivers(carriers, vehicles)
    orders = create_orders()
    shipments = create_shipments(orders, carriers)

    result = {
        "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "mark": MARK, "base": BASE,
        "carriers": carriers, "vehicles": vehicles, "drivers": drivers,
        "orders": orders, "shipments": shipments,
    }
    RESULT_FILE.parent.mkdir(parents=True, exist_ok=True)
    RESULT_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("写入结果: %s" % RESULT_FILE)

    totals = {k: api("GET", "/tms/%s/list" % k, params={"pageNum": 1, "pageSize": 1}).get("total")
              for k in ("carrier", "driver", "vehicle", "order", "shipment")}
    print("当前总数: %s" % json.dumps(totals, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
