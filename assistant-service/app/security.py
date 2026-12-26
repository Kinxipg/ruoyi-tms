"""内部鉴权：只认 Java 网关注入的 X-Assistant-Key（前端永远拿不到密钥）。

单独成模块的理由：`app.main` 与 `app.api.chat` 都要用它，放在 main 里会形成
`main → chat → main` 的循环导入。
"""

import hmac

from fastapi import Header, HTTPException

from .settings import get_settings


def _safe_key_compare(provided: str, expected: str) -> bool:
    """常量时间比较内部密钥。

    用 bytes 比较：`hmac.compare_digest` 对 str 只接受 ASCII，中文密钥会抛 TypeError；
    长度不同时它也只会安全返回 False，不会按前缀提前退出（这正是要的时序安全语义）。
    """
    try:
        return hmac.compare_digest(
            (provided or "").encode("utf-8", "ignore"),
            (expected or "").encode("utf-8", "ignore"),
        )
    except Exception:  # pragma: no cover - 编码异常一律按不匹配处理
        return False


def require_internal_key(
    x_assistant_key: str = Header(default="", alias="X-Assistant-Key"),
) -> None:
    settings = get_settings()
    if not _safe_key_compare(x_assistant_key, settings.internal_key):
        raise HTTPException(status_code=401, detail="内部调用密钥无效")
