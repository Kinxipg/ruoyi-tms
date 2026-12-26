"""用例执行器：pytest 与 tools/eval_report.py 共用同一套「跑法 + 判定」。

设计要点
--------
* 一份 cases.json 同时驱动 pytest 回归与验收报告，避免两套期望漂移；
* LLM 一律**本地替身**（monkeypatch `LlmExtractor.extract`），任何用例都不联网；
* 用例可以通过 `mock` 字段声明三种 LLM 状态：off（未配置）/ raise（已配置但异常）/ ok（正常返回，
  返回值由用例自己给出），从而覆盖降级链路；
* 期望项统一在 `check()` 里判定，失败项返回中文原因（期望 vs 实际），供报告直接贴进答辩材料。
"""

import json
import os
import re
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.models import FillRequest, RawField  # noqa: E402
from app.services import audit  # noqa: E402
from app.services.fill_service import fill_form  # noqa: E402
from app.services.llm import LlmExtractor  # noqa: E402
from app.settings import get_settings  # noqa: E402

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
CASES_PATH = os.path.join(TESTS_DIR, "cases.json")
EXTRA_CASES_PATH = os.path.join(TESTS_DIR, "cases_extra.json")
COVERAGE_PATH = os.path.join(TESTS_DIR, "coverage.json")

MASK_ID_CARD_RE = re.compile(r"^\d{4}\*+\d{4}$")
MASK_PHONE_RE = re.compile(r"^\d{3}\*{4}\d{4}$")
RAW_ID_CARD_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
RAW_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")


# --------------------------------------------------------------------------- #
# 数据加载
# --------------------------------------------------------------------------- #
def _load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def load_cases() -> List[Dict[str, Any]]:
    """读取 cases.json（主用例集）+ cases_extra.json（可选的补充用例集）。"""
    cases = list(_load_json(CASES_PATH))
    if os.path.exists(EXTRA_CASES_PATH):
        cases.extend(_load_json(EXTRA_CASES_PATH))
    return cases


def load_coverage() -> List[Dict[str, Any]]:
    return list(_load_json(COVERAGE_PATH))


# --------------------------------------------------------------------------- #
# LLM 替身：绝不联网
# --------------------------------------------------------------------------- #
@contextmanager
def llm_stub(mock: Optional[Dict[str, Any]] = None):
    """按用例声明临时替换 LLM 客户端与配置，退出时完整还原。"""
    settings = get_settings()
    saved_settings = (settings.force_offline, settings.llm_api_key)
    saved_extract = LlmExtractor.__dict__["extract"]

    mode = (mock or {}).get("llm", "off")
    try:
        if mode == "off":
            settings.force_offline = True
            settings.llm_api_key = ""
        elif mode in ("raise", "ok"):
            # 模拟「已配置 API Key」的真实生产形态
            settings.force_offline = False
            settings.llm_api_key = "unit-test-key-not-real"
            if mode == "raise":
                def _raise(self, text, schema):
                    raise RuntimeError("模拟 LLM 服务不可用（测试替身）")

                LlmExtractor.extract = _raise
            else:
                payload = (mock or {}).get("return") or {}

                def _ok(self, text, schema):
                    return {prop: RawField(**spec) for prop, spec in payload.items()}

                LlmExtractor.extract = _ok
        else:
            raise ValueError("未知的 mock.llm 取值：%r" % (mode,))
        yield
    finally:
        LlmExtractor.extract = saved_extract
        settings.force_offline, settings.llm_api_key = saved_settings


# --------------------------------------------------------------------------- #
# 单条用例执行
# --------------------------------------------------------------------------- #
@dataclass
class Outcome:
    case: Dict[str, Any]
    data: Any = None
    ok: bool = False
    failures: List[str] = field(default_factory=list)
    duration_ms: float = 0.0
    audit_record: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

    @property
    def case_id(self) -> str:
        return self.case["id"]


