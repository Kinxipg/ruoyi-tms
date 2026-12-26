"""日志兜底脱敏：任何一条日志记录在落盘前都要过一遍 PII 掩码。

为什么需要「兜底」而不是「每个调用点自己打码」：
   侧车里有大量 `logger.info("...%s", payload)` 式的写法，只要有一处忘了打码，
   身份证和手机号就会永久写进 `logs/assistant.log`。红线是「日志不得出现用户原文与 PII」，
   所以这里在 logging 层加一道与业务无关的过滤器：**先脱敏，再落盘**。

用法（由 app/main.py 在启动时调用）：
    from .services.pii_log import install_pii_filter
    install_pii_filter()          # 给 root logger 与其全部 handler 挂上过滤器

过滤器是幂等的：重复安装（uvicorn --reload 会重复导入模块）不会叠加多个实例。
"""

from __future__ import annotations

import logging
import re
from typing import Any, Tuple

# 18 位身份证（末位可为 X）与 11 位手机号；与 extract_rules 保持同样的「独立成词」边界，
# 避免把更长的数字串截一段出来打码、留下残余明文。
_ID_CARD_RE = re.compile(r"(?<!\d)(\d{17}[\dXx])(?!\d)")
_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
# 15 位老身份证（纯数字），同样独立成词
_ID_CARD_15_RE = re.compile(r"(?<!\d)(\d{15})(?!\d)")


def mask_id_card(value: str) -> str:
    """330203199003071232 → 3302**********1232"""
    if len(value) < 8:
        return "*" * len(value)
    return value[:4] + "*" * (len(value) - 8) + value[-4:]


def mask_phone(value: str) -> str:
    """13900001111 → 139****1111"""
    if len(value) < 7:
        return "*" * len(value)
    return value[:3] + "****" + value[-4:]


def mask_text(value: str) -> str:
    """把一段文本里的身份证/手机号替换成掩码形态。"""
    if not value:
        return value
    masked = _ID_CARD_RE.sub(lambda m: mask_id_card(m.group(1)), value)
    masked = _PHONE_RE.sub(lambda m: mask_phone(m.group(1)), masked)
    masked = _ID_CARD_15_RE.sub(lambda m: mask_id_card(m.group(1)), masked)
    return masked


def _mask_arg(value: Any) -> Any:
    """只处理字符串，其它类型原样返回，保证 `%d` / `%s` 格式化不被破坏。"""
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, bytes):
        try:
            return mask_text(value.decode("utf-8", "replace")).encode("utf-8")
        except Exception:  # pragma: no cover - 极端编码场景
            return value
    return value


class PiiFilter(logging.Filter):
    """logging 层兜底脱敏过滤器：改写 record.msg 与 record.args，永不丢弃记录。"""

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003 - logging 约定名
        try:
            if isinstance(record.msg, str):
                record.msg = mask_text(record.msg)
            elif record.msg is not None:
                # 直接传了 dict / 对象：转成字符串再脱敏，避免 str() 结果绕过过滤器
                record.msg = mask_text(str(record.msg))
                record.args = None

            if record.args:
                if isinstance(record.args, dict):
                    record.args = {key: _mask_arg(val) for key, val in record.args.items()}
                elif isinstance(record.args, tuple):
                    record.args = tuple(_mask_arg(item) for item in record.args)
                else:  # 单值 args
                    record.args = _mask_arg(record.args)
        except Exception:  # pragma: no cover - 脱敏绝不能反过来打断日志
            pass
        return True


def _attach(logger: logging.Logger) -> None:
    if not any(isinstance(item, PiiFilter) for item in logger.filters):
        logger.addFilter(PiiFilter())
    for handler in logger.handlers:
        if not any(isinstance(item, PiiFilter) for item in handler.filters):
            handler.addFilter(PiiFilter())


def install_pii_filter(logger_names: Tuple[str, ...] = ("",)) -> None:
    """给 root（或指定名字）logger 及其全部 handler 挂上脱敏过滤器。"""
    targets = [logging.getLogger(name) for name in logger_names]
    # 常见的业务 logger 也一起挂，防止将来有人 getLogger("assistant.xxx") 后单独设 level
    targets.append(logging.getLogger("assistant"))
    for logger in targets:
        _attach(logger)
        for child in logging.Logger.manager.loggerDict.values():
            if not isinstance(child, logging.Logger):  # PlaceHolder
                continue
            if logger is logging.getLogger("assistant") and child.name.startswith("assistant."):
                _attach(child)
