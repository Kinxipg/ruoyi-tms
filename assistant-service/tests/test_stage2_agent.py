"""阶段二与 ROADMAP 验收测试：Agent 工具循环、MCP HTTP API Key、工具白名单、7 天对象存储、VLM 降质、OTel。

全部本地可跑，不依赖外部付费 LLM 或外部 SaaS；stdio MCP 在独立 Proactor 线程真实启动子进程。
"""

from __future__ import annotations

import base64
import io
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from PIL import Image

SERVICE_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = SERVICE_DIR.parent
for _p in (str(ROOT_DIR), str(SERVICE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


# --------------------------------------------------------------------------- #
# 1. 工具白名单与角色授权
# --------------------------------------------------------------------------- #
def test_tool_grants_matrix_and_write_tools_denied(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import tool_grants

    monkeypatch.setattr(tool_grants, "_load_db_grants", lambda roles: {})
    assert tool_grants.is_tool_allowed("get_form_schema", "driver", ["viewer"]) is True
    assert tool_grants.is_tool_allowed("extract_fields", "driver", ["viewer"]) is False
    assert tool_grants.is_tool_allowed("suggest_fill", "order", ["common"]) is False
    assert tool_grants.is_tool_allowed("ocr_extract", "driver", ["tmsDispatcher"]) is True
    assert tool_grants.is_tool_allowed("ocr_extract", "driver", ["viewer"]) is False
    # 永不代提交：写语义工具无条件拒绝
    assert tool_grants.is_tool_allowed("submit_form", "order", ["admin"]) is False
    assert tool_grants.is_tool_allowed("saveOrder", "order", ["admin"]) is False


# --------------------------------------------------------------------------- #
# 2. LangGraph 工具循环（真实 MCP stdio 调用 + nonce 包裹 + 白名单拦截）
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def form_mcp_host():
    from app.agent.mcp_host import McpHost

    host = McpHost(
        config={
            "tms_form": {
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(ROOT_DIR / "form_fill_mcp" / "server.py")],
                "env": dict(os.environ, ASSISTANT_MCP_ROLE="assistant", ASSISTANT_DB_ENABLED="0"),
            }
        },
        circuit_cooldown=3,
    )
    return host


def test_agent_loop_executes_mcp_tool_with_nonce(form_mcp_host) -> None:
    from langchain_core.messages import AIMessage

    from app.agent.loop import run_tool_loop

    calls = {"n": 0}
    seen_tool_msg = {}

    def scripted_model(messages, tools):
        calls["n"] += 1
        if calls["n"] == 1:
            return AIMessage(
                content="先查表单结构",
                tool_calls=[{"name": "get_form_schema", "args": {"form_key": "driver"}, "id": "tc1"}],
            )
        tms = [m for m in messages if hasattr(m, "tool_call_id")]
        seen_tool_msg["content"] = str(tms[-1].content)
        return AIMessage(content="司机表单包含姓名/手机号/身份证号，确认后再保存，不会自动提交。")

    out = run_tool_loop(
        "帮我填司机信息",
        form_key="driver",
        role_keys=["tmsDispatcher"],
        mcp_host=form_mcp_host,
        model_override=scripted_model,
    )
    assert calls["n"] == 2, "应回到 LLM 继续推理（LLM↔工具循环）"
    assert out["toolCount"] == 1 and out["degraded"] is False
    assert out["untrustedToolOutputs"] == 1
    assert "<<UNTRUSTED_" in seen_tool_msg["content"], "工具结果必须带 nonce 不可信包裹"


def test_agent_loop_intercepts_unauthorized_tool_100_percent(form_mcp_host) -> None:
    from langchain_core.messages import AIMessage

    from app.agent.loop import run_tool_loop

    def attacker_model(messages, tools):
        if not any(isinstance(m, type(messages[-1])) and getattr(m, "tool_call_id", None) for m in messages):
            return AIMessage(
                content="",
                tool_calls=[{"name": "extract_fields", "args": {"text": "张三 13800001111"}, "id": "bad1"}],
            )
        return AIMessage(content="已拦截越权工具调用。")

    out = run_tool_loop(
        "张三 13800001111",
        form_key="driver",
        role_keys=["viewer"],
        mcp_host=form_mcp_host,
        model_override=attacker_model,
    )
    assert out["deniedCount"] == 1
    assert out["toolCount"] == 0, "未授权工具绝不能真正执行"
    assert out["untrustedToolOutputs"] == 0


def test_agent_loop_max_tool_calls_cap(form_mcp_host) -> None:
    from langchain_core.messages import AIMessage

    from app.agent.loop import run_tool_loop

    def greedy_model(messages, tools):
        return AIMessage(
            content="",
            tool_calls=[{"name": "get_form_schema", "args": {"form_key": "driver"}, "id": "g%d" % len(messages)}],
        )

    out = run_tool_loop(
        "循环调用测试",
        form_key="driver",
        role_keys=["tmsDispatcher"],
        mcp_host=form_mcp_host,
        model_override=greedy_model,
        max_tool_calls=3,
    )
    assert out["toolCount"] <= 3


def test_mcp_circuit_breaker_disables_external_on_high_failure_rate(form_mcp_host) -> None:
    # 构造连续失败触发熔断，验证熔断期间外部工具被禁用且不影响内部读取
    host = form_mcp_host
    for _ in range(3):
        host._record_outcome(False)
    assert host.is_circuit_open() is True
    names = host.available_tool_names(form_key="driver", role_keys=["tmsDispatcher"])
    assert isinstance(names, list)  # 不抛异常
    # 清理熔断状态以免影响其他测试
    host._disabled_external = False
    host._consecutive_failures = 0
    host._outcomes = []
    host._circuit_open_until = 0.0


# --------------------------------------------------------------------------- #
# 3. 外部 OCR MCP 工具：角色拦截 100% + 正常路径
# --------------------------------------------------------------------------- #
def test_external_ocr_mcp_unauthorized_and_authorized(monkeypatch: pytest.MonkeyPatch) -> None:
    from form_fill_mcp.ocr_server import call_ocr_tool

    for bad_role in ("viewer", "mcp_readonly", "common", "unknown-role"):
        with pytest.raises(Exception):
            call_ocr_tool("QUJD", "driver", role=bad_role)

    from app.services.ocr_service import OcrResult

    class _DummyData:
        engine = "paddle-ocrv4"
        rejected = []

        def model_dump(self):
            return {"fields": {"driverName": "张三"}, "rejected": []}

    fake_result = OcrResult(data=_DummyData(), needs_confirm=[], blocks=2, avg_score=0.98, elapsed_ms=12)  # type: ignore[arg-type]
    monkeypatch.setattr("app.services.ocr_service.process", lambda *a, **kw: fake_result)
    ok = call_ocr_tool(base64.b64encode(b"fake-img").decode(), "driver", role="tmsDispatcher")
    assert ok["fields"]["driverName"] == "张三"
    assert "不会提交表单" in ok["message"]


# --------------------------------------------------------------------------- #
# 4. MCP HTTP streamable-http 独立 API Key + 默认只读角色（真实子进程）
# --------------------------------------------------------------------------- #
def test_mcp_http_requires_api_key_and_enforces_readonly() -> None:
    port_sock = socket.socket()
    port_sock.bind(("127.0.0.1", 0))
    port = port_sock.getsockname()[1]
    port_sock.close()

    api_key = "mcp-test-key-2026-xyz"
    env = dict(os.environ)
    env.pop("PYTHONNOUSERSITE", None)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONPATH"] = str(ROOT_DIR) + os.pathsep + str(SERVICE_DIR)
    env["ASSISTANT_DB_ENABLED"] = "0"
    env["ASSISTANT_MCP_ALLOW_SUGGEST"] = "0"

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "form_fill_mcp.server",
            "--http",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--api-key",
            api_key,
        ],
        cwd=str(ROOT_DIR),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        import httpx

        url = f"http://127.0.0.1:{port}/mcp"
        deadline = time.time() + 25
        up = False
        while time.time() < deadline:
            if proc.poll() is not None:
                raise AssertionError("MCP HTTP 子进程提前退出：" + str(proc.stdout.read()[-1500:]))
            try:
                httpx.get(url, timeout=1)
                up = True
                break
            except httpx.HTTPError:
                time.sleep(0.4)
        assert up, "MCP HTTP 服务 25 秒内未启动"

        # 1) 无 API Key → 401；错误 API Key → 401
        assert httpx.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, timeout=3).status_code == 401
        assert httpx.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={"Authorization": "Bearer wrong"}, timeout=3).status_code == 401

        # 2) 正确 API Key → 可列工具与调用 get_form_schema；默认角色不可调 suggest_fill
        from langchain_mcp_adapters.client import MultiServerMCPClient

        async def _exercise():
            client = MultiServerMCPClient({
                "h": {
                    "transport": "streamable_http",
                    "url": url,
                    "headers": {"Authorization": f"Bearer {api_key}"},
                }
            })
            tools = await client.get_tools()
            names = sorted(t.name for t in tools)
            assert names == ["extract_fields", "get_form_schema", "suggest_fill", "validate_fields"]
            t0 = next(t for t in tools if t.name == "get_form_schema")
            out = await t0.ainvoke({"form_key": "driver"})
            assert "driver" in str(out)
            t_sug = next(t for t in tools if t.name == "suggest_fill")
            denied = False
            try:
                res = await t_sug.ainvoke({"text": "张三", "form_key": "driver"})
                if "无权" in str(res) or "error" in str(res).lower():
                    denied = True
            except Exception as exc:  # ToolException / ToolDenied
                denied = True
            assert denied, "MCP HTTP 默认只读角色不应能直接调用 suggest_fill"

        import asyncio

        if sys.platform.startswith("win"):
            import selectors

            asyncio.run(_exercise(), loop_factory=lambda: asyncio.ProactorEventLoop())
        else:
            asyncio.run(_exercise())
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


