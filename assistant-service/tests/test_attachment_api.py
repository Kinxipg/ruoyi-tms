"""FR14 附件回填 HTTP 契约测试：URL → 附件字段，只回填不提交。"""

from typing import Dict, Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.settings import get_settings

URL = "/api/v1/assistant/attachment"


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def headers() -> Dict[str, str]:
    return {"X-Assistant-Key": get_settings().internal_key}


def test_attachment_fills_first_attachment_field(client: TestClient, headers: Dict[str, str]):
    resp = client.post(
        URL,
        json={"formKey": "driver", "url": "/profile/upload/2026/12/14/idcard.png"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["formKey"] == "driver"
    assert data["fields"], data
    prop, value = next(iter(data["fields"].items()))
    assert value == "/profile/upload/2026/12/14/idcard.png"
    assert data["labels"][prop]


def test_attachment_accepts_explicit_field(client: TestClient, headers: Dict[str, str]):
    schema = client.get("/api/v1/assistant/schemas/driver", headers=headers).json()["data"]
    attachment_fields = [f["prop"] for f in schema["fields"] if f["type"] == "attachment"]
    assert attachment_fields, schema
    target = attachment_fields[-1]
    resp = client.post(
        URL,
        json={"formKey": "driver", "field": target, "url": "https://example.com/a.jpg"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert list(resp.json()["fields"]) == [target]


def test_attachment_rejects_bad_url(client: TestClient, headers: Dict[str, str]):
    resp = client.post(
        URL,
        json={"formKey": "driver", "url": "javascript:alert(1)"},
        headers=headers,
    )
    assert resp.status_code == 400
    assert "附件" in resp.json()["detail"]


def test_attachment_rejects_unknown_field(client: TestClient, headers: Dict[str, str]):
    resp = client.post(
        URL,
        json={"formKey": "driver", "field": "nope", "url": "/a.png"},
        headers=headers,
    )
    assert resp.status_code == 400
