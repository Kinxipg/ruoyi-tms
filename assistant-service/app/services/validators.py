"""字段合法性校验——**一律代码判定**，LLM 只负责抽取候选。

红线 3：身份证校验位（GB 11643）、手机号、车牌、日期归一化都必须由本模块实现，
不允许把合法性判断交给大模型。
"""

import datetime
import re
from typing import Any, Dict, List, Optional, Tuple

PROVINCE_CHARS = "京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼"

# GB 11643-1999 加权因子与校验码对照表
ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
ID_CHECK_CODES = "10X98765432"

PLATE_NORMAL = re.compile(r"^[%s][A-Z][A-HJ-NP-Z0-9]{4}[A-HJ-NP-Z0-9挂学警港澳]$" % PROVINCE_CHARS)
PLATE_NEW_ENERGY = re.compile(
    r"^[%s][A-Z](?:[A-HJ-NP-Z0-9]{5}[DF]|[DF][A-HJ-NP-Z0-9]{5})$" % PROVINCE_CHARS
)
PHONE_RE = re.compile(r"^1[3-9]\d{9}$")
ID_RE = re.compile(r"^\d{17}[\dX]$")

DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y.%m.%d",
    "%Y%m%d",
    "%Y年%m月%d日",
    "%Y年%m月%d号",
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%m.%d.%Y",
)

NUMBER_UNITS = ("吨位", "吨", "公斤", "千克", "kg", "KG", "米", "m", "M", "t", "T")


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().strip("，,。;；\"'“”‘’ ")


def normalize_id_card(value: Any) -> str:
    text = _clean(value).replace(" ", "").replace("-", "")
    return text.upper()


def check_id_card(value: Any) -> Tuple[bool, Optional[str], Optional[str]]:
    """身份证：18 位 + GB 11643 校验位 + 出生日期合法性。"""
    text = normalize_id_card(value)
    if not text:
        return False, None, "身份证号为空"
    if len(text) != 18:
        return False, text, "身份证号应为 18 位，当前 %d 位" % len(text)
    if not ID_RE.match(text):
        return False, text, "身份证号前 17 位必须为数字，末位为数字或 X"
    body = text[:17]
    total = 0
    for idx, char in enumerate(body):
        total += int(char) * ID_WEIGHTS[idx]
    expected = ID_CHECK_CODES[total % 11]
    if text[17] != expected:
        return False, text, "身份证号校验位不通过（应为 %s）" % expected
    birth = text[6:14]
    try:
        born = datetime.date(int(birth[0:4]), int(birth[4:6]), int(birth[6:8]))
    except ValueError:
        return False, text, "身份证号中的出生日期非法"
    today = datetime.date.today()
    if born > today:
        return False, text, "身份证号中的出生日期晚于今天"
    if born.year < 1900:
        return False, text, "身份证号中的出生年份非法"
    return True, text, None


def normalize_phone(value: Any) -> str:
    text = _clean(value).replace(" ", "").replace("-", "").replace("+86", "")
    if text.startswith("0086"):
        text = text[4:]
    return text


def check_phone(value: Any) -> Tuple[bool, Optional[str], Optional[str]]:
    text = normalize_phone(value)
    if not text:
        return False, None, "手机号为空"
    if not PHONE_RE.match(text):
        return False, text, "手机号格式不合法（应为 1 开头的 11 位数字）"
    return True, text, None


def normalize_plate(value: Any) -> str:
    text = _clean(value).replace(" ", "").replace("·", "").replace(".", "").replace("-", "")
    return text.upper()


def check_plate(value: Any) -> Tuple[bool, Optional[str], Optional[str]]:
    """车牌：普通 7 位 / 新能源 8 位。"""
    text = normalize_plate(value)
    if not text:
        return False, None, "车牌号为空"
    if PLATE_NORMAL.match(text):
        return True, text, None
    if PLATE_NEW_ENERGY.match(text):
        return True, text, None
    if len(text) not in (7, 8):
        return False, text, "车牌号应为 7 位（普通）或 8 位（新能源），当前 %d 位" % len(text)
    if text[0] not in PROVINCE_CHARS:
        return False, text, "车牌号省份简称不合法"
    return False, text, "车牌号格式不合法"


def normalize_date(value: Any) -> Tuple[bool, Optional[str], Optional[str]]:
    """日期归一化为 YYYY-MM-DD，容忍「2024年3月5日」「3/5/2024」「2024.3.5」。"""
    text = _clean(value)
    if not text:
        return False, None, "日期为空"
    text = text.replace("号", "日")
    for fmt in DATE_FORMATS:
        try:
            parsed = datetime.datetime.strptime(text, fmt)
        except ValueError:
            continue
        if parsed.year < 1900 or parsed.year > 2200:
            return False, None, "日期年份超出合理范围"
        return True, parsed.date().isoformat(), None
    return False, text, "日期格式无法识别（支持 2024-03-05 / 2024年3月5日 / 3/5/2024 等）"