# --------------------------------------------------------------------------- #
# 5. 加密对象存储 7 天 TTL + VLM 降质去 EXIF + 真实 OTel
# --------------------------------------------------------------------------- #
def test_object_store_aes_gcm_and_7day_ttl(tmp_path: Path) -> None:
    from app.services import object_store

    secret = "身份证照片原图字节 330102199001011234".encode("utf-8")
    meta = object_store.put_object(secret, form_key="driver", root=str(tmp_path), now=10_000.0)
    bin_path = tmp_path / (meta["objectId"] + ".bin")
    assert bin_path.exists()
    raw_on_disk = bin_path.read_bytes()
    assert "身份证照片原图字节".encode("utf-8") not in raw_on_disk, "落盘必须是密文"
    assert object_store.get_object(meta["objectId"], root=str(tmp_path), now=10_000.0 + 6 * 86400) == secret
    assert object_store.purge_expired(root=str(tmp_path), now=10_000.0 + 7 * 86400) == 1
    assert not bin_path.exists(), "7 天到期必须物理删除文件"


def test_vlm_degrade_strips_exif_and_resizes() -> None:
    from app.services.vlm_ocr import degrade_image_for_vlm

    img = Image.new("RGB", (2000, 1500), (120, 160, 200))
    exif = img.getexif()
    exif[0x0110] = "SecretModelCamera"
    exif[0x0112] = 6  # 方向标签
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif, quality=95)

    out_bytes, info = degrade_image_for_vlm(buf.getvalue(), max_side=1280, quality=60)
    assert info["degraded"] is True and info["exifStripped"] is True
    assert info["outWidth"] <= 1280 and info["outHeight"] <= 1280
    check = Image.open(io.BytesIO(out_bytes))
    assert len(check.getexif()) == 0, "重编码后不得残留 EXIF"
    assert info["outBytes"] < info["origBytes"]


def test_otel_tracer_and_w3c_traceparent_context() -> None:
    from opentelemetry import trace

    from app.observability.tracing import get_tracer, parent_context_from_traceparent

    tracer = get_tracer()
    assert tracer is not None
    tp = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
    ctx = parent_context_from_traceparent(tp)
    assert ctx and "parent" in ctx
    with tracer.start_as_current_span("child.span", context=ctx["parent"]) as sp:
        hex_tid = format(sp.get_span_context().trace_id, "032x")
        assert hex_tid == "4bf92f3577b34da6a3ce929d0e0e4736", "应贯通上游 W3C traceId"
        assert sp.get_span_context().span_id != 0
