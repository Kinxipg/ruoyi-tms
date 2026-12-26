"""验收脚本：**杀掉进程再重启**，会话还能接着聊（M1 验收第 ② 条）。

为什么必须真杀进程：单元测试用同一个进程里的 checkpointer，测不出"状态到底有没有
真的落到数据库"。真实故障是「侧车重启（发版/崩溃）→ 用户刷新页面 → 会话还在吗」，
只有起两个独立进程、中间 terminate 掉第一个，才算验过。

跑法（Windows / Linux 都行，SQLite 后端，不依赖数据库）：
    python scripts/verify_restart_resume.py
退出码 0 = 通过；非 0 = 第几步挂了（日志会指明）。
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = int(os.getenv("VERIFY_PORT", "8171"))
BASE = "http://127.0.0.1:%d" % PORT
KEY = os.getenv("ASSISTANT_INTERNAL_KEY", "dev-internal-key")

VALID_ID = "11010519491231002X"
LICENSE_NO = "D370200123456"


def _headers() -> dict:
    return {"Content-Type": "application/json", "X-Assistant-Key": KEY}


def _post(path: str, payload: dict, timeout: float = 20.0) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, headers=_headers(), method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _wait_health(deadline: float = 30.0) -> dict:
    end = time.time() + deadline
    last = ""
    while time.time() < end:
        try:
            req = urllib.request.Request(BASE + "/health", headers=_headers())
            with urllib.request.urlopen(req, timeout=2) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, ConnectionError, socket.timeout, OSError) as exc:
            last = str(exc)
            time.sleep(0.4)
    raise SystemExit("侧车没起来：%s" % last)


def _start(state_dir: str) -> subprocess.Popen:
    env = dict(os.environ)
    env.update(
        {
            "ASSISTANT_PORT": str(PORT),
            "ASSISTANT_STATE_BACKEND": "sqlite",
            "ASSISTANT_STATE_SQLITE_PATH": os.path.join(state_dir, "session.sqlite"),
            "ASSISTANT_DB_ENABLED": "0",
            "ASSISTANT_MOCK": "1",
            "ASSISTANT_SESSION_KEY": "verify-restart-key",
            "PYTHONIOENCODING": "utf-8",
        }
    )
    log = open(os.path.join(state_dir, "server.log"), "a", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "scripts" / "run-assistant.py"), "--port", str(PORT)],
        cwd=str(ROOT),
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    return proc


def _stop(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:  # pragma: no cover
        proc.kill()
        proc.wait(timeout=10)


def main() -> int:
    state_dir = tempfile.mkdtemp(prefix="assistant-restart-")
    proc = None
    try:
        # ---- 第一个进程：起会话，只说到一半 ----
        proc = _start(state_dir)
        health = _wait_health()
        print("[1] 侧车就绪：backend=%s effective=%s" % (health.get("stateBackend"), health.get("stateBackendEffective")))

        first = _post(
            "/api/v1/assistant/chat",
            {"text": "张伟，手机 13800138000", "formKey": "driver", "currentValues": {"carrierId": "1001"}},
        )
        sid = first.get("sessionId")
        assert first.get("status") == "need_input", first
        assert sid, first
        print("[2] 会话已建立：%s 轮=%s 还在追问：%s" % (sid, first.get("turn"), first.get("question", {}).get("question")))

        # ---- 真杀进程（TERMINATE，不是优雅关闭）----
        _stop(proc)
        proc = None
        print("[3] 侧车进程已终止（模拟发版重启/崩溃）")

        # ---- 第二个进程：同一个库，接着聊 ----
        proc = _start(state_dir)
        _wait_health()
        print("[4] 侧车已重启（新进程）")

        second = _post(
            "/api/v1/assistant/chat/%s/resume" % sid,
            {
                "answer": {
                    "text": "身份证 %s，驾驶证号 %s，准驾车型 C1，有效期 2029-08-31" % (VALID_ID, LICENSE_NO)
                }
            },
        )
        fields = (second.get("fillData") or {}).get("fields") or {}
        assert second.get("status") == "done", second
        # 关键：第一轮（被杀之前）抽到的姓名/手机也必须还在，说明状态真的落库了
        assert fields.get("driverName") == "张伟", fields
        assert fields.get("phone") == "13800138000", fields
        assert fields.get("idCard") == VALID_ID, fields
        print("[5] 跨进程 resume 成功：status=%s 字段=%s" % (second.get("status"), list(fields)))

        # ---- 再确认一次：磁盘上没有明文身份证 ----
        blob = b""
        for suffix in ("", "-wal", "-shm"):
            path = os.path.join(state_dir, "session.sqlite" + suffix)
            if os.path.exists(path):
                with open(path, "rb") as fh:
                    blob += fh.read()
        assert VALID_ID.encode() not in blob, "磁盘上出现明文身份证号"
        print("[6] 落盘检查：SQLite 文件里没有明文身份证号（AES-GCM 生效）")

        print("PASS 杀进程后 resume 恢复：全部通过")
        return 0
    finally:
        if proc is not None:
            _stop(proc)
        shutil.rmtree(state_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
