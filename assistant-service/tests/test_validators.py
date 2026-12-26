"""校验层单元测试（对应自查清单 C02 / C03 / C04 / C05 / C13）。

这些断言直接打在 `app/services/validators.py` 上，不经过编排层，
保证「合法性一律由代码判定」这条红线在单元级也能被复现，
即便将来编排层重构，校验口径的退化也不会被漏掉。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest  # noqa: E402

from app.services import validators as v  # noqa: E402

# 校验位正确、出生日期合法（1990-03-07）的身份证
VALID_ID = "330203199003071232"
# 校验位正确、末位为 X 的身份证
VALID_ID_X = "33020319900307015X"


# --------------------------------------------------------------------------- #
# C02 身份证
# --------------------------------------------------------------------------- #
def test_id_card_accepts_valid():
    ok, value, reason = v.check_id_card(VALID_ID)
    assert ok is True, reason
    assert value == VALID_ID


def test_id_card_last_digit_wrong():
    """末位错（GB 11643 校验位不通过）必须被驳回。"""
    ok, _, reason = v.check_id_card(VALID_ID[:-1] + ("0" if VALID_ID[-1] != "0" else "1"))
    assert ok is False
    assert "校验位" in reason


def test_id_card_too_short():
    ok, _, reason = v.check_id_card(VALID_ID[:17])
    assert ok is False
    assert "18 位" in reason


def test_id_card_too_long():
    ok, _, reason = v.check_id_card(VALID_ID + "1")
    assert ok is False
    assert "18 位" in reason


def test_id_card_illegal_birthday():
    """校验位正确但月份为 13 → 出生日期非法。"""
    ok, _, reason = v.check_id_card("330203199013071236")
    assert ok is False
    assert "出生日期" in reason


def test_id_card_lowercase_x_normalized():
    ok, value, reason = v.check_id_card(VALID_ID_X.lower())
    assert ok is True, reason
    assert value == VALID_ID_X


# --------------------------------------------------------------------------- #
# C03 手机号
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "value",
    ["13900002222", "+8613900002222", "139-0000-2222", "008613900002222"],
)
def test_phone_accepts(value):
    ok, _, reason = v.check_phone(value)
    assert ok is True, reason


@pytest.mark.parametrize("value", ["139000044444", "1390000444", "03900004444", "12900002222", "abcdefghijk"])
def test_phone_rejects(value):
    ok, _, reason = v.check_phone(value)
    assert ok is False
    assert reason


# --------------------------------------------------------------------------- #
# C04 车牌
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("value", ["浙B12345", "沪AD12345", "浙A8888挂", "浙b12345"])
def test_plate_accepts(value):
    ok, normalized, reason = v.check_plate(value)
    assert ok is True, reason
    assert normalized == value.upper()


@pytest.mark.parametrize("value", ["浙B1234", "浙B1234567", "AB12345"])
def test_plate_rejects(value):
    ok, _, reason = v.check_plate(value)
    assert ok is False
    assert reason


# --------------------------------------------------------------------------- #
# C05 日期归一化
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "value",
    ["2024年3月5日", "3/5/2024", "2024.3.5", "20240305", "2024-03-05", "2024/03/05", "2024年3月5号"],
)
def test_date_formats_normalized(value):
    ok, normalized, reason = v.normalize_date(value)
    assert ok is True, reason
    assert normalized == "2024-03-05"


@pytest.mark.parametrize("value", ["2024-13-05", "1899-01-01", "下个月初", ""])
def test_date_rejects(value):
    ok, _, reason = v.normalize_date(value)
    assert ok is False
    assert reason


# --------------------------------------------------------------------------- #
# 数值
# --------------------------------------------------------------------------- #
def test_number_strips_units_and_thousands():
    assert v.normalize_number("30吨")[:2] == (True, 30)
    assert v.normalize_number("1,200")[:2] == (True, 1200)
    assert v.normalize_number("13.5米")[:2] == (True, 13.5)


def test_number_rejects_negative():
    ok, _, reason = v.normalize_number("-5")
    assert ok is False
    assert "负数" in reason


# --------------------------------------------------------------------------- #
# 枚举归一
# --------------------------------------------------------------------------- #
def test_enum_accepts_alias():
    ok, normalized, reason = v.check_enum("大货", ["A1", "A2", "B2", "C1"])
    assert ok is True, reason
    assert normalized == "B2"


def test_enum_rejects_unknown():
    ok, _, reason = v.check_enum("Z9", ["A1", "A2", "B2", "C1"])
    assert ok is False
    assert "之一" in reason


# --------------------------------------------------------------------------- #
# validate_field 按 schema 声明分派
# --------------------------------------------------------------------------- #
def test_validate_field_dispatch():
    assert v.validate_field({"type": "idcard"}, VALID_ID)[0] is True
    assert v.validate_field({"type": "phone"}, "13900002222")[0] is True
    assert v.validate_field({"type": "plate"}, "沪AD12345")[0] is True
    assert v.validate_field({"type": "date"}, "2024年3月5日")[:2] == (True, "2024-03-05")
    assert v.validate_field({"type": "number"}, "30吨")[:2] == (True, 30)
    assert v.validate_field({"type": "select", "enum": ["蓝牌", "黄牌"]}, "黄牌")[:2] == (True, "黄牌")
    assert v.validate_field({"type": "idcard"}, "330203199003071231")[0] is False


# --------------------------------------------------------------------------- #
# C13 脱敏
# --------------------------------------------------------------------------- #
def test_mask_id_card_shape():
    assert v.mask_id_card(VALID_ID) == "3302**********1232"
    assert v.mask_id_card("") == "***"


def test_mask_phone_shape():
    assert v.mask_phone("13900002222") == "139****2222"
    assert v.mask_phone("123") == "***"


def test_mask_value_by_prop():
    assert v.mask_value("idCard", VALID_ID) == "3302**********1232"
    assert v.mask_value("phone", "13900002222") == "139****2222"
    assert v.mask_value("driverName", "王建国") == "王*国"
    # 两个字符以内无法既保留首尾又打码，直接整体打码
    assert v.mask_value("driverName", "李静") == "**"
    assert v.mask_value("driverName", "李") == "**"
