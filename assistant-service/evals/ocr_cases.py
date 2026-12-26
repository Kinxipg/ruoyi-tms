"""生成 OCR 评测用的**脱敏合成**证件图 + 标注。

不采集、不使用任何真实证件照：所有号码由固定种子随机生成，
身份证校验位按 GB 11643 真实算法计算（保证能被校验器接受），
手机号一律用 170/171 虚拟号段，车牌用真实省份简称 + 随机序号。

用法（在 assistant-service 目录下）：
    python evals/ocr_cases.py --count 20
产物：
    evals/ocr_images/*.png      合成图
    evals/ocr_cases.json        标注（字段期望值 + 图片相对路径）
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Dict, List

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "evals" / "ocr_images"
OUT_JSON = ROOT / "evals" / "ocr_cases.json"

SURNAMES = "王李张刘陈杨黄赵吴周徐孙马朱胡郭何高罗郑梁谢宋唐许韩冯邓曹彭曾肖田董潘袁蔡蒋余于杜叶程魏苏吕丁任沈姚卢姜崔钟谭陆汪范金石廖贾夏韦付方白邹孟熊秦邱江尹薛闫段雷侯龙史陶黎贺顾毛郝龚邵万钱严覃武戴莫孔向汤"
GIVEN = "伟芳娜秀英敏静丽强磊军洋勇艳杰娟涛明超秀霞平刚桂香建国志强晓明海燕丹丹文博宇航子涵雨欣思远嘉豪"
PLATE_PROVINCES = "京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼"
PLATE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789"

# 车主/驾驶员/客户等公司与地址素材（全部虚构）
CITIES = [
    ("杭州市余杭区仓前街道", "宁波市北仑区港口路"),
    ("上海市嘉定区安亭镇", "苏州市吴中区木渎镇"),
    ("广州市白云区太和镇", "深圳市宝安区松岗街道"),
    ("南京市江宁区秣陵街道", "合肥市蜀山区南七街道"),
    ("成都市新都区大丰街道", "重庆市渝北区龙溪街道"),
]
COMPANIES = ["杭州冷链物流有限公司", "宁波顺达供应链有限公司", "上海联运运输有限公司", "苏州捷运物流有限公司"]
VEHICLE_TYPES = ["重型半挂牵引车", "重型厢式货车", "中型普通货车", "重型自卸货车"]


def _rand_digits(rng: random.Random, n: int) -> str:
    return "".join(rng.choice("0123456789") for _ in range(n))


def _id_card(rng: random.Random) -> str:
    """GB 11643-1999 校验位算法，生成的号码能通过真实校验。"""
    region = rng.choice(["330102", "310114", "440305", "320115", "510114"])
    # 年月日合法化（避免 13 月 / 32 日这类 OCR 认得出但校验器不认的号）
    year = rng.randint(1965, 2000)
    month = rng.randint(1, 12)
    day = rng.randint(1, 28)
    body = f"{region}{year:04d}{month:02d}{day:02d}{_rand_digits(rng, 3)}"
    weights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    check = "10X98765432"[sum(int(c) * w for c, w in zip(body, weights)) % 11]
    return body + check


def _phone(rng: random.Random) -> str:
    return rng.choice(["170", "171"]) + _rand_digits(rng, 8)


def _plate(rng: random.Random) -> str:
    return rng.choice(PLATE_PROVINCES) + rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") + _rand_digits(rng, 5)


def _name(rng: random.Random) -> str:
    return rng.choice(SURNAMES) + rng.choice(GIVEN) + (rng.choice(GIVEN) if rng.random() < 0.35 else "")


def _date(rng: random.Random, year_from: int = 2026, year_to: int = 2032) -> str:
    return f"{rng.randint(year_from, year_to):04d}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"


def make_driver(rng: random.Random) -> Dict:
    name, idc, lic = _name(rng), _id_card(rng), _phone(rng)
    ltype = rng.choice(["A1", "A2", "B2", "C1"])  # 必须落在 driver 表单 licenseType 的合法枚举内
    expire = _date(rng)
    expect = {"driverName": name, "idCard": idc, "licenseType": ltype, "licenseExpire": expire, "licenseNo": idc}
    lines = [
        {"text": "机动车驾驶证", "x": 240, "y": 30, "size": 40},
        {"text": f"姓名 {name}", "x": 60, "y": 110},
        {"text": f"公民身份号码 {idc}", "x": 60, "y": 175},
        {"text": f"准驾车型 {ltype}", "x": 60, "y": 240},
        {"text": f"有效期限 2019-01-01至{expire}", "x": 60, "y": 305},
        {"text": f"证号 {idc}", "x": 60, "y": 370},
    ]
    return {"kind": "driver", "formKey": "driver", "lines": lines, "expect": expect}


def make_vehicle(rng: random.Random) -> Dict:
    plate, owner = _plate(rng), _name(rng)
    vtype = rng.choice(VEHICLE_TYPES)
    transport = _rand_digits(rng, 12)
    expire = _date(rng, 2026, 2027)
    expect = {"plateNo": plate, "ownerName": owner, "vehicleType": vtype, "roadTransportNo": transport}
    lines = [
        {"text": "中华人民共和国机动车行驶证", "x": 120, "y": 30},
        {"text": f"号牌号码 {plate}", "x": 60, "y": 110},
        {"text": f"车辆类型 {vtype}", "x": 60, "y": 175},
        {"text": f"所有人 {owner}", "x": 60, "y": 240},
        {"text": f"道路运输证号 {transport}", "x": 60, "y": 305},
        {"text": f"保险到期 {expire}", "x": 60, "y": 370},
    ]
    return {"kind": "vehicle", "formKey": "vehicle", "lines": lines, "expect": expect}


def make_order(rng: random.Random) -> Dict:
    customer = rng.choice(COMPANIES)
    contact, contact_phone = _name(rng), _phone(rng)
    ship_city, recv_city = rng.choice(CITIES)
    ship = f"{ship_city}{rng.randint(1, 299)}号"
    recv = f"{recv_city}{rng.randint(1, 299)}号"
    cargo = rng.choice(["冷链生鲜", "建材钢材", "日用百货", "化工原料", "家用电器"])
    expect = {
        "customerName": customer,
        "contactPerson": contact,
        "contactPhone": contact_phone,
        "rawAddress": ship,
        "recvAddress": recv,
    }
    lines = [
        {"text": "运输委托单", "x": 258, "y": 30},
        {"text": f"客户名称 {customer}", "x": 60, "y": 110},
        {"text": f"联系人 {contact} 联系电话 {contact_phone}", "x": 60, "y": 175},
        {"text": f"提货地址 {ship}", "x": 60, "y": 240},
        {"text": f"卸货地址 {recv}", "x": 60, "y": 305},
        {"text": f"货物名称 {cargo}", "x": 60, "y": 370},
    ]
    return {"kind": "order", "formKey": "order", "lines": lines, "expect": expect}


def _font(size: int) -> ImageFont.FreeTypeFont:
    for path in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\simsun.ttc"):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def render(lines: List[Dict], path: Path, rng: random.Random) -> None:
    img = Image.new("RGB", (720, 420), (232, 234, 236))
    draw = ImageDraw.Draw(img)
    for index in range(0, 420, 3):
        shade = 228 + (index % 10)
        draw.line([(0, index), (720, index)], fill=(shade, shade - 1, shade - 2))
    for _ in range(1200):  # 轻噪点，模拟扫描
        x, y = rng.randint(0, 719), rng.randint(0, 419)
        tone = rng.randint(160, 240)
        draw.point((x, y), fill=(tone, tone, tone))
    for line in lines:
        font = _font(line.get("size", 26))
        draw.text((line["x"], line["y"]), line["text"], font=font, fill=(28, 28, 30))
    img = img.rotate(rng.uniform(-1.6, 1.6), resample=Image.BILINEAR, fillcolor=(232, 234, 236))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)


def main() -> int:
    parser = argparse.ArgumentParser(description="生成脱敏合成证件图用于 OCR 评测")
    parser.add_argument("--count", type=int, default=20, help="生成图片数量（默认 20）")
    parser.add_argument("--seed", type=int, default=20260101)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    makers = [make_driver, make_vehicle, make_order]
    cases = []
    for i in range(args.count):
        case = makers[i % len(makers)](rng)
        image_path = OUT_DIR / f"{case['kind']}-{i + 1:02d}.png"
        render(case["lines"], image_path, rng)
        case["image"] = str(image_path.relative_to(ROOT)).replace("\\", "/")
        cases.append(case)

    OUT_JSON.write_text(json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已生成 {len(cases)} 张脱敏合成图 → {OUT_DIR}")
    print(f"标注文件 → {OUT_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
