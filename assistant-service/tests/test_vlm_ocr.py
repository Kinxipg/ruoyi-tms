"""VLM 拍照识别通道测试（不联网：httpx.Client 用本地替身）。"""

from __future__ import annotations

from typing import Any, Dict

import pytest

from app.models import RawField
from app.services import ocr_service, vlm_ocr
from app.services.llm import _coerce_payload
from app.services.registry import get_registry
from app.settings import get_settings


class _FakeResponse:
    status_code = 200

    def json(self) -> Dict[str, Any]:
        return {
            "choices": [
                {
                    "message": {
                        "content": '```json\n{"driverName": {"value": "杨伟伟", "confidence": 0.96}, '
                        '"idCard": {"value": "330102196807230280", "confidence": 0.95}}\n```'
                    }
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        }


class _FakeClient:
    calls: list = []

    def __init__(self, **kwargs: Any) -> None:
        pass

    def __enter__(self) -> "_FakeClient":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def post(self, url: str, json: Any = None, headers: Any = None) -> _FakeResponse:
        _FakeClient.calls.append((url, json))
        return _FakeResponse()


def _enable_vlm(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_api_key", "unit-test-key")
    monkeypatch.setattr(settings, "llm_base_url", "http://gateway.test/v1")
    monkeypatch.setattr(settings, "llm_model", "cn:deepseek-v4-flash")
    monkeypatch.setattr(settings, "ocr_provider", "vlm")
    monkeypatch.setattr(settings, "vlm_model", "cn:deepseek-v4-flash")


def test_coerce_payload_unwraps_fields_wrapper() -> None:
    payload = {
        "formKey": "order",
        "fields": {"customerName": "华东化工有限公司", "contactPhone": "13800001234"},
    }
    result = _coerce_payload(payload)
    assert result["customerName"].value == "华东化工有限公司"
    assert result["contactPhone"].value == "13800001234"
    assert "formKey" not in result


def test_vlm_recognize_sends_image_and_parses_flat_json(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_vlm(monkeypatch)
    _FakeClient.calls = []
    monkeypatch.setattr(vlm_ocr.httpx, "Client", _FakeClient)

    raw = vlm_ocr.recognize(b"\x89PNG\r\n\x1a\nfake", get_registry().get("driver"))

    assert raw["driverName"].value == "杨伟伟"
    assert raw["idCard"].value == "330102196807230280"
    url, body = _FakeClient.calls[0]
    assert url.endswith("/chat/completions")
    assert body["model"] == "cn:deepseek-v4-flash"
    image = body["messages"][1]["content"][1]["image_url"]["url"]
    assert image.startswith("data:image/png;base64,")


def test_ocr_process_uses_vlm_first(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_vlm(monkeypatch)
    monkeypatch.setattr(
        vlm_ocr,
        "recognize",
        lambda data, schema, model=None: {"driverName": RawField(value="张三", confidence=0.99)},
    )

    def _never_called(data: bytes):
        raise AssertionError("vlm 成功时不应调用本地 OCR")

    monkeypatch.setattr(ocr_service, "detect_blocks", _never_called)
    result = ocr_service.process(b"x", "driver")
    assert result.data.engine == "vlm-ocr"
    assert result.data.fields["driverName"] == "张三"
    assert result.blocks == 1


def test_ocr_process_falls_back_to_rapidocr_when_vlm_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_vlm(monkeypatch)

    def _boom(data: bytes, schema, model=None):
        raise RuntimeError("gateway timeout")

    monkeypatch.setattr(vlm_ocr, "recognize", _boom)
    monkeypatch.setattr(
        ocr_service,
        "detect_blocks",
        lambda data: [ocr_service.OcrBlock(text="姓名 张三", score=0.99, y=100, x=60, height=24, width=200)],
    )
    result = ocr_service.process(b"x", "driver")
    assert result.data.engine == "ocr"
    assert result.data.fields["driverName"] == "张三"


def test_ocr_provider_rapidocr_disables_vlm(monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_vlm(monkeypatch)
    monkeypatch.setattr(get_settings(), "ocr_provider", "rapidocr")
    assert get_settings().vlm_enabled is False
