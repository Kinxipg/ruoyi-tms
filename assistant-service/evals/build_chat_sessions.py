"""生成「多轮会话」评测集（30 条 / 3 张表单 / 2~4 轮）。

为什么要生成而不是手写：手写 30 条一定会漏掉边界（身份证校验位、车牌省份简称、
座机/手机混用），生成器能保证**每一条都合法且各不相同**，同时把口径写死在代码里，
换一批数据重跑即可，不用改断言。

口径（与需求/验收对齐）：
- 每条会话若干轮，第一轮＝用户一次性说一段，后续轮＝回答助手追问；
- `expect` 列出**必须被填上**的必填字段（缺一个就算这条会话没完成）；
- `currentValues` 模拟前端表单已有值（只填空的语义靠它验证：已有值不得被覆盖）。
"""

import hashlib
import json
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat_sessions.jsonl")

ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
ID_CHECK = "10X98765432"


def make_id(area: str, birthday: str, seq: str) -> str:
    """按 GB 11643 生成合法身份证号（前 17 位 + 校验位）。"""
    body = area + birthday + seq
    assert len(body) == 17, body
    total = sum(int(ch) * w for ch, w in zip(body, ID_WEIGHTS))
    return body + ID_CHECK[total % 11]


def make_plate(prefix: str, tail: str) -> str:
    return prefix + tail


def phone(seed: str) -> str:
    """由 seed 派生一个稳定的 11 位手机号（1 开头、第二位 3-9）。"""
    digest = hashlib.md5(seed.encode("utf-8")).hexdigest()
    digits = "".join(str(int(ch, 16) % 10) for ch in digest[:9])
    return "1" + str(3 + int(digest[9], 16) % 6) + digits


NAMES = ["张伟", "李国强", "王秀英", "刘洋", "陈建军", "赵敏", "孙丽华", "周文斌", "吴海涛", "郑小芳"]
LICENSE_TYPES = ["C1", "B2", "A2", "A1"]
AREAS = ["110105", "330106", "370203", "440305", "510107", "320106"]
BIRTHDAYS = ["19870312", "19900527", "19781101", "19920918", "19850604", "19940115"]
PLATE_PREFIX = ["浙B", "京A", "沪C", "粤B", "苏E", "鲁B"]
VEHICLE_TYPES = ["重型半挂牵引车", "中型厢式货车", "轻型普通货车", "重型自卸货车"]
CUSTOMERS = ["杭州顺达物流有限公司", "宁波海通货运部", "苏州联运仓储有限公司", "嘉兴捷运商贸有限公司"]
CITIES = ["杭州市余杭区仓前街道", "宁波市北仑区新碶街道", "苏州市相城区黄埭镇", "嘉兴市秀洲区王江泾镇"]


def driver_scenario(idx: int) -> dict:
    name = NAMES[idx % len(NAMES)]
    ph = phone("driver-phone-%d" % idx)
    idc = make_id(AREAS[idx % len(AREAS)], BIRTHDAYS[idx % len(BIRTHDAYS)], "%03d" % (idx + 1))
    lic = "D3702%03d%05d" % (idx + 100, idx + 1)
    ltype = LICENSE_TYPES[idx % len(LICENSE_TYPES)]
    expiry = "20%02d-%02d-%02d" % (28 + idx % 4, 1 + idx % 12, 1 + idx % 27)

    # 轮次切分体现三种常见情况：先说基础信息 / 先说证件 / 一次说完
    style = idx % 3
    if style == 0:
        turns = [
            "师傅%s，手机%s" % (name, ph),
            "身份证%s，准驾车型%s" % (idc, ltype),
            "驾驶证号%s，有效期%s" % (lic, expiry),
        ]
    elif style == 1:
        turns = [
            "新增驾驶员，姓名%s" % name,
            "身份证%s，驾驶证号%s，准驾车型%s，电话%s" % (idc, lic, ltype, ph),
            "驾驶证有效期到%s" % expiry,
        ]
    else:
        turns = [
            "姓名%s，身份证%s，手机%s，驾驶证号%s，准驾车型%s，有效期%s"
            % (name, idc, ph, lic, ltype, expiry)
        ]
    return {
        "id": "D%02d" % (idx + 1),
        "formKey": "driver",
        "currentValues": {"carrierId": "1001"},
        "turns": turns,
        "expect": ["driverName", "phone", "idCard", "licenseNo", "licenseType"],
        "tags": ["driver", "%d-turn" % len(turns)],
    }


