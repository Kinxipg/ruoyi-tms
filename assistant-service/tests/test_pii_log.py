"""日志兜底脱敏（PII）单元测试。

验收点：日志里**永远**不能出现身份证与手机号原文，无论调用点是
`logger.info("...%s", value)`、`logger.info({"text": value})` 还是混合参数。
"""

import io
import logging
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.services.pii_log import (  # noqa: E402
    PiiFilter,
    install_pii_filter,
    mask_id_card,
    mask_phone,
    mask_text,
)

ID_CARD = "330203198805124514"
PHONE = "13800138000"


def _logger_with_filter(name: str):
    """造一个只写内存流的 logger，且完全复刻生产的两道防线（logger + handler 都挂过滤器）。"""
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler.addFilter(PiiFilter())
    logger.addHandler(handler)
    logger.addFilter(PiiFilter())
    return logger, stream


def test_mask_id_card_and_phone_shape():
    assert mask_id_card(ID_CARD) == "3302**********4514"
    assert mask_phone(PHONE) == "138****8000"


def test_mask_text_hides_all_pii():
    raw = "用户原文：身份证%s，手机%s，车牌浙B12345" % (ID_CARD, PHONE)
    masked = mask_text(raw)
    assert ID_CARD not in masked
    assert PHONE not in masked
    assert "3302**********4514" in masked
    assert "138****8000" in masked
    # 非 PII 内容原样保留，日志仍然可读、可排查
    assert "浙B12345" in masked


def test_mask_text_keeps_longer_digit_runs_intact():
    """19/22 位数字串不是身份证，不应被截一段打码后留下残余明文。"""
    raw = "运单号3302031988051245141234"
    assert mask_text(raw) == raw


def test_filter_masks_positional_args():
    logger, stream = _logger_with_filter("pii-test-args")
    logger.info("识别结果 form=%s idCard=%s phone=%s", "driver", ID_CARD, PHONE)
    output = stream.getvalue()
    assert ID_CARD not in output and PHONE not in output
    assert "3302**********4514" in output and "138****8000" in output
    assert "form=driver" in output  # 格式化没被破坏


def test_filter_masks_dict_and_object_messages():
    logger, stream = _logger_with_filter("pii-test-dict")
    logger.warning("请求体：%s", {"text": "身份证" + ID_CARD, "phone": PHONE})
    logger.error({"text": "身份证" + ID_CARD})
    output = stream.getvalue()
    assert ID_CARD not in output and PHONE not in output
    assert output.count("3302**********4514") >= 2


def test_filter_keeps_non_string_args_formattable():
    logger, stream = _logger_with_filter("pii-test-mixed")
    logger.info("filled=%d pii=%s", 3, PHONE)
    assert "filled=3" in stream.getvalue()
    assert PHONE not in stream.getvalue()


def test_install_pii_filter_is_idempotent():
    install_pii_filter()
    install_pii_filter()
    root = logging.getLogger()
    assert sum(1 for item in root.filters if isinstance(item, PiiFilter)) == 1
    for handler in root.handlers:
        assert sum(1 for item in handler.filters if isinstance(item, PiiFilter)) == 1


def test_app_installs_filter_on_root_and_handlers():
    """导入应用后，真实的 root logger 与全部 handler 都已经带上兜底脱敏。"""
    import app.main  # noqa: F401 - 导入即安装

    root = logging.getLogger()
    assert any(isinstance(item, PiiFilter) for item in root.filters)
    assert any(
        isinstance(item, PiiFilter) for handler in root.handlers for item in handler.filters
    )
    assert any(
        isinstance(item, PiiFilter) for item in logging.getLogger("assistant").filters
    )
