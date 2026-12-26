"""OCR 通道（M5）：拍照 → 文本块 → 锚点切分 → **同一套 validators**。

为什么不是"OCR 出来一段文字再丢给 LLM/规则引擎"：
    文本路径的规则引擎靠"字段名 + 值"的句式（`姓名 张伟，身份证 330…`）；
    证件图像经 OCR 后是**空间分布的多行碎片**（`姓名张伟`、`证号330102…` 常常粘成一行），
    直接拼成一段话会丢掉"哪一行属于哪个字段"的信息，也拿不到逐块置信度。
    所以这里按**锚点（标签）切分**：谁挨着标签，值就是谁的；切完再进代码校验。
    校验器只有一份（validators.py），这里是"另一条入口"，不是"另一套规则"。

置信度怎么用：
    每个字段的置信度取"标签块 + 值块"的较小值；低于阈值（默认 0.85）的字段
    即使格式合法也进 `lowConfidence`，前端必须让人再看一眼。OCR 认错一个字
    （`B` 认成 `8`）在格式校验里往往是**合法**的，代码校验兜不住，只能靠人眼。
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ..models import RawField
from ..settings import get_settings
from .fill_service import assemble_data, resolve_form
from .registry import Schema

logger = logging.getLogger("assistant.ocr")


class OcrUnavailable(RuntimeError):
    """OCR 引擎不可用（没装包 / 模型缺失）。上层应回落到"手工录入"。"""


class OcrInputError(ValueError):
    """输入不合法（非图片 / 太大 / 空白图）。"""


# 标签锚点：键必须是 **registry 里的真实 prop**（见 schemas_data/*.yaml），
# 否则切出来的候选会被 judge_fields 当成未知字段丢掉。
# 长的放前面，避免 `证号` 抢走 `驾驶证号`、`车型` 抢走 `车辆类型`。
ANCHORS: Dict[str, List[str]] = {
    # driver
    "driverName": ["姓名", "姓 名", "名字", "驾驶员姓名"],
    "idCard": ["公民身份号码", "公民身份证号码", "身份证号码", "身份证号", "身份证"],
    "licenseNo": ["驾驶证档案编号", "档案编号", "驾驶证号码", "驾驶证号", "证号"],
    "licenseType": ["准驾车型", "准驾"],
    "licenseExpire": ["有效期限", "有效期至", "有效日期", "驾驶证有效期", "有效期"],
    "phone": ["手机号码", "手机号", "联系电话", "手机", "电话"],
    "remark": ["备注", "说明"],
    # vehicle
    "plateNo": ["号牌号码", "车牌号码", "车牌号", "车牌", "号牌"],
    "plateType": ["号牌类型"],
    "vehicleType": ["车辆类型", "车辆种类", "车型"],
    "ownerName": ["机动车所有人", "所有人", "车主"],
    "roadTransportNo": ["道路运输证号", "运输证号", "道路运输证"],
    "insuranceExpire": ["保险到期", "保险有效期至", "保险期间", "保险期限"],
    "lengthM": ["车长", "长度"],
    "loadTon": ["载重", "核定载质量", "载质量"],
    # order
    "customerName": ["客户名称", "客户单位", "客户"],
    "contactPerson": ["联系人", "对接人", "经办人"],
    "contactPhone": ["联系电话", "联系方式", "电话", "手机号", "手机"],
    "rawAddress": ["提货地址", "发货地址", "装货地址", "起运地", "原始地址"],
    "shipAddress": ["装货详细地址", "详细地址"],
    "recvAddress": ["卸货地址", "收货地址", "送货地址", "目的地"],
    "recvDistrict": ["目的区县", "收货区县"],
    "orderDetailList": ["货物名称", "品名", "货物"],
}

_SEP = " \t:：|·、-—~～"
_DATE_RE = re.compile(r"(20\d{2}|19\d{2})[-./年]\s*(\d{1,2})[-./月]\s*(\d{1,2})")
_ID_RE = re.compile(r"\d{17}[\dXx]")
_PHONE_RE = re.compile(r"1[3-9]\d{9}")
_PLATE_RE = re.compile(r"[\u4e00-\u9fa5][A-Z][A-Z0-9]{4,6}")
_VIN_RE = re.compile(r"[A-HJ-NPR-Z0-9]{17}")


@dataclass
class OcrBlock:
    """一块识别文本（可能是一行，也可能是标签+值粘连的一行）。"""

    text: str
    score: float
    y: float = 0.0
    x: float = 0.0
    height: float = 0.0
    width: float = 0.0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "score": round(float(self.score), 4),
            "x": round(float(self.x), 1),
            "y": round(float(self.y), 1),
        }


@dataclass
class OcrResult:
    data: Any  # FillData
    needs_confirm: List[Dict[str, Any]] = field(default_factory=list)
    blocks: int = 0
    avg_score: float = 0.0
    elapsed_ms: int = 0
    engine: str = "ocr"
    stored_path: Optional[str] = None


# --------------------------------------------------------------------------- #
# 引擎（懒加载：第一次请求 ~3s 建模型，之后单图约 1s）
# --------------------------------------------------------------------------- #
_ENGINE: Any = None
_ENGINE_LOCK = threading.Lock()
_PADDLE_ENGINE: Any = None
_PADDLE_FAILED = False
_LAST_LOCAL_ENGINE = "ocr"


def _engine() -> Any:
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is not None:
            return _ENGINE
        try:
            from rapidocr import RapidOCR  # 延迟导入：未装 OCR 依赖时侧车仍能启动
        except Exception as exc:  # noqa: BLE001
            raise OcrUnavailable("OCR 依赖未安装（rapidocr/onnxruntime）：%s" % exc.__class__.__name__) from exc
        started = time.perf_counter()
        _ENGINE = RapidOCR()
        logger.info("OCR 引擎初始化完成，耗时 %.1fs", time.perf_counter() - started)
        return _ENGINE


def reset_engine() -> None:
    """测试用：丢弃已建引擎（换 fake engine）。"""
    global _ENGINE
    with _ENGINE_LOCK:
        _ENGINE = None


def _load_image(data: bytes) -> Any:
    if not data:
        raise OcrInputError("图片为空")
    limit = int(get_settings().ocr_max_mb * 1024 * 1024)
    if len(data) > limit:
        raise OcrInputError("图片过大（最多 %d MB）" % get_settings().ocr_max_mb)
    try:
        import io

        from PIL import Image

        image = Image.open(io.BytesIO(data))
        image.load()
    except OcrInputError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise OcrInputError("无法解析图片：%s" % exc.__class__.__name__) from exc
    if image.width * image.height > 40_000_000:
        raise OcrInputError("图片像素过大，请压缩后重试")
    return image.convert("RGB")


def _paddle_engine() -> Any:
    """PaddleOCR PP-OCRv4 懒加载单例（CPU 下显式关闭 oneDNN 以规避 PIR 兼容问题）。"""
    global _PADDLE_ENGINE
    if _PADDLE_ENGINE is not None:
        return _PADDLE_ENGINE
    with _ENGINE_LOCK:
        if _PADDLE_ENGINE is not None:
            return _PADDLE_ENGINE
        os.environ.setdefault("FLAGS_use_mkldnn", "0")
        os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
        from paddleocr import PaddleOCR

        started = time.perf_counter()
        _PADDLE_ENGINE = PaddleOCR(
            ocr_version="PP-OCRv4",
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
            text_det_limit_side_len=1280,
            enable_mkldnn=False,
        )
        logger.info("PaddleOCR PP-OCRv4 初始化完成，耗时 %.1fs", time.perf_counter() - started)
        return _PADDLE_ENGINE


def _parse_paddle_predict(output: Any) -> List[OcrBlock]:
    blocks: List[OcrBlock] = []
    for item in output or []:
        d = getattr(item, "json", None)
        if d is not None:
            d = d() if callable(d) else d
        elif not isinstance(item, dict):
            d = dict(item) if hasattr(item, "items") else {}
        if isinstance(d, dict) and isinstance(d.get("res"), dict):
            d = d["res"]
        if not isinstance(d, dict):
            continue
        txts = list(d.get("rec_texts") or [])
        scores = list(d.get("rec_scores") or [])
        polys = d.get("rec_polys") if d.get("rec_polys") is not None else d.get("dt_polys")
        for index, text in enumerate(txts):
            clean = str(text or "").strip()
            if not clean:
                continue
            score = float(scores[index]) if index < len(scores) else 0.9
            box = polys[index] if polys is not None and index < len(polys) else None
            if box is not None and len(box) > 0:
                xs = [float(pt[0]) for pt in box]
                ys = [float(pt[1]) for pt in box]
                blocks.append(OcrBlock(clean, score, x=min(xs), y=min(ys), height=max(ys) - min(ys), width=max(xs) - min(xs)))
            else:
                blocks.append(OcrBlock(clean, score))
    blocks.sort(key=lambda item: (round(item.y / 20), item.x))
    return blocks


def detect_blocks(data: bytes) -> List[OcrBlock]:
    """跑本地 OCR：优先 PaddleOCR PP-OCRv4，失败自动回退 RapidOCR（离线可继续识别）。"""
    global _LAST_LOCAL_ENGINE, _PADDLE_FAILED
    image = _load_image(data)
    import numpy as np

    provider = (get_settings().ocr_provider or "auto").lower()
    if provider != "rapidocr" and not _PADDLE_FAILED:
        try:
            output = _paddle_engine().predict(np.array(image))
            blocks = _parse_paddle_predict(output)
            if blocks:
                _LAST_LOCAL_ENGINE = "paddle-ocrv4"
                return blocks
        except Exception as exc:  # noqa: BLE001 - Paddle 不可用/推理失败回退 RapidOCR
            _PADDLE_FAILED = True
            logger.warning("PaddleOCR PP-OCRv4 推理失败，回退 RapidOCR：%s", exc.__class__.__name__)

    _LAST_LOCAL_ENGINE = "ocr"
    engine = _engine()
    try:
        output = engine(np.array(image))
    except Exception as exc:  # noqa: BLE001 - 推理失败按不可用处理，让上层降级人工录入
        raise OcrUnavailable("OCR 推理失败：%s" % exc.__class__.__name__) from exc

    txts = list(getattr(output, "txts", None) or [])
    scores = list(getattr(output, "scores", None) or [])
    boxes = getattr(output, "boxes", None)
    blocks = []
    for index, text in enumerate(txts):
        score = float(scores[index]) if index < len(scores) else 0.0
        box = boxes[index] if boxes is not None and index < len(boxes) else None
        if box is None:
            blocks.append(OcrBlock(text=str(text).strip(), score=score))
            continue
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        blocks.append(
            OcrBlock(
                text=str(text).strip(),
                score=score,
                x=min(xs),
                y=min(ys),
                height=max(ys) - min(ys),
                width=max(xs) - min(xs),
            )
        )
    blocks.sort(key=lambda item: (round(item.y / 20), item.x))
    return [block for block in blocks if block.text]


# --------------------------------------------------------------------------- #
# 锚点切分
# --------------------------------------------------------------------------- #
def _normalize(text: str) -> str:
    return text.replace("：", ":").replace("．", ".").replace("　", " ")


def _clean_value(raw: str) -> str:
    return raw.strip().strip(_SEP).strip()


def _anchor_regex(schema: Schema) -> Tuple["re.Pattern[str]", Dict[str, str]]:
    """把「别名 → prop」编成一个正则；别名按长度倒序，长标签优先。"""
    pairs: List[Tuple[str, str]] = []
    for field_def in schema.fields:
        if not field_def.fillable:
            continue
        aliases = list(ANCHORS.get(field_def.prop) or [])
        if field_def.label and field_def.label not in aliases:
            aliases.append(field_def.label)
        for extra_alias in list(getattr(field_def, "aliases", None) or []):
            if extra_alias and extra_alias not in aliases:
                aliases.append(extra_alias)
        for alias in aliases:
            if alias:
                pairs.append((alias.replace(" ", ""), field_def.prop))
    pairs.sort(key=lambda item: len(item[0]), reverse=True)
    alias_to_prop: Dict[str, str] = {}
    for alias, prop in pairs:
        alias_to_prop.setdefault(alias, prop)
    pattern = "|".join(re.escape(alias) for alias in alias_to_prop)
    return re.compile(pattern), alias_to_prop


def split_blocks(blocks: List[OcrBlock], schema: Schema) -> Dict[str, RawField]:
    """把文本块切成 `prop → 候选值`。同名字段出现多次取第一个（证件正面信息不会重复）。"""
    pattern, alias_to_prop = _anchor_regex(schema)
    found: Dict[str, RawField] = {}
    pending: List[Tuple[str, OcrBlock]] = []  # 只有标签没值的块，等下一行补

    for block in blocks:
        text = _normalize(block.text).replace(" ", "")
        matches = list(pattern.finditer(text))
        if not matches:
            continue
        for index, match in enumerate(matches):
            prop = alias_to_prop.get(match.group(0))
            if not prop:
                continue
            start = match.end()
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            value = _clean_value(text[start:end])
            if value:
                _put(found, prop, value, block.score)
            else:
                pending.append((prop, block))

    # 标签独占一行 → 取空间上紧贴其下方、横向有重叠的块当作值
    for prop, label_block in pending:
        if prop in found:
            continue
        best: Optional[OcrBlock] = None
        # 1) 先找同一行右侧紧邻的值块（PaddleOCR 常把"标签"与"值"框成两个水平文本框）
        right_candidates: List[Tuple[float, OcrBlock]] = []
        for block in blocks:
            if block is label_block or block.score <= 0:
                continue
            dy = abs(block.y - label_block.y)
            dx = block.x - (label_block.x + label_block.width)
            if dy <= max(16.0, label_block.height * 0.7) and -12.0 <= dx <= 260.0:
                right_candidates.append((max(0.0, dx), block))
        if right_candidates:
            right_candidates.sort(key=lambda pair: pair[0])
            value = _clean_value(_normalize(right_candidates[0][1].text))
            if value:
                _put(found, prop, value, min(label_block.score, right_candidates[0][1].score))
                continue
        # 2) 再找标签下方的块
        for block in blocks:
            if block is label_block or block.score <= 0:
                continue
            below = block.y - label_block.y
            if below <= 0 or below > max(60.0, label_block.height * 2.2):
                continue
            if block.x > label_block.x + max(200.0, label_block.width * 1.5):
                continue
            if best is None or block.y < best.y:
                best = block
        if best is not None:
            value = _clean_value(_normalize(best.text))
            if value:
                _put(found, prop, value, min(label_block.score, best.score))
    return found


def _put(found: Dict[str, RawField], prop: str, value: str, score: float) -> None:
    """写候选值：同一 prop 只留第一个，但对 date/enum 之类的脏值做一次"提纯"。"""
    if prop in found:
        return
    cleaned = _refine(prop, value)
    if cleaned:
        found[prop] = RawField(value=cleaned, confidence=round(float(score), 4), candidates=[])


def _refine(prop: str, value: str) -> str:
    """把 OCR 常见噪声拉回来：多日期取最后一个、车牌只要一段、姓名去数字。"""
    text = value.strip()
    lowered = prop.lower()
    if "date" in lowered or "expiry" in lowered or "expire" in lowered:
        dates = _DATE_RE.findall(text)
        if dates:
            year, month, day = dates[-1]
            return "%04d-%02d-%02d" % (int(year), int(month), int(day))
        return ""
    if lowered in ("idcard",):
        match = _ID_RE.search(text.replace(" ", ""))
        return match.group(0).upper() if match else ""
    if lowered in ("phone",):
        match = _PHONE_RE.search(re.sub(r"\D", "", text))
        return match.group(0) if match else ""
    if lowered in ("plateno",):
        compact = re.sub(r"[^A-Z0-9\u4e00-\u9fa5]", "", text.upper())  # 去掉 · ‑ 空格 等分隔符
        match = _PLATE_RE.search(compact)
        return match.group(0) if match else ""
    if lowered in ("vin",):
        match = _VIN_RE.search(text.replace(" ", "").upper())
        return match.group(0) if match else ""
    if lowered in ("drivername", "ownername", "customername", "contactperson"):
        letters = re.sub(r"[^\u4e00-\u9fa5A-Za-z·()（）]", "", text)
        return letters if 1 < len(letters) <= 40 else ""
    if lowered in ("licensetype",):
        match = re.search(r"[A-C][1-6]|B[12]|A[123]", text.upper())
        # 认不出准驾代码时不要把值丢掉：原样交上去让校验器拒绝，人才能看到"这项要改"
        return match.group(0) if match else (text if 1 < len(text) <= 10 else "")
    if lowered in ("vehicletype",):
        # 车辆类型是中文名（重型半挂牵引车），只有出现准驾代码时才取代码
        match = re.search(r"[A-C][1-6]|B[12]|A[123]", text.upper())
        return match.group(0) if match else (text if 1 < len(text) <= 20 else "")
    if lowered in ("lengthm", "loadton"):
        match = re.search(r"\d+(?:\.\d+)?", text)
        return match.group(0) if match else ""
    return text


# --------------------------------------------------------------------------- #
# 对外主流程
# --------------------------------------------------------------------------- #
def process(
    image_bytes: bytes,
    form_key: str,
    user_key: str = "-",
    trace_id: str = "-",
    model: str | None = None,
    attachment_field: str | None = None,
) -> OcrResult:
    """拍照 → 候选 → **同一套校验** → FillData（不提交、不覆盖已有值）。"""
    settings = get_settings()
    started = time.perf_counter()
    schema, _ = resolve_form(text="", form_key=form_key, user_key=user_key)
    if schema is None:
        raise OcrInputError("表单不存在：%s" % form_key)

    # 视觉模型主通道（配了网关模型时）：失败或空结果自动回退本地 RapidOCR。
    engine = "ocr"
    block_count = 0
    avg_score = 0.0
    raw: Dict[str, RawField] = {}
    if settings.vlm_enabled:
        try:
            from .vlm_ocr import recognize as vlm_recognize

            raw = vlm_recognize(image_bytes, schema, model=model)
            if not raw:
                raise OcrUnavailable("VLM 未识别到任何字段")
            # VLM 也会把「2019-01-01至2031-03-12」整段日期丢过来：走同一套 _refine。
            for prop, candidate in raw.items():
                if isinstance(candidate.value, str):
                    candidate.value = _refine(prop, candidate.value)
            engine = "vlm-ocr"
            block_count = len(raw)
            scores = [float(item.confidence or 0) for item in raw.values()]
            avg_score = round(sum(scores) / len(scores), 4) if scores else 0.0
        except Exception as exc:  # noqa: BLE001 - 任何 VLM 异常都回退本地 OCR
            logger.warning("VLM 拍照识别失败，回退本地 RapidOCR：%s", exc.__class__.__name__)
            raw = {}

    if not raw:
        blocks = detect_blocks(image_bytes)
        if not blocks:
            raise OcrInputError("没有识别到文字，请拍清楚一点（对准证件、避免反光）")

        raw = split_blocks(blocks, schema)
        # FR14 extractTo：指定附件字段时优先产出该附件声明的 extractTo 目标字段
        if attachment_field:
            target = next((f for f in schema.attachment_fields() if f.prop == attachment_field), None)
            if target is not None:
                allow = {target.extract_to} if target.extract_to else set()
                # 识别目标字段本身若未抽中，保留表单其它有效抽取作兜底
                picked = {k: v for k, v in raw.items() if k in allow}
                if picked:
                    raw = picked
        block_count = len(blocks)
        avg_score = round(sum(block.score for block in blocks) / len(blocks), 4)
        engine = _LAST_LOCAL_ENGINE if _LAST_LOCAL_ENGINE in ("paddle-ocrv4",) else "ocr"

    data = assemble_data(schema, raw, engine, int((time.perf_counter() - started) * 1000))

    needs_confirm: List[Dict[str, Any]] = []
    min_score = float(settings.ocr_min_score)
    for prop, candidate in raw.items():
        if float(candidate.confidence or 0) < min_score:
            needs_confirm.append({
                "field": prop,
                "label": _label_of(schema, prop),
                "value": str(candidate.value),
                "reason": "识别置信度 %.2f 偏低，请核对这个字" % float(candidate.confidence or 0),
            })
    for issue in data.rejected:
        needs_confirm.append({
            "field": issue.field,
            "label": issue.label,
            "value": str(data.fields.get(issue.field) or ""),
            "reason": "识别结果没通过格式校验：%s" % issue.reason,
        })
    for issue in data.lowConfidence:
        if all(item["field"] != issue.field for item in needs_confirm):
            needs_confirm.append({
                "field": issue.field,
                "label": issue.label,
                "value": str(data.fields.get(issue.field) or ""),
                "reason": issue.reason or "置信度偏低，请核对",
            })

    stored_path = _store_if_enabled(image_bytes)
    # FR14 审计：只记附件类型 + 识别出的字段名清单，绝不记图片或识别原文
    try:
        from . import audit as _audit

        with _audit._LOCK:
            _audit._RING.append({
                "event": "ocr",
                "user": user_key or "-",
                "traceId": trace_id or "-",
                "formKey": form_key,
                "attachmentType": attachment_field or "general",
                "engine": engine,
                "recognizedFields": sorted(list(raw.keys())),
                "elapsedMs": data.elapsedMs,
                "degraded": False,
            })
    except Exception:  # noqa: BLE001
        pass

    if needs_confirm:
        data.message = data.message + "；有 %d 个字段建议人工核对后再保存" % len(needs_confirm)

    logger.info(
        "ocr trace=%s form=%s blocks=%d avg=%.3f filled=%d rejected=%d confirm=%d elapsed=%dms",
        trace_id,
        form_key,
        block_count,
        avg_score,
        len(data.fields),
        len(data.rejected),
        len(needs_confirm),
        data.elapsedMs,
    )
    return OcrResult(
        data=data,
        needs_confirm=needs_confirm,
        blocks=block_count,
        avg_score=avg_score,
        elapsed_ms=int(data.elapsedMs or 0),
        stored_path=stored_path,
    )


def _label_of(schema: Schema, prop: str) -> str:
    for field_def in schema.fields:
        if field_def.prop == prop:
            return field_def.label
    return prop


def _store_if_enabled(data: bytes) -> Optional[str]:
    """默认**不落盘**；开启保留时按天分目录存，供 30 分钟 TTL 清理（FR14 红线 9）。"""
    settings = get_settings()
    if not settings.ocr_keep:
        return None
    try:
        directory = os.path.join(settings.ocr_dir, time.strftime("%Y%m%d"))
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, "ocr-%d-%s.jpg" % (int(time.time() * 1000), os.urandom(3).hex()))
        with open(path, "wb") as fh:
            fh.write(data)
        return path
    except Exception as exc:  # noqa: BLE001 - 存图失败不影响识别
        logger.warning("OCR 临时图片保存失败（已忽略）：%s", exc.__class__.__name__)
        return None


def purge_expired(days: Optional[int] = None, root: Optional[str] = None, now: Optional[float] = None) -> int:
    """清理过期的识别副本。返回删除数量。

    默认按 FR14 的 30 分钟 TTL（``ocr_keep_ttl_seconds``）清理；传入 ``days`` 时沿用
    旧式「N 天」语义，兼容旧测试。`now` 可注入，测试不必真的等。
    """
    settings = get_settings()
    ttl_seconds = int(settings.ocr_keep_ttl_seconds)
    if days is not None:
        ttl_seconds = int(days) * 86400
    base = root or settings.ocr_dir
    if not os.path.isdir(base):
        return 0
    cutoff = (now if now is not None else time.time()) - ttl_seconds
    removed = 0
    for entry in os.scandir(base):
        try:
            if entry.is_file():
                if entry.stat().st_mtime < cutoff:
                    os.remove(entry.path)
                    removed += 1
                continue
            if not entry.is_dir():
                continue
            for sub in os.scandir(entry.path):
                if sub.is_file() and sub.stat().st_mtime < cutoff:
                    os.remove(sub.path)
                    removed += 1
            if not os.listdir(entry.path):
                os.rmdir(entry.path)
        except OSError:
            logger.debug("清理 OCR 目录项失败：%s", entry.name)
    if removed:
        logger.info("已清理 %d 张过期 OCR 照片（TTL %d 秒）", removed, ttl_seconds)
    return removed
