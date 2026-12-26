"""注册表双源（DB 优先 / YAML 兜底）+ 版本 + 灰度 的单元测试。

全部使用内存假 store，不依赖本机 MySQL：
- FakeStore.signature() 模拟 tms_form_schema 的变更指纹；
- FakeStore.fetch_rows() 模拟「只取 online / gray 版本」的查询结果。

对应验收标准（阶段二 v2 P0 第 7 条）：新增 registry DB 加载用例 ≥ 6 个。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.registry import SchemaRegistry  # noqa: E402
from app.services.schema_db import SchemaRow, gray_bucket, in_gray  # noqa: E402


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
def yaml_text(form_key, title, props, keywords=None):
    lines = ["formKey: %s" % form_key, "title: %s" % title]
    lines.append("routePath: /tms/%s" % form_key)
    lines.append("keywords:")
    for kw in keywords if keywords is not None else [form_key]:
        lines.append("  - %s" % kw)
    lines.append("fields:")
    for prop in props:
        lines += [
            "  - prop: %s" % prop,
            "    label: %s" % prop.upper(),
            "    type: text",
        ]
    return "\n".join(lines) + "\n"


def row(form_key, version, status="online", gray_ratio=0, props=("name",), title=None, text=None):
    return SchemaRow(
        schema_id=version,
        form_key=form_key,
        title=title or (form_key + "表"),
        version=version,
        status=status,
        gray_ratio=gray_ratio,
        yaml_text=text if text is not None else yaml_text(form_key, title or form_key, list(props)),
        update_time="2026-12-04 12:00:00",
    )


class FakeStore:
    """内存假库：可切换行集合与指纹，并统计访问次数。"""

    describe = "fake:in-memory"

    def __init__(self, rows=()):
        self.rows = list(rows)
        self.signature_value = "sig-1"
        self.signature_calls = 0
        self.fetch_calls = 0
        self.fail_signature = False

    def signature(self):
        self.signature_calls += 1
        if self.fail_signature:
            raise RuntimeError("db down")
        return self.signature_value

    def fetch_rows(self):
        self.fetch_calls += 1
        return list(self.rows)

    # 模拟管理端发布：换内容 + 换指纹
    def publish(self, new_rows, signature=None):
        self.rows = list(new_rows)
        self.signature_value = signature or ("sig-%d" % (len(self.rows) + 100))


class Clock:
    """可控时钟，用于验证缓存轮询语义。"""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds
        return self.now


def write_yaml(directory, form_key, props, title=None):
    path = os.path.join(str(directory), form_key + ".yaml")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(yaml_text(form_key, title or form_key, list(props)))
    return path


@pytest.fixture()
def schema_dir(tmp_path):
    write_yaml(tmp_path, "driver", ["name", "phone"])
    write_yaml(tmp_path, "vehicle", ["plateNo"])
    return tmp_path


# --------------------------------------------------------------------------- #
# 1) DB 优先：同 formKey 有在线版本时覆盖 YAML
# --------------------------------------------------------------------------- #
def test_db_online_overrides_yaml(schema_dir):
    store = FakeStore([row("driver", 2, props=("name", "licenseType", "phone"))])
    registry = SchemaRegistry(str(schema_dir), store=store, poll_seconds=0)

    schema = registry.resolve("driver")
    assert schema is not None
    assert schema.source == "db"
    assert schema.version == 2
    assert schema.status == "online"
    assert [f.prop for f in schema.fields] == ["name", "licenseType", "phone"]


# --------------------------------------------------------------------------- #
# 2) YAML 兜底：库里没有该 formKey 时继续读文件
# --------------------------------------------------------------------------- #
def test_yaml_fallback_when_db_lacks_key(schema_dir):
    store = FakeStore([row("supplier", 1, props=("supplierName",))])
    registry = SchemaRegistry(str(schema_dir), store=store, poll_seconds=0)

    vehicle = registry.resolve("vehicle")
    assert vehicle is not None and vehicle.source == "yaml" and vehicle.version == 0

    supplier = registry.resolve("supplier")
    assert supplier is not None and supplier.source == "db"
    # 双源并集：文件里的两个 + 库里新增的一个
    assert registry.keys() == ["driver", "supplier", "vehicle"]


# --------------------------------------------------------------------------- #
# 3) 关闭 DB（NullSchemaStore）时行为与阶段一完全一致
# --------------------------------------------------------------------------- #
def test_db_disabled_falls_back_to_yaml(schema_dir):
    registry = SchemaRegistry(str(schema_dir), store=None, poll_seconds=0)
    assert registry.keys() == ["driver", "vehicle"]
    driver = registry.resolve("driver")
    assert driver.source == "yaml"
    assert registry.describe()["dbSchemas"] == []


# --------------------------------------------------------------------------- #
# 4) 灰度：ratio=100 全量命中，ratio=0 全量落回 online
# --------------------------------------------------------------------------- #
def test_gray_ratio_extremes(schema_dir):
    online = row("driver", 1, props=("name",))
    gray100 = row("driver", 2, status="gray", gray_ratio=100, props=("name", "licenseType"))

    store = FakeStore([online, gray100])
    registry = SchemaRegistry(str(schema_dir), store=store, poll_seconds=0)
    assert registry.resolve("driver", user_key="admin").version == 2
    assert registry.resolve("driver", user_key="carrier01").version == 2

    store.publish([online, row("driver", 2, status="gray", gray_ratio=0, props=("name", "licenseType"))])
    registry.refresh()
    assert registry.resolve("driver", user_key="admin").version == 1
    assert registry.resolve("driver", user_key="carrier01").version == 1


# --------------------------------------------------------------------------- #
# 5) 灰度：ratio=50 时按用户稳定分流，且同一用户重复调用结果不变
# --------------------------------------------------------------------------- #
def test_gray_ratio_splits_users_stably(schema_dir):
    store = FakeStore(
        [row("driver", 1), row("driver", 2, status="gray", gray_ratio=50, props=("name", "licenseType"))]
    )
    registry = SchemaRegistry(str(schema_dir), store=store, poll_seconds=0)

    hit = [u for u in ("u%d" % i for i in range(200)) if gray_bucket("driver", u) < 50][:5]
    miss = [u for u in ("u%d" % i for i in range(200)) if gray_bucket("driver", u) >= 50][:5]
    assert hit and miss, "50% 分桶应当同时存在命中与未命中用户"

    for user in hit:
        assert registry.resolve("driver", user_key=user).version == 2
        assert registry.resolve("driver", user_key=user).version == 2  # 幂等
    for user in miss:
        assert registry.resolve("driver", user_key=user).version == 1

    # 未登录（无 user_key）不吃灰度，落回 online
    assert registry.resolve("driver").version == 1


def test_in_gray_helper_boundaries():
    assert in_gray("driver", "u1", 0) is False
    assert in_gray("driver", "u1", 100) is True
    assert in_gray("driver", "", 100) is False
    bucket = gray_bucket("driver", "alice")
    assert in_gray("driver", "alice", bucket + 1) is True
    assert in_gray("driver", "alice", bucket) is False if bucket > 0 else True


# --------------------------------------------------------------------------- #
# 6) 版本 pin 优先于 online / 灰度
# --------------------------------------------------------------------------- #
def test_version_pin_wins(schema_dir):
    store = FakeStore([row("driver", 1, props=("name",)), row("driver", 3, props=("name", "licenseType"))])
    registry = SchemaRegistry(str(schema_dir), store=store, poll_seconds=0)

    assert registry.resolve("driver").version == 3            # online，取高版本
    assert registry.resolve("driver", version=1).version == 1  # 显式 pin
    assert [f.prop for f in registry.resolve("driver", version=1).fields] == ["name"]
    assert [v["version"] for v in registry.versions("driver")] == [3, 1]


# --------------------------------------------------------------------------- #
# 7) 脏数据防御：坏 YAML / formKey 不一致 / offline 版本都要被跳过
# --------------------------------------------------------------------------- #
def test_invalid_and_mismatched_rows_are_skipped(schema_dir):
    broken = row("driver", 9, text="formKey: driver\nfields: [oops\n")
    mismatched = row("driver", 8, text=yaml_text("vehicle", "vehicle", ["plateNo"]))
    offline = row("driver", 7, status="offline", props=("zzz",))
    good = row("driver", 5, props=("name", "licenseType"))

    registry = SchemaRegistry(str(schema_dir), store=FakeStore([broken, mismatched, offline, good]), poll_seconds=0)
    schema = registry.resolve("driver")
    assert schema.version == 5
    assert schema.source == "db"
    assert [f.prop for f in schema.fields] == ["name", "licenseType"]


def test_all_rows_invalid_falls_back_to_yaml(schema_dir):
    store = FakeStore([row("driver", 6, text="formKey: \n")])
    registry = SchemaRegistry(str(schema_dir), store=store, poll_seconds=0)
    schema = registry.resolve("driver")
    assert schema.source == "yaml"
    assert [f.prop for f in schema.fields] == ["name", "phone"]


# --------------------------------------------------------------------------- #
# 8) 缓存语义：轮询间隔内不发 SQL；指纹变化/强制刷新后才重载
# --------------------------------------------------------------------------- #
def test_cache_respects_poll_interval(schema_dir):
    clock = Clock()
    store = FakeStore([row("driver", 1)])
    registry = SchemaRegistry(str(schema_dir), store=store, poll_seconds=30, ttl_seconds=300, clock=clock)

    registry.reload()
    assert store.fetch_calls == 1
    first_sig_calls = store.signature_calls

    clock.advance(10)
    registry.reload()
    registry.reload()
    assert store.signature_calls == first_sig_calls, "轮询间隔内不应再访问数据库指纹"
    assert store.fetch_calls == 1

    # 管理端发布新版本：指纹变化 → 下一次轮询自动生效（不需要重启）
    store.publish([row("driver", 2, props=("name", "licenseType"))])
    clock.advance(31)
    registry.reload()
    assert store.fetch_calls == 2
    assert registry.resolve("driver").version == 2


def test_force_refresh_bypasses_poll_interval(schema_dir):
    clock = Clock()
    store = FakeStore([row("driver", 1)])
    registry = SchemaRegistry(str(schema_dir), store=store, poll_seconds=600, clock=clock)
    registry.reload()
    assert registry.resolve("driver").version == 1

    store.publish([row("driver", 2)])
    registry.refresh()  # 管理端发布后预热
    assert registry.resolve("driver").version == 2


def test_db_failure_keeps_last_good_cache(schema_dir):
    store = FakeStore([row("driver", 2)])
    clock = Clock()
    registry = SchemaRegistry(str(schema_dir), store=store, poll_seconds=0, clock=clock)
    assert registry.resolve("driver").version == 2

    store.fail_signature = True
    clock.advance(1)
    registry.reload()  # 库挂了：不抛异常，继续用上一份缓存
    assert registry.resolve("driver").version == 2
    assert registry.describe()["dbError"]


# --------------------------------------------------------------------------- #
# 9) 关键词路由使用「生效版本」的 keywords（DB 版本改词后路由跟着变）
# --------------------------------------------------------------------------- #
def test_score_text_uses_effective_version(schema_dir):
    db_yaml = yaml_text("supplier", "供应商信息", ["supplierName"], keywords=["供应商", "供货方"])
    store = FakeStore([row("supplier", 1, text=db_yaml)])
    registry = SchemaRegistry(str(schema_dir), store=store, poll_seconds=0)

    scored = registry.score_text("新增供应商 供货方")
    assert scored[0]["formKey"] == "supplier"
    assert "supplier" in registry.keys()
    # 任何用户都拿得到（无灰度时 online 对所有人生效）
    assert registry.resolve("supplier", user_key="carrier09").source == "db"


# --------------------------------------------------------------------------- #
# 10) 文件源热更新回归：stage-1 的「加 YAML 即生效」不能退化
# --------------------------------------------------------------------------- #
def test_yaml_hot_reload_still_works(schema_dir):
    registry = SchemaRegistry(str(schema_dir), store=FakeStore([]), poll_seconds=0)
    assert registry.resolve("supplier") is None

    write_yaml(schema_dir, "supplier", ["supplierName"], title="供应商信息")
    schema = registry.resolve("supplier")
    assert schema is not None and schema.source == "yaml"
    assert schema.title == "供应商信息"