def vehicle_scenario(idx: int) -> dict:
    # 车牌 = 省简称 + 发牌机关字母 + 5 位（共 7 位）。多插一个字母会变成 8 位，
    # 校验器会（正确地）判"格式不合法"——早期的评测集就踩过这个，30 条里 5 条假失败。
    plate = "%s%05d" % (PLATE_PREFIX[idx % len(PLATE_PREFIX)], 10000 + idx * 137)
    vtype = VEHICLE_TYPES[idx % len(VEHICLE_TYPES)]
    ton = [18, 25, 8, 32][idx % 4]
    length = [9.6, 13.0, 4.2, 12.5][idx % 4]
    owner = NAMES[(idx + 3) % len(NAMES)]
    style = idx % 3
    if style == 0:
        turns = [
            "车牌%s，车型%s" % (plate, vtype),
            "载重%s吨，车长%s米" % (ton, length),
            "车主%s" % owner,
        ]
    elif style == 1:
        turns = [
            "登记一台%s，车牌号%s" % (vtype, plate),
            "核定载质量%s吨，车辆所有人%s" % (ton, owner),
        ]
    else:
        turns = ["车牌%s，%s，载重%s吨，车长%s米，车主%s" % (plate, vtype, ton, length, owner)]
    return {
        "id": "V%02d" % (idx + 1),
        "formKey": "vehicle",
        "currentValues": {"carrierId": "1001"},
        "turns": turns,
        "expect": ["plateNo", "vehicleType", "loadTon"],
        "tags": ["vehicle", "%d-turn" % len(turns)],
    }


def order_scenario(idx: int) -> dict:
    customer = CUSTOMERS[idx % len(CUSTOMERS)]
    person = NAMES[(idx + 5) % len(NAMES)]
    ph = phone("order-phone-%d" % idx)
    ship = CITIES[idx % len(CITIES)] + "%d号库" % (idx + 1)
    recv = CITIES[(idx + 2) % len(CITIES)] + "%d号门" % (idx + 3)
    style = idx % 3
    # 订单表单只有「客户名称」是必填：把客户放到**最后一轮**，才能真正走完多轮，
    # 否则第一轮就补齐了必填项、会话立刻 done，"多轮"根本没被测到。
    if style == 0:
        turns = ["联系人%s，电话%s" % (person, ph), "客户是%s" % customer]
    elif style == 1:
        turns = ["联系人%s，电话%s" % (person, ph), "提货地址%s，卸货地址%s" % (ship, recv), "客户%s" % customer]
    else:
        turns = ["客户%s，联系人%s，电话%s，发%s，收%s" % (customer, person, ph, ship, recv)]
    return {
        "id": "O%02d" % (idx + 1),
        "formKey": "order",
        "currentValues": {},
        "turns": turns,
        "expect": ["customerName"],
        "tags": ["order", "%d-turn" % len(turns)],
    }


def main() -> None:
    rows = []
    for i in range(10):
        rows.append(driver_scenario(i))
    for i in range(10):
        rows.append(vehicle_scenario(i))
    for i in range(10):
        rows.append(order_scenario(i))
    with open(OUT, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    total_turns = sum(len(r["turns"]) for r in rows)
    print("写出 %d 条会话 / %d 轮 → %s" % (len(rows), total_turns, OUT))


if __name__ == "__main__":
    main()