def _build_request(case: Dict[str, Any]) -> FillRequest:
    return FillRequest(
        formKey=case.get("formKey"),
        text=case["text"],
        currentValues=case.get("currentValues") or {},
        requestId=case.get("requestId"),
    )


def _snapshot(data: Any) -> Dict[str, Any]:
    """幂等比对用的稳定快照（刻意排除 elapsedMs 这类环境相关量）。"""
    return {
        "fields": dict(data.fields),
        "engine": data.engine,
        "ambiguous": data.ambiguous,
        "rejected": [(i.field, i.value, i.reason) for i in data.rejected],
        "missing": [i.field for i in data.missing],
        "lowConfidence": [(i.field, i.value) for i in data.lowConfidence],
        "skipped": [(i.field, i.value) for i in data.skipped],
    }


def run_case(case: Dict[str, Any]) -> Outcome:
    """跑一条用例并判定期望；任何异常都被收敛为「用例失败」而不是炸掉调用方。"""
    outcome = Outcome(case=case)
    expect = case.get("expect") or {}
    started = time.perf_counter()
    try:
        with llm_stub(case.get("mock")):
            data = fill_form(_build_request(case), user="eval")
            audit_record = dict(audit.recent(1)[-1]) if audit.recent(1) else {}
            second = _snapshot(fill_form(_build_request(case), user="eval")) if expect.get("idempotent") else None
        outcome.data = data
        outcome.audit_record = audit_record
        outcome.failures = check(case, data, audit_record, second)
    except Exception as exc:  # noqa: BLE001 - 用例不允许把异常漏给报告
        outcome.error = "%s: %s" % (exc.__class__.__name__, exc)
        outcome.failures = ["执行异常（接口不应抛错）：%s" % outcome.error]
    outcome.duration_ms = (time.perf_counter() - started) * 1000
    outcome.ok = not outcome.failures
    return outcome


# --------------------------------------------------------------------------- #
# 期望判定
# --------------------------------------------------------------------------- #
def _labels(items) -> List[str]:
    return [item.label for item in items]


def check(  # noqa: C901 - 期望项多，扁平判定更易读
    case: Dict[str, Any],
    data: Any,
    audit_record: Optional[Dict[str, Any]] = None,
    second_snapshot: Optional[Dict[str, Any]] = None,
) -> List[str]:
    expect = case.get("expect") or {}
    fails: List[str] = []

    if "formKey" in expect and data.formKey != expect["formKey"]:
        fails.append("表单定位：期望 %r，实际 %r" % (expect["formKey"], data.formKey))

    for prop, value in (expect.get("fields") or {}).items():
        if prop not in data.fields:
            fails.append("字段 %s 未回填（期望 %r）" % (prop, value))
        elif data.fields[prop] != value:
            fails.append("字段 %s：期望 %r，实际 %r" % (prop, value, data.fields[prop]))

    for prop in expect.get("fieldsNotContains") or []:
        if prop in data.fields:
            fails.append("字段 %s 不应被回填，实际 %r" % (prop, data.fields[prop]))

    if expect.get("fieldsEmpty") and data.fields:
        fails.append("fields 应为空，实际 %r" % (data.fields,))

    if "fieldsOnly" in expect:
        want = sorted(expect["fieldsOnly"])
        got = sorted(data.fields.keys())
        if want != got:
            fails.append("回填字段集合：期望 %r，实际 %r" % (want, got))

    for key, items in (
        ("rejected", data.rejected),
        ("missing", data.missing),
        ("skipped", data.skipped),
        ("lowConfidence", data.lowConfidence),
        ("ambiguousFields", data.ambiguousFields),
    ):
        labels = _labels(items)
        for label in expect.get(key) or []:
            if label not in labels:
                fails.append("%s 缺少 %s，实际 %r" % (key, label, labels))
        if expect.get(key + "None") and labels:
            fails.append("%s 应为空，实际 %r" % (key, labels))

    for label, min_options in (expect.get("ambiguousOptions") or {}).items():
        found = [item for item in data.ambiguousFields if item.label == label]
        if not found:
            fails.append("歧义字段 %s 缺失（期望至少 %d 个候选）" % (label, min_options))
        elif len(found[0].options) < min_options:
            fails.append("歧义字段 %s 候选不足：期望 >=%d，实际 %r" % (label, min_options, found[0].options))

    if "ambiguous" in expect and data.ambiguous is not expect["ambiguous"]:
        fails.append("ambiguous 标记：期望 %r，实际 %r" % (expect["ambiguous"], data.ambiguous))

    if "candidatesAtLeast" in expect and len(data.candidates) < expect["candidatesAtLeast"]:
        fails.append("表单候选不足：期望 >=%d，实际 %d" % (expect["candidatesAtLeast"], len(data.candidates)))

    if "engine" in expect and data.engine != expect["engine"]:
        fails.append("引擎：期望 %r，实际 %r" % (expect["engine"], data.engine))

    if "enginePrefix" in expect and not str(data.engine).startswith(expect["enginePrefix"]):
        fails.append("引擎前缀：期望 %r，实际 %r" % (expect["enginePrefix"], data.engine))

    if "degraded" in expect and data.degraded is not expect["degraded"]:
        fails.append("degraded 标记：期望 %r，实际 %r" % (expect["degraded"], data.degraded))

    message = data.message or ""
    for text in expect.get("messageContains") or []:
        if text not in message:
            fails.append("提示语缺少 %r，实际 %r" % (text, message))
    for text in expect.get("messageNotContains") or []:
        if text in message:
            fails.append("提示语不应包含 %r，实际 %r" % (text, message))

    if expect.get("idempotent"):
        first = _snapshot(data)
        if second_snapshot is None:
            fails.append("幂等性未校验：未取得第二次结果")
        elif first != second_snapshot:
            diff = [key for key in first if first[key] != second_snapshot[key]]
            fails.append("幂等性破坏：两次调用不一致的项 %r" % (diff,))

    if expect.get("piiMasked"):
        fails.extend(_check_pii(case, data, audit_record or {}))

    return fails


