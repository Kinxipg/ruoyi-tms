"""schema 指纹与评测基线的守卫测试（对应 docs/agent-feature-research.md §2.2 第 4 条：漂移）。

验的是：
  1. 同一份 schema 两次算出的指纹一样（可复现，进 git 不会天天抖动）；
  2. 改了字段定义指纹就变（标签/必填/枚举/顺序任一变化都要能被发现）；
  3. version/status/source 不参与指纹（这三项跟部署环境走，参与就会"换台机器结论就变"）；
  4. 仓库里的基线就是当前这版 schema 的基线 —— 改了 YAML/DB 字段却没重跑
     `python tools/eval_gate.py --update-baseline`，`pytest` 会直接红。
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (ROOT,):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.services.registry import Schema, SchemaField  # noqa: E402
from app.services.schema_fp import fingerprint, form_digests  # noqa: E402

BASELINE = os.path.join(ROOT, "evals", "schema-baseline.json")


class _StubRegistry:
    def __init__(self, schemas):
        self._schemas = schemas

    def all_schemas(self, user_key=None):  # noqa: ARG002 - 对齐真实签名
        return list(self._schemas)


def _demo(required: bool = False, label: str = "姓名") -> Schema:
    return Schema(
        form_key="demo",
        title="演示表单",
        fields=[SchemaField(prop="name", label=label, required=required)],
    )


def test_fingerprint_is_stable():
    first = fingerprint()
    second = fingerprint()
    assert first == second
    assert len(first["digest"]) == 12
    assert {"driver", "vehicle", "order"} <= set(first["forms"])


def test_fingerprint_changes_when_field_definition_changes():
    base = fingerprint(_StubRegistry([_demo()]))["digest"]
    assert fingerprint(_StubRegistry([_demo(required=True)]))["digest"] != base
    assert fingerprint(_StubRegistry([_demo(label="司机姓名")]))["digest"] != base


def test_version_status_source_are_ignored():
    plain = _demo()
    versioned = Schema(
        form_key="demo", title="演示表单", version=7, status="online", source="db",
        fields=[SchemaField(prop="name", label="姓名")],
    )
    assert fingerprint(_StubRegistry([plain])) == fingerprint(_StubRegistry([versioned]))


def test_form_digests_are_sorted_and_short():
    forms = form_digests()
    assert list(forms) == sorted(forms)
    assert all(len(value) == 12 for value in forms.values())


def test_baseline_exists_and_matches_current_schema():
    assert os.path.exists(BASELINE), "缺 schema 基线：先跑 python tools/eval_gate.py --update-baseline"
    with open(BASELINE, encoding="utf-8") as fh:
        baseline = json.load(fh)
    current = fingerprint()
    assert baseline["digest"] == current["digest"], (
        "schema 已变更（基线 %s ≠ 当前 %s）——确认字段改动是对的后，跑 "
        "python tools/eval_gate.py --update-baseline 重建基线" % (baseline["digest"], current["digest"])
    )
    assert baseline["forms"] == current["forms"]
    assert baseline.get("verifiedAt"), "基线缺少验证时间，无法判断是否过期"
