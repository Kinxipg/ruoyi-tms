"""侧车启动器（Windows 生产/演示必用）。

为什么不能用 `uvicorn app.main:app`：
- M1 的会话状态存在 Postgres（psycopg 异步），而 psycopg 异步 **不支持** Windows 默认的
  ProactorEventLoop，会直接抛 `psycopg.InterfaceError: Psycopg cannot use the
  'ProactorEventLoop' to run in async mode`；
- `asyncio.set_event_loop_policy(...)` 对 uvicorn 0.54 无效——它用
  `asyncio.run(..., loop_factory=config.get_loop_factory())` 显式建 loop，策略被绕过（已实测）。

所以这里自己建 SelectorEventLoop 再交给 uvicorn 的 serve()。
代价：SelectorEventLoop 在 Windows 上不支持 asyncio 子进程 —— 侧车因此不通过 stdio 拉 MCP 子进程，
MCP 侧走 HTTP 传输（见 M2）。sqlite/memory 后端不需要本脚本，但用同一个入口也无害。

用法：
    python scripts/run-assistant.py            # 默认 127.0.0.1:9000
    python scripts/run-assistant.py --port 9100
"""

from __future__ import annotations

import argparse
import asyncio
import os
import selectors
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _selector_loop() -> asyncio.AbstractEventLoop:
    """显式 SelectorEventLoop（默认 SelectSelector，兼容 Windows 命名管道限制）。"""
    return asyncio.SelectorEventLoop(selectors.SelectSelector())


def _apply_gateway_env() -> bool:
    """本机有 .llm-relay.json（用户网关）时，把 LLM/VLM 都指到同一个网关。

    只读 baseUrl/apiKey，不打印内容。显式设置了 ASSISTANT_LLM_API_KEY 时不覆盖。
    默认文本模型/vlm 模型复用调度工作台（agent-workbench）配置的网关模型。
    """
    # 显式配置过 ASSISTANT_LLM_API_KEY（包括显式置空串以禁用 LLM）时不覆盖
    if "ASSISTANT_LLM_API_KEY" in os.environ:
        return False
    path = ROOT.parent / ".llm-relay.json"
    if not path.exists():
        return False
    try:
        import json

        cfg = json.loads(path.read_text(encoding="utf-8-sig"))
        base = (cfg.get("baseUrl") or "").rstrip("/")
        key = cfg.get("apiKey") or ""
        if not base or not key:
            return False
        os.environ.setdefault("ASSISTANT_LLM_BASE_URL", base)
        os.environ["ASSISTANT_LLM_API_KEY"] = key
        os.environ.setdefault("ASSISTANT_LLM_MODEL", _workbench_model())
        os.environ.setdefault("ASSISTANT_VLM_MODEL", os.environ["ASSISTANT_LLM_MODEL"])
        os.environ.setdefault("ASSISTANT_OCR_PROVIDER", "vlm")
        os.environ.setdefault("ASSISTANT_LLM_TIMEOUT", "30")
        return True
    except Exception:
        return False


def _workbench_model() -> str:
    """调度工作台（agent-workbench）当前使用的网关模型，默认 cn:hy4flash。"""
    try:
        import json

        cfg = json.loads((ROOT.parent / "agent-workbench" / "config.json").read_text(encoding="utf-8-sig"))
        model = ((cfg.get("llm") or {}).get("model") or "").strip()
        if model:
            return model
    except Exception:
        pass
    return "cn:hy4flash"


async def _main(host: str, port: int, reload: bool) -> None:
    import uvicorn

    config = uvicorn.Config(
        "app.main:app",
        host=host,
        port=port,
        log_level="info",
        reload=False,  # reload 会另起子进程，Selector loop 传不过去；改代码请手动重启
    )
    server = uvicorn.Server(config)
    await server.serve()


def main() -> int:
    parser = argparse.ArgumentParser(description="TMS 表单填报助手侧车（SelectorEventLoop 启动器）")
    parser.add_argument("--host", default=os.getenv("ASSISTANT_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("ASSISTANT_PORT", "9000")))
    parser.add_argument("--reload", action="store_true", help="开发用（会重新 exec 本进程）")
    parser.add_argument("--no-gateway", action="store_true", help="不从 ../.llm-relay.json 读取网关模型配置")
    args = parser.parse_args()

    if not args.no_gateway:
        _apply_gateway_env()

    if args.reload:  # pragma: no cover - 开发便利路径
        os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "app.main:app",
                                  "--host", args.host, "--port", str(args.port), "--reload"])
        return 0

    asyncio.run(_main(args.host, args.port, args.reload), loop_factory=_selector_loop)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
