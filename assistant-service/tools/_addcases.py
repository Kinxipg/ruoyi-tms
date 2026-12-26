"""临时脚本：向 cases.json 追加 D1 修复相关用例（跑完即删）。"""
import io
import json
from collections import OrderedDict

PATH = "tests/cases.json"

NEW = [
    {
        "id": "C1-04",
        "cov": ["C01"],
        "category": "召回",
        "title": "姓名-称谓+姓名（司机张伟，无“姓名”前缀）",
        "formKey": "driver",
        "text": "司机张伟，手机13900001111，A2驾照",
        "expect": {
            "fields": {"driverName": "张伟", "phone": "13900001111", "licenseType": "A2"},
            "fieldsOnly": ["driverName", "phone", "licenseType"],
            "missing": ["身份证号", "驾驶证号"],
            "rejected": [],
        },
    },
    {
        "id": "C1-05",
        "cov": ["C01"],
        "category": "召回",
        "title": "姓名-句首裸姓名（QA D1 原文：张伟，手机…，身份证…）",
        "formKey": "driver",
        "text": "张伟，手机13800138000，身份证330203198805124514，A2",
        "expect": {
            "fields": {
                "driverName": "张伟",
                "phone": "13800138000",
                "idCard": "330203198805124514",
                "licenseType": "A2",
            },
            "fieldsOnly": ["driverName", "phone", "idCard", "licenseType"],
            "missing": ["驾驶证号"],
            "rejected": [],
            "piiMasked": True,
        },
    },
    {
        "id": "C1-06",
        "cov": ["C01"],
        "category": "召回",
        "title": "姓名-车主+姓名不吞后面车牌（车主李强驾驶浙B12345）",
        "formKey": "vehicle",
        "text": "车主李强驾驶浙B12345，载重30吨",
        "expect": {
            "fields": {"ownerName": "李强", "plateNo": "浙B12345", "loadTon": 30},
            "fieldsOnly": ["ownerName", "plateNo", "loadTon"],
            "rejected": [],
        },
    },
    {
        "id": "C1-07",
        "cov": ["C10"],
        "category": "置信度",
        "title": "姓名-一句话两个不同的人 → 低置信只提示不回填",
        "formKey": "driver",
        "text": "司机张伟，副司机李强，手机13900001111",
        "expect": {
            "fieldsNotContains": ["driverName"],
            "lowConfidence": ["姓名"],
            "fields": {"phone": "13900001111"},
        },
    },
]

with io.open(PATH, encoding="utf-8") as fh:
    cases = json.load(fh, object_pairs_hook=OrderedDict)

existing = {item["id"] for item in cases}
added = [item for item in NEW if item["id"] not in existing]
cases.extend(added)

with io.open(PATH, "w", encoding="utf-8", newline="\n") as fh:
    json.dump(cases, fh, ensure_ascii=False, indent=2)
    fh.write("\n")

print("added:", [item["id"] for item in added], "total:", len(cases))
