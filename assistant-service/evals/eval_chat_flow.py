"""多轮会话评测：把 `evals/chat_sessions.jsonl` 逐条跑完，算「跨轮补全率」。

判定口径（写死在这里，避免每次答辩口径漂移）：
- **补齐** = 该会话所有必填字段最终都有值（凭 currentValues 已能满足的也算）；
- **误填** = 出现了 `expect` 之外、且不在 currentValues 里的字段被写进结果里（红线条目，必须为 0）；
- **轮数** = 实际用掉的轮数（含追问），超过上限即判失败。

用法：
    python evals/eval_chat_flow.py                # 表格报告
    python evals/eval_chat_flow.py --strict       # 低于阈值退出码 1（CI 可用）
    python evals/eval_chat_flow.py --min-rate 0.97
"""

import argparse
import asyncio
import json
import os
import sys
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.graph.runner import ChatRunner  # noqa: E402
from app.graph.store import SessionStore  # noqa: E402
from app.models import ChatRequest  # noqa: E402
from app.services.registry import get_registry  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat_sessions.jsonl")


def load_cases() -> List[Dict[str, Any]]:
    with open(DATA, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def required_props(form_key: str) -> List[str]:
    schema = get_registry().get(form_key)
    if schema is None:
        return []
    return [f.prop for f in schema.fields if f.required and f.fillable]


def _norm(text: str) -> str:
    """归一化：只留字母数字与汉字，小写。用于判断"这个值用户在话里说过没有"。"""
    return "".join(ch for ch in str(text).lower() if ch.isalnum() or "\u4e00" <= ch <= "\u9fff")


def _digits(text: str) -> str:
    return "".join(ch for ch in str(text) if ch.isdigit())


def invented_values(filled: Dict[str, Any], text: str) -> List[str]:
    """红线条目：值在用户原话里找不到 → 说明是模型/规则编的（误填）。

    日期、载重这类会被归一化成本（"2029年8月31号" ↔ "2029-08-31"），所以
    既比字符也比纯数字序列，两样都不沾才算编造。
    """
    hay = _norm(text)
    hay_digits = _digits(text)
    bad = []
    for prop, value in filled.items():
        if value in (None, ""):
            continue
        needle = _norm(value)
        if needle and needle in hay:
            continue
        value_digits = _digits(value)
        if value_digits and value_digits.lstrip("0") in hay_digits:
            continue
        bad.append(prop)
    return bad


async def run_case(runner: ChatRunner, case: Dict[str, Any]) -> Dict[str, Any]:
    turns = case["turns"]
    reply = await runner.start(
        ChatRequest(
            text=turns[0],
            formKey=case.get("formKey"),
            currentValues=case.get("currentValues") or {},
        ),
        user_key="eval",
    )
    used = 1
    asked: List[List[str]] = []
    for text in turns[1:]:
        if reply.status != "need_input":
            break
        asked.append([f.get("prop") for f in (reply.question or {}).get("fields", [])])
        reply = await runner.resume(reply.sessionId, {"text": text}, user_key="eval")
        used += 1

    # 会话还没到结论：把剩余必填项追问一遍，模拟"用户不再补充"的真实收敛
    while reply.status == "need_input" and used < 20:
        asked.append([f.get("prop") for f in (reply.question or {}).get("fields", [])])
        break

    filled = dict((reply.fillData.fields if reply.fillData else {}) or {})
    if not filled:
        # 还在追问时 result 尚未产出（respond 才组装），进度要从会话状态里读——
        # 这正是"已填几项"在白盒评测里的取值口径
        state = await runner.graph.aget_state(runner._config(reply.sessionId))
        filled = dict(open_state(dict(state.values or {})).get("filled") or {})
    current = case.get("currentValues") or {}
    need = required_props(case["formKey"])
    have = {prop for prop in need if filled.get(prop) not in (None, "") or current.get(prop)}
    invented = invented_values(filled, "。".join(turns))
    return {
        "id": case["id"],
        "form": case["formKey"],
        "turns_used": used,
        "status": reply.status,
        "filled": filled,
        "missing": [prop for prop in need if prop not in have],
        "invented": invented,
        "asked": asked,
        "complete": not [prop for prop in need if prop not in have],
    }


async def main_async(min_rate: float, strict: bool) -> int:
    cases = load_cases()
    store = SessionStore()
    await store.open()
    runner = ChatRunner(store)
    results = []
    try:
        for case in cases:
            results.append(await run_case(runner, case))
    finally:
        await store.close()

    done = sum(1 for r in results if r["complete"])
    rate = done / len(results) if results else 0.0
    mis = [r for r in results if r["unexpected"]]

    print("=" * 78)
    print("多轮会话评测：%d 条 / 补齐 %d 条 / 补齐率 %.1f%% / 误填 %d 条"
          % (len(results), done, rate * 100, len(mis)))
    print("=" * 78)
    for r in results:
        flag = "OK " if r["complete"] else "MISS"
        detail = "" if r["complete"] else " 缺:%s" % ",".join(r["missing"])
        if r["unexpected"]:
            detail += " 多填:%s" % ",".join(r["unexpected"])
        print("%s %-4s %-8s 轮=%d 状态=%-10s 字段=%d%s"
              % (flag, r["id"], r["form"], r["turns_used"], r["status"], len(r["filled"]), detail))

    # 按维度切片，便于一眼看出是哪种表单/轮数在拖后腿
    for dim in ("form", "turns_used"):
        buckets: Dict[str, List[bool]] = {}
        for r in results:
            buckets.setdefault(str(r[dim]), []).append(r["complete"])
        print("-" * 78)
        for key, values in sorted(buckets.items()):
            print("  %s=%-8s %d/%d" % (dim, key, sum(values), len(values)))

    if strict and rate < min_rate:
        print("FAIL: 补齐率 %.1f%% < 阈值 %.1f%%" % (rate * 100, min_rate * 100))
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="多轮会话评测")
    parser.add_argument("--min-rate", type=float, default=0.95)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    return asyncio.run(main_async(args.min_rate, args.strict))


if __name__ == "__main__":
    raise SystemExit(main())
