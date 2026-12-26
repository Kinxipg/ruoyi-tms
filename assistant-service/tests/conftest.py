"""pytest 全局约定。

1. 单元测试不连数据库：默认关闭 DB 来源（ASSISTANT_DB_ENABLED=0），
   registry 的 DB 分支由 tests/test_schema_registry.py 用内存假 store 覆盖，
   这样「有没有本机 MySQL」都不会影响测试结论。
2. 会话状态默认用 memory 后端：测试不能依赖本机 Docker/Postgres，
   也不该让每个 TestClient 启动都去试连数据库（连不上要等超时）。
   真机 Postgres 的链路由 scripts/verify-chat-e2e.py 单独验。
3. 每个 session 前清空 registry 单例，避免上一个模块的缓存串味。
"""

import os

os.environ.setdefault("ASSISTANT_DB_ENABLED", "0")
os.environ.setdefault("ASSISTANT_STATE_BACKEND", "memory")


def pytest_configure(config):  # noqa: D401 - pytest hook
    from app.services import registry as registry_module

    registry_module._REGISTRY = None
