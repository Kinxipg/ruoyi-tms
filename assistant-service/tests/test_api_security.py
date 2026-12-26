"""接口安全回归：/health 收敛、/internal/detail 鉴权、常量时间比较、参数校验错误不泄 PII。

对应审计结论：
- P0/P1：`RequestValidationError` 处理器曾把 pydantic 的 `input`（用户原文）写进日志；
- P2：内部密钥用 `!=` 比较（非常量时间）、/health 公开暴露引擎与阈值等实现细节；
- P0-02：默认内部密钥必须有醒目启动告警。
"""

import logging
import os
import sys

import pytest
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.main import _safe_key_compare, app  # noqa: E402
from app.settings import DEFAULT_INTERNAL_KEY, Settings, get_settings  # noqa: E402

client = TestClient(app)
ID_CARD = "330203198805124514"
PHONE = "13800138000"


def _headers() -> dict:
    return {"X-Assistant-Key": get_settings().internal_key}


# --------------------------------------------------------------------------- #
# /health 收敛 + /internal/detail 鉴权
# --------------------------------------------------------------------------- #
def test_health_exposes_only_status_and_version():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "UP"
    assert set(body.keys()) == {"status", "version"}
    for leaked in ("engine", "mock", "llmModel", "schemas", "confThreshold", "maxText"):
        assert leaked not in body


@pytest.mark.parametrize("headers", [{}, {"X-Assistant-Key": "wrong-key"}])
def test_internal_detail_rejects_missing_or_wrong_key(headers):
    response = client.get("/internal/detail", headers=headers)
    assert response.status_code == 401


def test_internal_detail_returns_details_with_key():
    response = client.get("/internal/detail", headers=_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "UP"
    assert body["engine"] in ("llm", "offline")
    assert "driver" in body["schemas"] and "vehicle" in body["schemas"]
    assert "confThreshold" in body and "maxText" in body
    assert body["internalKeyIsDefault"] is get_settings().internal_key_is_default


# --------------------------------------------------------------------------- #
# 常量时间比较
# --------------------------------------------------------------------------- #
def test_key_compare_matches_only_exact_value():
    assert _safe_key_compare("s3cret", "s3cret") is True
    assert _safe_key_compare("s3cre", "s3cret") is False       # 前缀
    assert _safe_key_compare("s3cret-extra", "s3cret") is False  # 更长（长度不同不报错）
    assert _safe_key_compare("", "s3cret") is False
    assert _safe_key_compare("", "") is True


def test_key_compare_handles_non_ascii_without_raising():
    """str 版 compare_digest 对非 ASCII 会抛 TypeError；这里必须安全返回布尔。"""
    assert _safe_key_compare("密钥", "密钥") is True
    assert _safe_key_compare("密钥", "口令") is False


# --------------------------------------------------------------------------- #
# 参数校验失败：400 + 不回显、不落 PII
# --------------------------------------------------------------------------- #
def test_validation_error_returns_400_and_never_logs_input(caplog):
    caplog.set_level(logging.DEBUG)
    payload = {
        "formKey": "driver",
        "text": "司机张伟",
        "currentValues": "身份证%s，手机%s" % (ID_CARD, PHONE),  # 类型非法，pydantic 带 input 回传
    }
    response = client.post("/api/v1/assistant/fill", json=payload, headers=_headers())
    assert response.status_code == 400
    assert response.json() == {"code": 400, "msg": "参数校验失败，请检查输入格式", "data": None}

    body_text = response.text
    assert ID_CARD not in body_text and PHONE not in body_text
    # 日志：既不能有原文，也不能有 pydantic 的 input 字段
    assert ID_CARD not in caplog.text and PHONE not in caplog.text
    assert "'input'" not in caplog.text
    assert "请求参数校验失败" in caplog.text
    assert "currentValues" in caplog.text  # 定位信息保留，便于排查


def test_schemas_requires_internal_key():
    assert client.get("/api/v1/assistant/schemas").status_code == 401
    assert client.get("/api/v1/assistant/schemas", headers=_headers()).status_code == 200


# --------------------------------------------------------------------------- #
# P0-02：默认密钥启动告警（只告警不阻断）
# --------------------------------------------------------------------------- #
def test_default_internal_key_logs_loud_warning(monkeypatch, caplog):
    monkeypatch.delenv("ASSISTANT_INTERNAL_KEY", raising=False)
    caplog.set_level(logging.ERROR, logger="assistant.security")
    fresh = Settings()
    assert fresh.internal_key == DEFAULT_INTERNAL_KEY
    assert fresh.internal_key_is_default is True
    assert "ASSISTANT_INTERNAL_KEY 使用默认值" in caplog.text
    assert "生产必须通过环境变量注入" in caplog.text


def test_empty_internal_key_also_warns(monkeypatch, caplog):
    monkeypatch.setenv("ASSISTANT_INTERNAL_KEY", "   ")
    caplog.set_level(logging.ERROR, logger="assistant.security")
    fresh = Settings()
    assert fresh.internal_key_is_default is True
    assert "ASSISTANT_INTERNAL_KEY 使用默认值" in caplog.text


def test_custom_internal_key_is_not_flagged(monkeypatch, caplog):
    monkeypatch.setenv("ASSISTANT_INTERNAL_KEY", "prod-key-from-env")
    caplog.set_level(logging.ERROR, logger="assistant.security")
    fresh = Settings()
    assert fresh.internal_key == "prod-key-from-env"
    assert fresh.internal_key_is_default is False
    assert "ASSISTANT_INTERNAL_KEY 使用默认值" not in caplog.text
