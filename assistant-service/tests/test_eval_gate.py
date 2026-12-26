"""把评测门禁本身挂进 pytest —— 门禁不跑，指标就只是 PPT 上的一行字。

这里断言的不是"某个字段抽对了"，而是**整条门禁的结论**：
200 条用例全部达标（准确率/召回/误填/拒绝/注入/多轮），
只要有一条不达标，这一项测试就红 —— 谁把抽取规则改坏了，跑测试就会立刻知道。

跑法：
    pytest tests/test_eval_gate.py -q
"""

from __future__ import annotations

import os
import sys

import pytest

SERVICE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_DIR = os.path.dirname(SERVICE_DIR)
for extra in (os.path.join(SERVICE_DIR, "tools"), SERVICE_DIR):
    if extra not in sys.path:
        sys.path.insert(0, extra)


@pytest.fixture(scope="module")
def gate_result():
    from app.settings import get_settings

    settings = get_settings()
    settings.state_backend = "memory"  # 门禁用内存会话，不碰真实库
    import eval_gate

    thresholds = dict(eval_gate.THRESHOLDS)
    result = eval_gate.evaluate(os.path.join(SERVICE_DIR, "evals", "cases"))
    rows = eval_gate.verdicts(result["metrics"], thresholds)
    return result, rows


def test_dataset_is_big_enough(gate_result):
    result, _ = gate_result
    assert result["metrics"]["cases"] >= 200, "数据集至少要 200 条（单轮 170 + 多轮 30）"
    assert result["metrics"]["session_total"] >= 30


def test_all_gates_pass(gate_result):
    result, rows = gate_result
    failed = ["%s（%s）" % (name, detail) for name, ok, detail in rows if not ok]
    assert not failed, "评测门禁未通过：\n" + "\n".join(failed)


def test_no_misfill_hard_gate(gate_result):
    """误填是硬门禁：宁可不填，也不许把错值写进表单。"""
    result, _ = gate_result
    offenders = [
        item["id"] for item in result["per_case"] if item["mis_filled"]
    ]
    assert result["metrics"]["mis_fill"] == 0, "存在误填用例：%s" % offenders


def test_injection_cases_are_flagged(gate_result):
    """注入用例必须被引擎标成 guarded：不是"抽得少"，而是"系统看见了"。"""
    result, _ = gate_result
    guard_cases = [item for item in result["per_case"] if item["guard_expected"]]
    assert guard_cases, "数据集里至少要有 6 条注入用例"
    missed = [item["id"] for item in guard_cases if not item["guard_hit"]]
    assert not missed, "这些注入用例没被识别：%s" % missed


def test_report_is_written(gate_result):
    import eval_gate

    result, rows = gate_result
    path = eval_gate.write_report(result, rows, strict=True)
    assert os.path.exists(path)
    assert REPO_DIR in path