def normalize_number(value: Any) -> Tuple[bool, Optional[Any], Optional[str]]:
    """数值：去掉中文单位与千分位后可解析为数字。"""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < 0:
            return False, value, "数值不能为负数"
        return True, int(value) if float(value).is_integer() else value, None
    text = _clean(value).replace(",", "").replace("，", "")
    if not text:
        return False, None, "数值为空"
    for unit in NUMBER_UNITS:
        if text.endswith(unit):
            text = text[: -len(unit)]
            break
    text = text.strip()
    try:
        number = float(text)
    except ValueError:
        return False, None, "无法解析为数字"
    if number < 0:
        return False, number, "数值不能为负数"
    return True, int(number) if number.is_integer() else number, None


def check_text(value: Any, max_len: int = 120) -> Tuple[bool, Optional[str], Optional[str]]:
    text = _clean(value)
    if not text:
        return False, None, "内容为空"
    if len(text) > max_len:
        return False, text[:max_len], "内容超过 %d 个字符" % max_len
    if any(ord(ch) < 32 for ch in text):
        return False, text, "内容包含非法控制字符"
    return True, text, None


def check_enum(value: Any, enum: List[str]) -> Tuple[bool, Optional[str], Optional[str]]:
    text = _clean(value)
    if not text:
        return False, None, "内容为空"
    if not enum:
        return True, text, None
    if text in enum:
        return True, text, None
    # 常见口语化说法归一
    alias = {
        "A1": ["A1", "大型客车", "大客"],
        "A2": ["A2", "牵引车"],
        "B2": ["B2", "大型货车", "大货"],
        "C1": ["C1", "小型汽车", "小车", "小汽车"],
        "新能源": ["新能源", "绿牌", "纯电", "电动"],
        "黄牌": ["黄牌", "大黄牌"],
        "蓝牌": ["蓝牌", "小蓝牌"],
        "挂车": ["挂车", "半挂"],
    }
    for canonical in enum:
        for word in alias.get(canonical, []):
            if word and word in text:
                return True, canonical, None
    return False, text, "取值必须为 %s 之一" % "/".join(enum)


def validate_field(field_def: Dict[str, Any], raw_value: Any) -> Tuple[bool, Optional[Any], Optional[str]]:
    """按 schema 声明的类型校验单个字段。返回 (是否通过, 归一化值, 失败原因)。"""
    field_type = (field_def.get("type") or "text").lower()
    enum = field_def.get("enum") or []

    if field_type == "idcard":
        return check_id_card(raw_value)
    if field_type == "phone":
        return check_phone(raw_value)
    if field_type == "plate":
        return check_plate(raw_value)
    if field_type == "date":
        return normalize_date(raw_value)
    if field_type == "number":
        return normalize_number(raw_value)
    if field_type == "select":
        return check_enum(raw_value, enum)
    if field_type == "textarea":
        return check_text(raw_value, max_len=int(field_def.get("maxLen") or 200))
    if field_type in ("datasource", "dict"):
        # 检索结果里的 value 是业务主键/字典值（可能是数字 id，也可能是 "0"/"LTL" 这类编码），
        # 这里只做「非空 + 长度 + 控制字符」的兜底，真正的合法性由检索结果集保证（红线 11）。
        return check_text(raw_value, max_len=int(field_def.get("maxLen") or 64))
    if field_type == "attachment":
        return check_attachment(raw_value)
    # text 及未知类型
    ok, normalized, reason = check_text(raw_value, max_len=int(field_def.get("maxLen") or 120))
    if not ok:
        return ok, normalized, reason
    pattern = field_def.get("pattern")
    if pattern:
        try:
            if not re.match(pattern, str(normalized)):
                return False, normalized, "不符合字段格式要求"
        except re.error:
            pass
    return True, normalized, None


def check_attachment(value: Any) -> Tuple[bool, Optional[str], Optional[str]]:
    """附件字段只接受上传通道产出的站内路径或 http(s) 地址。"""
    ok, text, reason = check_text(value, max_len=512)
    if not ok:
        return ok, text, reason
    lowered = text.lower()
    if not (lowered.startswith("http://") or lowered.startswith("https://") or lowered.startswith("/")):
        return False, text, "附件地址必须是上传后返回的 URL 或站内路径"
    if ".." in lowered or lowered.startswith("javascript:"):
        return False, text, "附件地址不合法"
    return True, text, None


def mask_id_card(value: Any) -> str:
    text = normalize_id_card(value)
    if len(text) < 8:
        return "***"
    return text[:4] + "*" * (len(text) - 8) + text[-4:]


def mask_phone(value: Any) -> str:
    text = normalize_phone(value)
    if len(text) < 7:
        return "***"
    return text[:3] + "****" + text[-4:]


def mask_value(prop: str, value: Any) -> str:
    """按字段名推断脱敏方式，供调试日志使用。"""
    lowered = (prop or "").lower()
    if "idcard" in lowered or "id_card" in lowered:
        return mask_id_card(value)
    if "phone" in lowered or "mobile" in lowered:
        return mask_phone(value)
    text = "" if value is None else str(value)
    if len(text) <= 2:
        return "**"
    return text[0] + "*" * (len(text) - 2) + text[-1]
