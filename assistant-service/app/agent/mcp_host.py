"""MCP 宿主挂载（Roadmap P2 / 阶段二 FR8）：stdio + HTTP 双传输、白名单、超时、熔断与不可信包裹。

Windows 特别处理：
- 主 FastAPI 进程在 Windows 使用 ``SelectorEventLoop``（Psycopg 要求），而 stdio MCP 子进程
  管道在 Windows 只能跑在 ``ProactorEventLoop`` 上。
- 因此这里为 MCP 单独开一个**常驻 Proactor 循环线程**，所有 ``MultiServerMCPClient`` 工具加载
  与 ``tool.ainvoke`` 都调度到该循环执行，跨循环安全（主进程无论 Selector 还是 Proactor 都可用）。

安全与可靠性约束：
- 所有 MCP 返回文本一律用 `services/untrusted.wrap` 加每次随机 nonce 分隔符包裹后再交给 LLM；
- 外部工具调用超时（默认 12s）、异常熔断（近 20 次失败率 >50% 或连续失败 ≥3 次则熔断 60s），
  熔断期间仅内部工具继续可用（Chat 不受影响）。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from ..services import tool_grants, untrusted

logger = logging.getLogger("assistant.mcp_host")

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class _LoopThread:
    def __init__(self) -> None:
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._ready = threading.Event()

        def _target() -> None:
            if sys.platform.startswith("win"):
                loop = asyncio.ProactorEventLoop()
            else:
                loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._loop = loop
            self._ready.set()
            loop.run_forever()

        self._thread = threading.Thread(target=_target, name="mcp-proactor-loop", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5)

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        assert self._loop is not None
        return self._loop

    def call(self, coro, timeout: float = 30.0):
        fut = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return fut.result(timeout=timeout)


class McpHost:
    """外部/内部 MCP 工具挂载管理器（线程安全懒加载）。"""

    def __init__(self, config: Optional[Dict[str, Dict[str, Any]]] = None, circuit_cooldown: float = 60.0) -> None:
        self.config = config if config is not None else default_mcp_config()
        self.circuit_cooldown = circuit_cooldown
        self._thread = _LoopThread()
        self._client: Any = None
        self._tools: Dict[str, Any] = {}
        self._loaded = False
        self._lock = threading.Lock()
        # 熔断状态
        self._outcomes: List[bool] = []  # True=成功, False=失败
        self._consecutive_failures = 0
        self._circuit_open_until = 0.0
        self._disabled_external: bool = False
        self.tool_timeout = float(os.getenv("ASSISTANT_MCP_TOOL_TIMEOUT", "12"))

    # ------------------------------------------------------------------ #
    # 加载与查询
    # ------------------------------------------------------------------ #
    def _ensure_loaded_sync(self) -> None:
        with self._lock:
            if self._loaded:
                return
            if not self.config or os.getenv("ASSISTANT_MCP_MOUNT", "1") == "0":
                self._loaded = True
                return
            try:
                from langchain_mcp_adapters.client import MultiServerMCPClient

                client = MultiServerMCPClient(self.config)
                raw_tools = self._thread.call(client.get_tools(), timeout=45)
                loaded: Dict[str, Any] = {}
                for t in raw_tools or []:
                    # 一个 server 名前缀（如 ocr__ocr_extract）拆出裸工具名用于白名单判定
                    short_name = str(t.name).split("__")[-1]
                    loaded[short_name] = t
                self._client = client
                self._tools = loaded
                logger.info("MCP 外部工具挂载成功：%s", sorted(loaded.keys()))
            except Exception as exc:  # noqa: BLE001
                self._open_circuit(f"挂载失败：{type(exc).__name__}")
            self._loaded = True

    def reload(self) -> None:
        with self._lock:
            self._loaded = False
            self._tools = {}
            self._client = None
        self._ensure_loaded_sync()

    def _record_outcome(self, ok: bool) -> None:
        self._outcomes = (self._outcomes + [ok])[-20:]
        self._consecutive_failures = 0 if ok else self._consecutive_failures + 1
        recent_rate = (
            sum(1 for x in self._outcomes if not x) / len(self._outcomes) if self._outcomes else 0.0
        )
        if self._consecutive_failures >= 3 or (len(self._outcomes) >= 8 and recent_rate > 0.5):
            self._open_circuit("MCP 异常率超阈值，自动禁用外部工具挂载 60s")

    def _open_circuit(self, reason: str) -> None:
        self._circuit_open_until = time.monotonic() + self.circuit_cooldown
        self._disabled_external = True
        logger.warning("外部 MCP 已熔断：%s（%.0fs 后重试）", reason, self.circuit_cooldown)

    def is_circuit_open(self) -> bool:
        if self._disabled_external and time.monotonic() >= self._circuit_open_until:
            # 冷却结束允许半开重试一次
            self._disabled_external = False
            self._consecutive_failures = 0
            self._outcomes = []
            self._loaded = False
            self._tools = {}
            return False
        return time.monotonic() < self._circuit_open_until

    def available_tool_names(self, form_key: Optional[str] = None, role_keys: Sequence[str] = ()) -> List[str]:
        self._ensure_loaded_sync()
        pool = list(self._tools.keys())
        names = []
        for t in pool:
            # 外部挂载的 suggest_fill 需显式授权；内部循环默认可用白名单由 loop 另行控制
            allow_suggest = (os.getenv("ASSISTANT_MCP_ALLOW_SUGGEST", "0") or "") == "1"
            if tool_grants.is_tool_allowed(t, form_key=form_key, role_keys=role_keys, allow_suggest=allow_suggest):
                names.append(t)
        return sorted(names)

    def get_raw_tools(self) -> Dict[str, Any]:
        self._ensure_loaded_sync()
        if self.is_circuit_open():
            return {}
        return dict(self._tools)

    def call_tool(
        self,
        name: str,
        args: Dict[str, Any],
        form_key: Optional[str] = None,
        role_keys: Sequence[str] = (),
        wrap_untrusted: bool = True,
    ) -> Dict[str, Any]:
        """同步调用一个 MCP 工具（跨线程调度到 Proactor 循环），返回含不可信包裹文本的结果。"""
        self._ensure_loaded_sync()
        started = time.perf_counter()
        short = name.split("__")[-1]
        allow_suggest = (os.getenv("ASSISTANT_MCP_ALLOW_SUGGEST", "0") or "") == "1"
        if not tool_grants.is_tool_allowed(short, form_key=form_key, role_keys=role_keys, allow_suggest=allow_suggest):
            return {"ok": False, "allowed": False, "text": "工具未授权：当前角色或表单无权调用该工具", "durationMs": 0}
        if self.is_circuit_open():
            return {"ok": False, "allowed": True, "text": "外部工具暂时不可用（熔断保护中）", "durationMs": 0}
        tool = self._tools.get(name) or self._tools.get(short)
        if tool is None:
            return {"ok": False, "allowed": True, "text": "工具未挂载", "durationMs": 0}
        try:
            out = self._thread.call(tool.ainvoke(dict(args or {})), timeout=self.tool_timeout)
            text = _tool_output_text(out)
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            self._record_outcome(True)
            wrapped, nonce = (untrusted.wrap(text) if wrap_untrusted else (text, ""))
            return {
                "ok": True,
                "allowed": True,
                "text": text,
                "wrappedText": wrapped,
                "nonce": nonce,
                "structured": out if isinstance(out, (dict, list)) else None,
                "durationMs": duration_ms,
            }
        except Exception as exc:  # noqa: BLE001
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            self._record_outcome(False)
            msg = "外部工具调用失败或超时：%s" % type(exc).__name__
            wrapped, nonce = (untrusted.wrap(msg) if wrap_untrusted else (msg, ""))
            return {
                "ok": False,
                "allowed": True,
                "text": msg,
                "wrappedText": wrapped,
                "nonce": nonce,
                "error": type(exc).__name__,
                "durationMs": duration_ms,
            }


def _tool_output_text(out: Any) -> str:
    if isinstance(out, str):
        return out
    if isinstance(out, list):
        parts = []
        for block in out:
            if isinstance(block, dict) and "text" in block:
                parts.append(str(block["text"]))
            else:
                parts.append(json.dumps(block, ensure_ascii=False, default=str))
        return "\n".join(parts)
    if isinstance(out, dict) and "structuredContent" in out and isinstance(out["structuredContent"], dict):
        return json.dumps(out["structuredContent"], ensure_ascii=False, default=str)
    return json.dumps(out, ensure_ascii=False, default=str)


def default_mcp_config() -> Dict[str, Dict[str, Any]]:
    """默认挂载配置：本地 stdio `form_fill_mcp` + 外部 stdio OCR MCP（可通过环境变量追加 HTTP MCP）。"""
    cfg: Dict[str, Dict[str, Any]] = {}
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env["ASSISTANT_MCP_ROLE"] = env.get("ASSISTANT_MCP_ROLE", "assistant")
    cfg["tms_form"] = {
        "transport": "stdio",
        "command": sys.executable,
        "args": [str(PROJECT_ROOT / "form_fill_mcp" / "server.py")],
        "env": env,
    }
    cfg["ocr"] = {
        "transport": "stdio",
        "command": sys.executable,
        "args": [str(PROJECT_ROOT / "form_fill_mcp" / "ocr_server.py")],
        "env": env,
    }
    http_url = (os.getenv("ASSISTANT_EXTERNAL_MCP_URL") or "").strip()
    if http_url:
        headers = {}
        api_key = (os.getenv("ASSISTANT_EXTERNAL_MCP_API_KEY") or "").strip()
        if api_key:
            headers["Authorization"] = "Bearer " + api_key
        cfg["external_http"] = {"transport": "streamable_http", "url": http_url, "headers": headers}
    return cfg


_HOST: Optional[McpHost] = None
_HOST_LOCK = threading.Lock()


def get_mcp_host() -> McpHost:
    global _HOST
    with _HOST_LOCK:
        if _HOST is None:
            _HOST = McpHost()
        return _HOST
