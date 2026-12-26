"""本地规则抽取引擎（离线兜底 / 无 API Key 时使用）。

定位：与 LLM 抽取**同契约**——只产出「字段候选 + 置信度」，合法性判定仍然全部交给
validators.py。它不是业务规则替代品，而是无密钥环境下的可演示引擎，也是 LLM 失败后的
第二道兜底（llm.py 内部先重试一次，再退回本引擎）。
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from ..models import RawField, RawExtraction
from .registry import Schema, SchemaField

FULLWIDTH_MAP = {ord(c): ord(h) for c, h in zip("０１２３４５６７８９（）　：，．／－", "0123456789() :,./-")}

PROVINCE_CHARS = "京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼"

NAME_LABELS = ("姓名", "名字", "司机", "驾驶员", "负责人", "联系人", "我叫", "本人")
OWNER_LABELS = ("车主", "车辆所有人", "所有权人", "所属")

# ---- 姓名抽取（D1 修复）：口语里常常不给"姓名"这个字段名 --------------------
# 显式字段名（"姓名张三"）用高置信度；称谓 + 姓名（"司机张伟"）次之；
# 句首裸姓名（"张伟，手机138…"）再次之——这条是 QA 报告 D1 的原始复现文本。
NAME_FIELD_LABELS = ("姓名", "名字", "我叫", "本人", "姓名为")
# 通用文本字段的口语别名：用户不会照着表单标签念。
# 订单页标签叫「客户名称」，但没人会说"客户名称是杭州顺达"——说"客户杭州顺达"。
# 只在这里补同义词，不放松取值正则，免得把整句话吞进来。
TEXT_FIELD_ALIASES = {
    "客户名称": ("客户名称", "客户全称", "下单客户", "收货客户", "发货客户", "客户"),
    "联系人": ("联系人", "对接人", "联络人", "收货联系人", "发货联系人"),
    "车型": ("车型", "车辆类型", "车种"),
    "车辆类型": ("车辆类型", "车型", "车种"),
    "驾驶员姓名": ("驾驶员姓名", "司机姓名", "姓名"),
    # 地址是最容易被"标签不同但意思一样"坑到的一组：表单叫发货/收货，口语说提货/卸货
    "发货地址": ("发货地址", "提货地址", "装货地址", "起运地址", "起运地", "发货地"),
    "收货地址": ("收货地址", "卸货地址", "到货地址", "送货地址", "目的地", "收货地"),
    "rawAddress": ("原始地址", "发货原始地址", "原始发货地址", "发货地址", "提货地址"),
    "shipAddress": ("装货详细地址", "发货详细地址", "装货地址", "发货地址"),
    "recvAddress": ("卸货详细地址", "收货详细地址", "收货地址", "卸货地址"),
    "customerName": ("客户名称", "结算客户名称", "客户全称", "下单客户", "客户"),
    "costDept": ("费用承担部门", "费用部门", "成本承担部门", "承担部门"),
}
DRIVER_TITLE_LABELS = ("司机", "驾驶员", "联系人", "负责人", "老板", "收货人", "机主", "师傅")
OWNER_TITLE_LABELS = (
    "所有人",
    "车主",
    "车辆所有人",
    "所有权人",
    "老板",
    "货主",
    "收货人",
    "法人",
    "联系人",
)
# 姓名后面必须紧跟分隔符，或紧跟"下一个字段的开头"，否则会吞掉后面的地名/车牌：
# "司机张伟驾驶浙B12345" 只能取到"张伟"，不能取到"张伟驾驶浙B"。
NAME_BOUNDARY = (
    r"(?=[,，。;；、:：\s]|驾驶|开车|手机|电话|身份|准驾|驾照|驾驶证|车牌|号牌|载重|车长|车型"
    r"|运输证|保险|负责|联系|送|拉|运|从|到|在|是|有|$)"
)
NAME_TOKEN = r"[\u4e00-\u9fa5]{2,4}?"
# 这些片段不可能是姓名：避免"司机电话139…"被抽成姓名"电话"、"新增车辆"被抽成姓名
NAME_STOP_WORDS = (
    "司机",
    "驾驶",
    "车主",
    "姓名",
    "名字",
    "手机",
    "电话",
    "身份",
    "准驾",
    "驾照",
    "车牌",
    "号牌",
    "号码",
    "新增",
    "添加",
    "录入",
    "修改",
    "登记",
    "公司",
    "单位",
    "货车",
    "车辆",
    "老板",
    "师傅",
    "先生",
    "女士",
)
# 句首裸姓名要成立，后文必须还有别的字段线索，否则"老王说他今天不在"这种句子也会被当成姓名
NAME_CONTEXT_WORDS = (
    "手机",
    "电话",
    "身份",
    "准驾",
    "驾照",
    "驾驶证",
    "车牌",
    "号牌",
    "载重",
    "车长",
    "车型",
    "运输证",
    "保险",
    "吨",
    "米",
)

PLATE_NE_RE = re.compile(
    r"[%s][A-Za-z](?:[A-Za-z0-9]{5}[DFdf]|[DFdf][A-Za-z0-9]{5})" % PROVINCE_CHARS
)
PLATE_RE = re.compile(r"[%s][A-Za-z][A-Za-z0-9]{4,6}[挂学警港澳]?" % PROVINCE_CHARS)
# 身份证/手机号必须独立成词：否则「3302031990030712321234」会被悄悄截成 18 位、
# 「139000044444」会被截成 11 位手机号，从而绕过 validators 的长度校验。
IDCARD_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
DATE_RES = (
    re.compile(r"\d{4}\s*[-/.年]\s*\d{1,2}\s*[-/.月]\s*\d{1,2}\s*[日号]?"),
    re.compile(r"\d{1,2}\s*/\s*\d{1,2}\s*/\s*\d{4}"),
)
# 8 位紧凑日期（20290831）单独处理：必须有日期语境才认。
# 教训：早期把它混进 DATE_RES，结果「身份证 110105 19491231 002X」里的 19491231
# 被当成驾驶证有效期填了进去——用户没写的值比没填更危险。
COMPACT_DATE_RE = re.compile(r"(?<!\d)\d{8}(?!\d)")
DATE_CONTEXT_WORDS = ("有效期", "到期", "至", "年", "月", "日", "保险", "交强险", "驾照", "驾驶证")
# 带标签但格式明显不对的值：必须被"看见"才能被拒绝。
# 如果在抽取阶段直接无视（早期就是这样），前端只会看到"什么都没填"，
# 用户永远不会知道那句手机号已经被系统判死了。这里宽松捕获，交给 validators 判死并给原因。
LOOSE_ID_RE = re.compile(r"(?:身份证号码|身份证号|身份证|证件号码|证件号)[：:是为\s]{0,3}([0-9A-Za-z][0-9A-Za-z\s]{8,26})")
LOOSE_PHONE_RE = re.compile(
    r"(?:手机号码|手机号|手机|联系电话|联系方式|电话)[：:是为\s]{0,3}([0-9A-Za-z\-+()（）\s]{5,20})"
)
NUMBER_UNIT_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*(吨位|吨|公斤|千克|kg|KG|米|m|M|t|T)")
# 明细行（FR15）：只处理「货品 + 数量 + 单位」这种最常见口语，复杂排版交给 LLM 通道
ITEM_MARKER_RE = re.compile(r"^(?:货品|货物|品名|商品|明细|产品)[:：\s]*")
ROW_SPLIT_RE = re.compile(r"[，,；;、\n]|以及|还有|和")
ROW_RE = re.compile(
    r"(?P<name>[\u4e00-\u9fa5A-Za-z0-9（）()\-%.．]{2,20}?)\s*(?:各|共)?\s*"
    r"(?P<qty>\d+(?:\.\d+)?)\s*(?P<unit>箱|件|袋|桶|托盘|台|个|包|卷|吨|千克|公斤|kg|KG)?"
)
TRANSPORT_NO_RE = re.compile(
    r"((?:[%s])?交运管[\u4e00-\u9fa5]{0,3}字?\s*[A-Za-z0-9\-]{6,32})" % PROVINCE_CHARS
)
VEHICLE_TYPES = (
    "重型半挂牵引车",
    "重型厢式货车",
    "重型普通货车",
    "重型自卸货车",
    "中型厢式货车",
    "中型普通货车",
    "轻型厢式货车",
    "轻型普通货车",
    "冷藏车",
    "罐式车",
    "平板车",
    "栏板车",
    "牵引车",
    "货车",
)
LICENSE_TYPE_ALIASES = {
    "A1": ("A1", "大型客车", "大客"),
    "A2": ("A2", "牵引车"),
    "B2": ("B2", "大型货车", "大货"),
    "C1": ("C1", "小型汽车", "小车", "小汽车"),
}
PLATE_TYPE_ALIASES = {
    "蓝牌": ("蓝牌", "小蓝牌"),
    "黄牌": ("黄牌", "大黄牌"),
    "新能源": ("新能源", "绿牌", "纯电", "电动"),
    "挂车": ("挂车",),
}


def _mask_all(text: str, regex) -> Tuple[List[str], str]:
    """把所有命中项挖空（保留长度），避免身份证/手机号互相串号，同时保留多候选。"""
    found: List[str] = []
    for match in list(regex.finditer(text)):
        value = match.group(0)
        if value not in found:
            found.append(value)
        text = _blank(text, match.start(), match.end())
    return found, text


def _normalize_text(text: str) -> str:
    return (text or "").translate(FULLWIDTH_MAP)


def _blank(text: str, start: int, end: int) -> str:
    return text[:start] + " " * (end - start) + text[end:]


def _find_labeled(text: str, labels: Tuple[str, ...], pattern: str) -> Optional[str]:
    """在「标签 + 可选分隔符 + 目标」结构里取值。"""
    for label in labels:
        regex = re.compile(re.escape(label) + r"[:：是为叫做\s]{0,3}(" + pattern + r")")
        found = regex.search(text)
        if found:
            return found.group(1).strip()
    return None


def _looks_like_name(token: str) -> bool:
    """粗筛：2~4 个中文字，且不包含任何"字段词/动词/公司词"。"""
    if not (2 <= len(token) <= 4):
        return False
    return not any(word in token for word in NAME_STOP_WORDS)


def _find_title_names(text: str, labels: Tuple[str, ...]) -> List[str]:
    """「称谓 + 2~4 字中文姓名」：司机张伟 / 司机 张伟 / 车主是李强。"""
    names: List[str] = []
    for label in labels:
        regex = re.compile(re.escape(label) + r"[:：是为叫做\s]{0,3}(" + NAME_TOKEN + r")" + NAME_BOUNDARY)
        for match in regex.finditer(text):
            name = match.group(1).strip()
            if _looks_like_name(name) and name not in names:
                names.append(name)
    return names


def _find_leading_name(text: str) -> List[str]:
    """句首裸姓名（QA D1 复现文本）：'张伟,手机138…' / '张伟是司机,手机138…'。

    只在后文还有其它字段线索时才认，避免把"老王说今天不跑车"这种句子当姓名。
    """
    patterns = (
        r"^\s*([\u4e00-\u9fa5]{2,3})(?:是|担任|作为)(?:司机|驾驶员|车主|负责人|联系人)",
        r"^\s*([\u4e00-\u9fa5]{2,3})(?=[,，。;；、:：\s]|$)",
    )
    for pattern in patterns:
        match = re.match(pattern, text)
        if not match:
            continue
        name = match.group(1).strip()
        if not _looks_like_name(name):
            continue
        rest = text[match.end() :]
        if any(word in rest for word in NAME_CONTEXT_WORDS):
            return [name]
    return []


def _plate_window(text: str, radius: int = 24) -> str:
    """取「车牌/号牌」附近的片段，用于判断号牌颜色，避免被车型词干扰。"""
    windows: List[str] = []
    for keyword in ("车牌", "号牌", "牌照"):
        start = 0
        while True:
            index = text.find(keyword, start)
            if index < 0:
                break
            windows.append(text[max(0, index - radius) : index + radius])
            start = index + len(keyword)
    return " ".join(windows)


def _item_props(field_def: SchemaField) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """在明细子字段里找「名称 / 数量 / 单位」槽位（支持 materialName 等别名）。"""
    name_prop = qty_prop = unit_prop = None
    for sub in field_def.items:
        key = sub.prop.lower()
        keys = {key} | {a.lower() for a in (sub.aliases or [])}
        if name_prop is None and (
            keys & {"goodsname", "materialname", "name", "itemname", "productname"} or "名称" in sub.label or "货品" in sub.label
        ):
            name_prop = sub.prop
        elif qty_prop is None and (
            keys & {"planqty", "qty", "quantity", "num", "count"} or "数量" in sub.label
        ):
            qty_prop = sub.prop
        elif unit_prop is None and (keys & {"unit", "unitname"} or "单位" in sub.label):
            unit_prop = sub.prop
    return name_prop, qty_prop, unit_prop


PACK_WORD_MAP = (
    ("吨桶", ("吨桶",)),
    ("打托", ("打包架", "打托", "托盘", "打包", "卡板")),
    ("木箱", ("木箱",)),
    ("纸箱", ("纸箱",)),
    ("袋装", ("袋装", "编织袋", "蛇皮袋", "袋")),
    ("散装", ("散装",)),
)
PACK_TAIL_RE = re.compile(r"(打包架|打托|托盘|打包|木箱|纸箱|吨桶|袋装|编织袋|散装)+$")
UNIT_NORM_MAP = {
    "公斤": "千克", "kg": "千克", "KG": "千克", "Kg": "千克",
    "t": "吨", "T": "吨", "吨位": "吨",
}


def _norm_unit(unit: Optional[str]) -> str:
    text = str(unit or "").strip()
    return UNIT_NORM_MAP.get(text, text)


def _detect_package(segment: str, allowed_enum: List[str]) -> Optional[str]:
    for canonical, words in PACK_WORD_MAP:
        if allowed_enum and canonical not in allowed_enum:
            continue
        if any(w in segment for w in words):
            return canonical
    for word in allowed_enum or []:
        if word and word in segment:
            return word
    return None


def _clean_item_name(raw: str) -> str:
    """去掉「货品/货物」引导词与包装尾词，留下干净品名。"""
    name = (raw or "").strip(" 的给为是、:：")
    for prefix in ("货品", "货物", "品名", "商品", "明细", "产品"):
        if name.startswith(prefix) and len(name) > len(prefix):
            name = name[len(prefix):].strip(" 的给为是、:：")
            break
    name = PACK_TAIL_RE.sub("", name).strip(" 的给为是、:：")
    return name


def _extract_rows(field_def: SchemaField, text: str) -> Optional[RawField]:
    """把「钢管10吨打包架、钢板5吨木箱、五金件200公斤纸箱」拆成多行明细。

    - 包装词从品名与数量尾词里识别，映射到 schema 声明的字典候选标签；
    - 单位口语归一（公斤→千克），字典值仍由 judge_fields 去 sys_dict_data 检索确定；
    - 订单号/手机号/门牌号无数量单位组合时不会被误当明细。
    """
    name_prop, qty_prop, unit_prop = _item_props(field_def)
    if not name_prop or not qty_prop or not unit_prop:
        return None
    blocked = ("订单", "电话", "手机", "联系", "地址", "客户", "重量", "金额", "运费", "总价", "单号", "费用")
    pack_prop = None
    for sub in field_def.items:
        keys = {sub.prop.lower()} | {a.lower() for a in (sub.aliases or [])}
        if sub.type == "dict" and (keys & {"packagetype", "packmethod"} or "包装" in sub.label):
            pack_prop = sub.prop
            break

    # 在识别前先标记手机号/订单号/日期，避免长数字串干扰（订单号 CF2026... 后跟"10吨"只取"吨"附近品名）
    rows: List[Dict[str, Any]] = []
    seen = set()
    for segment in ROW_SPLIT_RE.split(text):
        segment = segment.strip()
        if not segment or not any(ch.isdigit() for ch in segment):
            continue
        segment = ITEM_MARKER_RE.sub("", segment, count=1).strip()
        # 去掉「从某地发货/客户XX」等非货品前缀：只保留最后一个引导动词后的片段
        for lead in ("明细有", "明细如下", "货物有", "货品有", "发", "拉", "运"):
            pass
        pos = 0
        while True:
            match = ROW_RE.search(segment, pos)
            if not match:
                break
            unit = match.group("unit")
            if not unit:
                pos = match.start() + 1
                continue
            pos = match.end()
            raw_name = match.group("name")
            # 若品名前粘了"从/发往/的/拉/运/发"等动作字，剥掉最后一段引导词
            raw_name = re.sub(r"^.*(?:从|发往|发到|运往|承运|运输|货物|货品)", "", raw_name) or raw_name
            name = _clean_item_name(raw_name)
            if not name or name.isdigit() or len(name) < 2:
                continue
            if any(word in name for word in blocked):
                continue
            qty_text = match.group("qty")
            try:
                qty: Any = float(qty_text) if "." in qty_text else int(qty_text)
            except ValueError:
                continue
            if not qty or qty <= 0 or qty > 1000000:
                continue
            norm_unit = _norm_unit(unit)
            key = (name, qty, norm_unit)
            if key in seen:
                continue
            seen.add(key)
            row: Dict[str, Any] = {name_prop: name, qty_prop: qty, unit_prop: norm_unit}
            # 包装方式：先看单位后面的紧邻尾词（如「10吨木箱」），再看整段，避免邻行包装串过来
            tail_window = segment[match.end(): match.end() + 6]
            pack_sub = next((s for s in field_def.items if s.prop == pack_prop), None)
            allowed = list(pack_sub.enum or []) if pack_sub else []
            pack_val = _detect_package(tail_window, allowed) or _detect_package(segment, allowed)
            if pack_prop and pack_val:
                row[pack_prop] = pack_val
            # 其它 dict/datasource 子字段：字面/枚举命中（不强制，交给 judge_fields 检索）
            for sub in field_def.items:
                if sub.prop in row or sub.type not in ("dict", "datasource") or sub.prop == pack_prop:
                    continue
                for option in sub.enum or []:
                    if option and str(option) in segment:
                        row[sub.prop] = str(option)
                        break
            rows.append(row)
    if not rows:
        return None
    return RawField(value=rows[:20], confidence=0.9)


def extract(text: str, schema: Schema) -> RawExtraction:
    """从自然语言里抽取该 schema 的字段候选。"""
    working = _normalize_text(text)
    result: RawExtraction = {}
    fields = schema.field_map()

    # ---------- 1) 强标识类：身份证 / 手机号 / 车牌（全量挖空 + 保留多候选）----------
    id_cards, working = _mask_all(working, IDCARD_RE)
    phones, working = _mask_all(working, PHONE_RE)
    # 合规则的值已在上一步挖空；剩下还能被标签抓到、但不是合法格式的，
    # 说明用户确实写了这个字段且写错了 —— 收进来让 validators 驳回并说明原因。
    if not id_cards:
        loose = LOOSE_ID_RE.search(working)
        if loose:
            candidate = re.sub(r"\s+", "", loose.group(1)).strip()
            if candidate:
                id_cards.append(candidate)
    if not phones:
        loose = LOOSE_PHONE_RE.search(working)
        if loose:
            candidate = re.sub(r"[\s　]+", "", loose.group(1)).strip()
            if candidate:
                phones.append(candidate)
    # 新能源车牌（8 位）优先匹配，避免被普通车牌规则截成 7 位
    plates_ne, working = _mask_all(working, PLATE_NE_RE)
    plates_normal, working = _mask_all(working, PLATE_RE)
    plates = plates_ne + plates_normal
    id_card_value = id_cards[0] if id_cards else None
    phone_value = phones[0] if phones else None
    plate_value = plates[0] if plates else None
    extra_candidates = {
        "idcard": id_cards,
        "phone": phones,
        "plate": plates,
    }
    # 号牌类型只在「车牌/号牌」附近判断，避免把「重型半挂牵引车」误判成挂车
    window = _plate_window(_normalize_text(text))

    # ---------- 2) 日期：按上下文关键词归属到不同字段 ----------
    dates: List[Tuple[str, str]] = []
    for regex in DATE_RES:
        for match in list(regex.finditer(working)):
            dates.append((match.group(0), working[max(0, match.start() - 12) : match.start()]))
            working = _blank(working, match.start(), match.end())
    # 紧凑 8 位日期只在有日期语境时认（"有效期20290831"认，"身份证…19491231…"不认）
    for match in list(COMPACT_DATE_RE.finditer(working)):
        context = working[max(0, match.start() - 12) : match.start()]
        if any(word in context for word in DATE_CONTEXT_WORDS):
            dates.append((match.group(0), context))
            working = _blank(working, match.start(), match.end())

    # ---------- 3) 数值（带单位）----------
    numbers: List[Tuple[float, str, str]] = []
    for match in list(NUMBER_UNIT_RE.finditer(working)):
        try:
            numbers.append((float(match.group(1)), match.group(2), working[max(0, match.start() - 8) : match.start()]))
        except ValueError:
            continue
        working = _blank(working, match.start(), match.end())

    # ---------- 3.5) 明细行（FR15）：先于逐字段赋值，避免被通用文本规则吞掉 ----------
    for prop, field_def in fields.items():
        if field_def.type != "array" or not field_def.fillable:
            continue
        rows = _extract_rows(field_def, _normalize_text(text))
        if rows is not None:
            result[prop] = rows

    # ---------- 3.6) 省市区级联（FR13）：方向性识别 + 层级配对 + 歧义不猜 ----------
    region_fields = [
        (prop, field_def)
        for prop, field_def in fields.items()
        if (field_def.provider or "").startswith("region:") and field_def.fillable
    ]
    region_vals, spans = _extract_regions(_normalize_text(text), region_fields)
    result.update(region_vals)

    # ---------- 4) 逐字段赋值 ----------
    for prop, field_def in fields.items():
        if not field_def.fillable or field_def.type in ("array", "attachment"):
            continue
        raw_field = _extract_one(
            prop=prop,
            field_def=field_def,
            text=_normalize_text(text),
            plate_window=window,
            extra_candidates=extra_candidates,
            id_card_value=id_card_value,
            phone_value=phone_value,
            plate_value=plate_value,
            dates=dates,
            numbers=numbers,
        )
        if prop in ("rawAddress", "shipAddress", "recvAddress"):
            continue
        if raw_field is not None:
            result[prop] = raw_field

    _fill_address_fields(_normalize_text(text), fields, spans, result)
    return result


def _extract_one(  # noqa: C901 - 规则表，扁平写更可读
    *,
    prop: str,
    field_def: SchemaField,
    text: str,
    plate_window: str,
    extra_candidates: Dict[str, List[str]],
    id_card_value: Optional[str],
    phone_value: Optional[str],
    plate_value: Optional[str],
    dates: List[Tuple[str, str]],
    numbers: List[Tuple[float, str, str]],
) -> Optional[RawField]:
    key = prop.lower()
    field_type = field_def.type

    if field_type == "idcard" or "idcard" in key:
        if id_card_value:
            return RawField(
                value=id_card_value,
                confidence=0.98,
                candidates=extra_candidates.get("idcard", [])[:3],
            )
        return None

    if field_type == "phone" or "phone" in key or "mobile" in key:
        if phone_value:
            return RawField(
                value=phone_value,
                confidence=0.98,
                candidates=extra_candidates.get("phone", [])[:3],
            )
        return None

    if field_type == "plate" or key in ("plateno", "plate_no"):
        if plate_value:
            return RawField(
                value=plate_value,
                confidence=0.98,
                candidates=extra_candidates.get("plate", [])[:3],
            )
        return None

    if key == "platetype":
        for canonical, alias in PLATE_TYPE_ALIASES.items():
            if field_def.enum and canonical not in field_def.enum:
                continue
            for word in alias:
                if word in plate_window:
                    return RawField(value=canonical, confidence=0.92)
        if plate_value and PLATE_NE_RE.fullmatch(plate_value):
            # 新能源号牌固定 8 位；必须整串匹配新能源号牌规则，
            # 否则 9 位等非法号牌也会被误判成「新能源」（车牌本体已被校验驳回，这里不该再补一个字段）
            return RawField(value="新能源", confidence=0.9)
        # 口语里常常只写"蓝牌/黄牌/绿牌"而不带字段名，兜底整段扫描；只在唯一命中时给出可用置信度
        loose = [
            canonical
            for canonical, alias in PLATE_TYPE_ALIASES.items()
            if (not field_def.enum or canonical in field_def.enum) and any(word in text for word in alias)
        ]
        if len(loose) == 1:
            return RawField(value=loose[0], confidence=0.86)
        if len(loose) > 1:
            return RawField(value=loose[0], confidence=0.5, candidates=loose)
        return None

    if key == "licensetype":
        matched = [canonical for canonical, alias in LICENSE_TYPE_ALIASES.items() if any(w in text for w in alias)]
        matched = [item for item in matched if not field_def.enum or item in field_def.enum]
        if len(matched) == 1:
            return RawField(value=matched[0], confidence=0.95)
        if len(matched) > 1:
            return RawField(value=matched[0], confidence=0.55, candidates=matched)
        return None

    if key in ("drivername", "driver_name", "operatorname"):
        # ① 显式字段名："姓名张三"
        found = _find_labeled(text, NAME_FIELD_LABELS, r"[\u4e00-\u9fa5]{2,4}?" + NAME_BOUNDARY)
        if found:
            return RawField(value=found, confidence=0.94)
        # ② 称谓 + 姓名："司机张伟"（D1：原来只认"姓名"前缀，这里补齐口语说法）
        names = _find_title_names(text, DRIVER_TITLE_LABELS)
        if not names:
            # ③ 句首裸姓名："张伟,手机138…"
            names = _find_leading_name(text)
        if len(names) == 1:
            return RawField(value=names[0], confidence=0.87)
        if len(names) > 1:
            # 一句话里出现两个不同的人（"司机张伟，副司机李强"）：给候选、降置信，交给用户确认
            return RawField(value=names[0], confidence=0.6, candidates=names)
        return None

    if key in ("ownername", "owner_name"):
        # 先按"称谓 + 人名"取，避免旧的公司名规则把"车主李强驾驶浙B12345"整段吞掉
        names = _find_title_names(text, OWNER_TITLE_LABELS)
        if len(names) == 1:
            return RawField(value=names[0], confidence=0.9)
        if len(names) > 1:
            return RawField(value=names[0], confidence=0.6, candidates=names)
        found = _find_labeled(text, OWNER_LABELS, "[\u4e00-\u9fa5A-Za-z0-9（）()]{2,30}")
        if found:
            return RawField(value=found, confidence=0.93)
        return None

    if key in ("licenseno", "license_no", "driverlicenseno"):
        found = _find_labeled(
            text,
            ("驾驶证号", "驾驶证档案编号", "档案编号", "驾照号", "驾照", "驾驶证编号"),
            "[A-Za-z0-9]{6,32}",
        )
        if found:
            return RawField(value=found, confidence=0.95)
        if id_card_value and ("驾驶证" in text and "号" not in text.split("驾驶证", 1)[1][:2]):
            # 「驾驶证与身份证同号」的口语表达，只给低置信候选，交由前端人工确认
            return RawField(value=id_card_value, confidence=0.62)
        return None

    if key in ("roadtransportno", "road_transport_no"):
        found = _find_labeled(text, ("道路运输证号", "运输证号"), r"[^\s，,。；;]{6,32}")
        if not found:
            match = TRANSPORT_NO_RE.search(text)
            found = match.group(1).replace(" ", "") if match else None
        if not found:
            # 允许「交运管」后直接跟编号的简写
            found = _find_labeled(text, ("交运管",), r"[^\s，,。；;]{6,32}")
        if found:
            return RawField(value=found, confidence=0.9)
        return None

    if key in ("vehicletype", "vehicle_type"):
        for candidate in VEHICLE_TYPES:
            if candidate in text:
                return RawField(value=candidate, confidence=0.92)
        if "牵引" in text:
            return RawField(value="重型半挂牵引车", confidence=0.7)
        return None

    if field_type == "number" or key in ("loadton", "lengthm"):
        want_ton = "ton" in key or "weight" in key or "载重" in key or "重量" in key or "load" in key
        want_meter = "length" in key or "米" in key or "长" in key
        for value, unit, context in numbers:
            is_ton = unit in ("吨", "吨位", "吨位", "t", "T", "公斤", "千克", "kg", "KG")
            is_meter = unit in ("米", "m", "M")
            if want_ton and is_ton:
                amount = value / 1000 if unit in ("公斤", "千克", "kg", "KG") else value
                return RawField(value=amount, confidence=0.93)
            if want_meter and is_meter:
                return RawField(value=value, confidence=0.93)
            if "载重" in context and want_ton:
                return RawField(value=value, confidence=0.8)
            if ("长" in context or "车厢" in context) and want_meter:
                return RawField(value=value, confidence=0.8)
        # 「计划总重量 12.5 吨」这类没写"载重"的纯数字字段：整句只有一个带单位的数字时就是它。
        # 单位必须和字段对得上（重量字段只认吨/公斤，长度字段只认米），否则"载重 8 吨"会被长度字段顺手拿走。
        if len(numbers) == 1:
            value, unit, _context = numbers[0]
            is_ton = unit in ("吨", "吨位", "吨位", "t", "T", "公斤", "千克", "kg", "KG")
            is_meter = unit in ("米", "m", "M")
            if want_ton and not want_meter and is_ton:
                amount = value / 1000 if unit in ("公斤", "千克", "kg", "KG") else value
                return RawField(value=amount, confidence=0.78)
            if want_meter and not want_ton and is_meter:
                return RawField(value=value, confidence=0.78)
            if not want_ton and not want_meter:
                amount = value / 1000 if unit in ("公斤", "千克", "kg", "KG") else value
                return RawField(value=amount, confidence=0.72)
        return None

    if field_type == "date" or key.endswith("expire"):
        hint_words = ("保险", "交强险", "商业险") if "insurance" in key else ("驾驶证", "驾照", "有效期", "到期")
        for raw_date, context in dates:
            if any(word in context for word in hint_words):
                return RawField(value=raw_date, confidence=0.9)
        if len(dates) == 1:
            return RawField(value=dates[0][0], confidence=0.72)
        return None

    if field_type in ("select", "dict") and field_def.enum:
        # 字典字段在 YAML 里带了候选值就直接认词（"整车运输"里含"整车"），
        # 具体落库的字典值仍由 lookup 按 dict_type 去 sys_dict_data 取，避免张冠李戴
        for option in field_def.enum:
            if option and option in text:
                return RawField(value=option, confidence=0.9)
        return None

    if field_type == "textarea" or key == "remark":
        # 先按字段自身标签 + 口语别名取值（订单的「提货地址：浙江省…」= 表单里的「发货地址」）：
        # 地址含省/市/区/号/街道与数字，不能用 text 分支那套窄字符集，改用“到下一个标点为止”
        address_labels = TEXT_FIELD_ALIASES.get(field_def.label or "", ()) + TEXT_FIELD_ALIASES.get(prop, ())
        for label in ((field_def.label,) if field_def.label else ()) + address_labels:
            if label in text:
                found = _find_labeled(text, (label,), r"[^，,；;。\n]{4,120}")
                if found:
                    return RawField(value=found.strip(), confidence=0.85)
        return None

    if field_type in ("datasource", "dict"):
        # 检索类字段：只摘「用户说的名字」，主键由 lookup 去库里查（FR13）。
        # 不按枚举校验，也不编 id；查不到时判定阶段会给 notfound → 追问。
        provider = field_def.provider or field_def.dict_type or ""
        if provider == "driver":
            names = _find_title_names(text, DRIVER_TITLE_LABELS)
            if len(names) == 1:
                return RawField(value=names[0], confidence=0.86)
            if len(names) > 1:
                return RawField(value=names[0], confidence=0.6, candidates=names)
        if provider == "vehicle" and plate_value:
            return RawField(value=plate_value, confidence=0.9)
        labels = (field_def.label,) if field_def.label else ()
        labels = labels + TEXT_FIELD_ALIASES.get(field_def.label or "", ()) + tuple(field_def.aliases or ()) + TEXT_FIELD_ALIASES.get(prop, ())
        for label in labels:
            found = _find_labeled(text, (label,), r"[^\s，,。；;、]{2,64}")
            if found:
                return RawField(value=found, confidence=0.85)
        return None

    if field_type == "text":
        # 通用兜底：用字段中文标签 + 口语别名取值，例如「车型：重型厢式货车」「客户杭州顺达物流」
        labels = (field_def.label,) if field_def.label else ()
        labels = labels + TEXT_FIELD_ALIASES.get(field_def.label or "", ()) + tuple(field_def.aliases or ()) + TEXT_FIELD_ALIASES.get(prop, ())
        if labels:
            found = _find_labeled(text, labels, r"[\u4e00-\u9fa5A-Za-z0-9（）()\-]{2,40}")
            if found:
                return RawField(value=found, confidence=0.85)

    return None


def detect_form(text: str, schemas: List[Schema]) -> List[Dict[str, Any]]:
    """未指定表单时的候选打分（供 registry.score_text 之外的本地兜底使用）。"""
    lowered = _normalize_text(text).lower()
    scored: List[Dict[str, Any]] = []
    for schema in schemas:
        hits = [kw for kw in schema.keywords if kw and kw.lower() in lowered]
        if not hits:
            continue
        scored.append(
            {
                "formKey": schema.form_key,
                "formTitle": schema.title,
                "routePath": schema.route_path,
                "score": round(min(0.95, 0.45 + 0.2 * len(hits)), 2),
                "reason": "命中关键词：" + "、".join(hits[:4]),
            }
        )
    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored


# --------------------------------------------------------------------------- #
# FR13 省市区级联：从自由文本里识别地名（规则引擎兜底，LLM 通道由 schema hint 引导）
# --------------------------------------------------------------------------- #
_REGION_SUFFIXES = (
    "特别行政区",
    "自治区",
    "自治州",
    "街道",
    "地区",
    "省",
    "市",
    "区",
    "县",
    "旗",
    "镇",
    "乡",
)


def _region_short(name: str) -> str:
    for suffix in _REGION_SUFFIXES:
        if name.endswith(suffix) and len(name) > len(suffix) + 1:
            return name[: -len(suffix)]
    return name


def _region_name_hits(text: str) -> Dict[str, List[Dict[str, Any]]]:
    """在文本里找省/市/区县名（全称或简称都认），按出现位置排序。"""
    from .lookup import _region_tree

    levels: Dict[str, List[Dict[str, Any]]] = {"province": [], "city": [], "district": []}

    def hit(name: str) -> int:
        for candidate in (name, _region_short(name)):
            if candidate and len(candidate) >= 2 and candidate in text:
                return text.find(candidate)
        return -1

    for prov in _region_tree() or []:
        pname = prov.get("name", "")
        pos = hit(pname)
        if pos >= 0:
            levels["province"].append({"pos": pos, "name": pname, "province": pname})
        for city in prov.get("children") or []:
            cname = city.get("name", "")
            cpos = hit(cname)
            if cpos >= 0:
                levels["city"].append({"pos": cpos, "name": cname, "province": pname})
            for district in city.get("children") or []:
                dname = district.get("name", "")
                dpos = hit(dname)
                if dpos >= 0:
                    levels["district"].append(
                        {"pos": dpos, "name": dname, "province": pname, "city": cname}
                    )
    for key in levels:
        seen = set()
        unique = []
        for item in sorted(levels[key], key=lambda x: (x["pos"], x["name"])):
            marker = (item["name"], item.get("province"), item.get("city"))
            if marker in seen:
                continue
            seen.add(marker)
            unique.append(item)
        levels[key] = unique
    return levels


_ORIGIN_MARKER_RE = re.compile(r"(?:发货原始地址|原始地址|发货地址|提货地址|装货地址|起运地址|发货地|起运地|提货地|装货地|从|自)\s*[:：为是]?\s*")
_DEST_MARKER_RE = re.compile(r"(?:收货地址|卸货地址|送货地址|目的地址|目的地|收货地|卸货地|发往|发到|发至|运到|送至|送到|到|至)\s*[:：为是]?\s*")
_SPAN_END_RE = re.compile(r"[，,。；;\n]|发往|发到|运到|送至|送到|收货|目的地")
_STREET_DETAIL_RE = re.compile(r"(路|街|道|巷|号|栋|楼|室|村|镇|乡|大道|园区|工业区|高速|桥)")


def _common_kw(names: List[str]) -> str:
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    prefix = names[0]
    for other in names[1:]:
        i = 0
        while i < min(len(prefix), len(other)) and prefix[i] == other[i]:
            i += 1
        prefix = prefix[:i]
    return prefix if len(prefix) >= 2 else ""


def _all_region_spans(text: str, marker_re, is_origin: bool) -> List[Tuple[int, int]]:
    spans: List[Tuple[int, int]] = []
    for m in marker_re.finditer(text):
        s = m.end()
        rest = text[s:]
        stops: List[int] = []
        em = _SPAN_END_RE.search(rest)
        if em:
            stops.append(s + em.start())
        if is_origin:
            for dm in _DEST_MARKER_RE.finditer(text, s):
                stops.append(dm.start())
                break
        e = min(stops) if stops else len(text)
        chunk = text[s:e]
        chunk = re.sub(r"(发货|起运|提货|装货|卸货|收货)$", "", chunk)
        e = s + len(chunk)
        if chunk.strip(" 的：:"):
            spans.append((s, e))
    return spans


def _pick_region_values(text: str, provs: List[Dict[str, Any]], cities: List[Dict[str, Any]], dists: List[Dict[str, Any]]):
    prov_names = {p["name"] for p in provs}
    city_names = {c["name"] for c in cities}
    filtered_cities = cities
    if provs and cities:
        by_prov = [c for c in cities if c["province"] in prov_names]
        if by_prov:
            filtered_cities = by_prov
    filtered_dists = dists
    if provs:
        by_p = [d for d in dists if d["province"] in prov_names]
        if by_p:
            filtered_dists = by_p
    if city_names:
        by_c = [d for d in filtered_dists if d["city"] in city_names]
        if by_c:
            filtered_dists = by_c

    unique_d, seen_d = [], set()
    for d in filtered_dists:
        k = (d["name"], d["city"], d["province"])
        if k not in seen_d:
            seen_d.add(k)
            unique_d.append(d)
    unique_c, seen_c = [], set()
    for c in filtered_cities:
        k = (c["name"], c["province"])
        if k not in seen_c:
            seen_c.add(k)
            unique_c.append(c)

    if len(unique_d) == 1:
        d = unique_d[0]
        return "district", {"province": d["province"], "city": d["city"], "district": d["name"]}, []
    if len(unique_d) > 1:
        return "district_ambiguous", _common_kw([d["name"] for d in unique_d]), unique_d
    if len(unique_c) == 1:
        c = unique_c[0]
        return "city", {"province": c["province"], "city": c["name"]}, []
    if len(unique_c) > 1:
        return "city_ambiguous", _common_kw([c["name"] for c in unique_c]), unique_c
    uniq_p, seen_p = [], set()
    for pr in provs:
        if pr["name"] not in seen_p:
            seen_p.add(pr["name"])
            uniq_p.append(pr)
    if len(uniq_p) == 1:
        return "province", {"province": uniq_p[0]["name"]}, []
    return None, None, []


def _extract_regions(text: str, region_fields):
    from .lookup import _region_tree

    fields_by = {}
    for prop, fd in region_fields:
        side = "recv" if "recv" in prop.lower() else "ship"
        level = (fd.provider or "").split(":")[-1]
        fields_by[(side, level)] = prop

    tree = _region_tree() or []
    provs_all, cities_all, dists_all = [], [], []
    for prov in tree:
        pname = prov.get("name", "")
        pshort = _region_short(pname)
        for token in sorted({pname, pshort}, key=len, reverse=True):
            if len(token) >= 2 and token in text:
                provs_all.append({"name": pname, "short": token, "pos": text.find(token)})
                break
        for city in prov.get("children") or []:
            cname = city.get("name", "")
            cshort = _region_short(cname)
            cpos, ctoken = -1, ""
            for token in sorted({cname, cshort}, key=len, reverse=True):
                if len(token) >= 2 and token in text:
                    cpos, ctoken = text.find(token), token
                    break
            for dist in city.get("children") or []:
                dname = dist.get("name", "")
                dshort = _region_short(dname)
                dpos, dtoken = -1, ""
                for token in sorted({dname, dshort}, key=len, reverse=True):
                    if len(token) >= 2 and token in text:
                        dpos, dtoken = text.find(token), token
                        break
                if dpos >= 0:
                    dists_all.append({"name": dname, "short": dtoken, "pos": dpos, "province": pname, "city": cname})
            if cpos >= 0:
                cities_all.append({"name": cname, "short": ctoken, "pos": cpos, "province": pname})

    origin_spans = _all_region_spans(text, _ORIGIN_MARKER_RE, True)
    dest_spans = _all_region_spans(text, _DEST_MARKER_RE, False)
    out: Dict[str, RawField] = {}
    meta = {"origin_text": "", "dest_text": ""}

    def _in_span(items, span):
        s, e = span
        return [it for it in items if s <= it["pos"] < max(s + 1, e)]

    def _apply(side: str, span) -> None:
        kind, val, _cands = _pick_region_values(text, _in_span(provs_all, span), _in_span(cities_all, span), _in_span(dists_all, span))
        if not kind:
            return
        if kind == "district":
            for lv in ("province", "city", "district"):
                p = fields_by.get((side, lv))
                if p and val.get(lv):
                    out[p] = RawField(value=val[lv], confidence=0.95)
        elif kind == "city":
            for lv in ("province", "city"):
                p = fields_by.get((side, lv))
                if p and val.get(lv):
                    out[p] = RawField(value=val[lv], confidence=0.92)
        elif kind == "province":
            p = fields_by.get((side, "province"))
            if p:
                out[p] = RawField(value=val["province"], confidence=0.9)
        elif kind in ("district_ambiguous", "city_ambiguous"):
            lv = "district" if kind.startswith("district") else "city"
            p = fields_by.get((side, lv))
            if p and val:
                out[p] = RawField(value=val, confidence=0.8)

    if origin_spans:
        meta["origin_text"] = text[origin_spans[0][0]:origin_spans[0][1]]
        _apply("ship", origin_spans[0])
    if dest_spans:
        meta["dest_text"] = text[dest_spans[-1][0]:dest_spans[-1][1]]
        _apply("recv", dest_spans[-1])
    if not origin_spans and not dest_spans:
        side = "recv" if any(w in text for w in ("收货", "目的", "发往", "发到", "卸货", "送货")) else "ship"
        _apply(side, (0, len(text)))
    return out, meta


def _strip_admin_prefix(chunk: str, prov: str, city: str, dist: str) -> str:
    names = [n for n in (prov, city, dist) if n]
    shorts = [n for n in names] + [_region_short(n) for n in names]
    # 再把 tree 中所有与 prov/city/dist 对应的名称兜底剥离
    shorts = sorted({s for s in shorts if len(s) >= 2}, key=len, reverse=True)
    cleaned = chunk.strip(" 的：:，,")
    changed = True
    while changed and cleaned:
        changed = False
        for s in shorts:
            if cleaned.startswith(s):
                rest = cleaned[len(s):]
                if len(s) == len(_region_short(s)) and s != _region_short(s) or True:
                    # 简称剥离后，紧跟的行政后缀字（省/市/区/县）一并去掉
                    if rest[:1] in ("省", "市", "区", "县") and len(rest) > 1:
                        rest = rest[1:]
                cleaned = rest.lstrip(" 的：:，,")
                changed = True
                break
    return cleaned


def _has_street_detail(detail: str) -> bool:
    return bool(detail and len(detail) >= 3 and _STREET_DETAIL_RE.search(detail))


def _fill_address_fields(text: str, fields, spans, result: Dict[str, RawField]) -> None:
    origin_chunk = (spans or {}).get("origin_text") or ""
    dest_chunk = (spans or {}).get("dest_text") or ""
    if not origin_chunk:
        found = _find_labeled(text, TEXT_FIELD_ALIASES["rawAddress"], r"[^，,。；;\n]{4,120}")
        if found:
            origin_chunk = found
    if not dest_chunk:
        found = _find_labeled(text, TEXT_FIELD_ALIASES["recvAddress"], r"[^，,。；;\n]{4,120}")
        if found:
            dest_chunk = found

    if origin_chunk and "rawAddress" in fields and fields["rawAddress"].fillable:
        ship_prov = (result.get("shipProvince") or RawField()).value or ""
        ship_city = (result.get("shipCity") or RawField()).value or ""
        ship_dist = (result.get("shipDistrict") or RawField()).value or ""
        detail = _strip_admin_prefix(origin_chunk, ship_prov, ship_city, ship_dist)
        detail = re.sub(r"^(?:装货详细地址|发货详细地址|详细地址|装货地址)[:：为是]?\s*", "", detail)
        origin_full = origin_chunk.strip(" 的：:，,")
        if _has_street_detail(detail):
            result["rawAddress"] = RawField(value=origin_full, confidence=0.92)
            if "shipAddress" in fields and fields["shipAddress"].fillable and "shipAddress" not in result:
                result["shipAddress"] = RawField(value=detail, confidence=0.9)

    if dest_chunk and "recvAddress" in fields and fields["recvAddress"].fillable:
        recv_prov = (result.get("recvProvince") or RawField()).value or ""
        recv_city = (result.get("recvCity") or RawField()).value or ""
        recv_dist = (result.get("recvDistrict") or RawField()).value or ""
        detail = _strip_admin_prefix(dest_chunk, recv_prov, recv_city, recv_dist)
        detail = re.sub(r"^(?:卸货详细地址|收货详细地址|详细地址|收货地址|卸货地址)[:：为是]?\s*", "", detail)
        if _has_street_detail(detail):
            result["recvAddress"] = RawField(value=detail, confidence=0.92)