def _check_pii(case: Dict[str, Any], data: Any, audit_record: Dict[str, Any]) -> List[str]:
    """PII 断言：问题回显必须打码，审计记录与提示语不得出现明文证件号。"""
    fails: List[str] = []
    text = case.get("text") or ""
    raw_secrets = RAW_ID_CARD_RE.findall(text) + RAW_PHONE_RE.findall(text)

    for key, items in (
        ("rejected", data.rejected),
        ("skipped", data.skipped),
        ("lowConfidence", data.lowConfidence),
    ):
        for item in items:
            if not item.value:
                continue
            prop = (item.field or "").lower()
            if "idcard" in prop or "id_card" in prop:
                if not MASK_ID_CARD_RE.match(item.value):
                    fails.append("%s.%s 未按 mask_id_card 脱敏：%r" % (key, item.field, item.value))
            if "phone" in prop or "mobile" in prop:
                if not MASK_PHONE_RE.match(item.value):
                    fails.append("%s.%s 未按 mask_phone 脱敏：%r" % (key, item.field, item.value))
            for secret in raw_secrets:
                if secret in item.value:
                    fails.append("%s.%s 回显含明文 %s" % (key, item.field, secret))

    dumped = json.dumps(audit_record, ensure_ascii=False)
    for secret in raw_secrets:
        if secret in dumped:
            fails.append("审计日志含明文 %s（只允许字段名/结论/耗时/引擎/traceId）" % secret)

    message = data.message or ""
    for secret in raw_secrets:
        if secret in message:
            fails.append("提示语含明文 %s" % secret)

    return fails


# --------------------------------------------------------------------------- #
# 便捷入口（供 test_*.py 复用）
# --------------------------------------------------------------------------- #
def run_by_id(case_id: str) -> Tuple[Dict[str, Any], Outcome]:
    for case in load_cases():
        if case["id"] == case_id:
            return case, run_case(case)
    raise KeyError("用例不存在：%s" % case_id)
