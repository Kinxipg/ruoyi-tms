"""Schema 指纹：把「这次评测跑的是哪一版字段定义」钉下来。

## 为什么要这个

评分标准要求「schema 驱动多表单」，我们的 schema 还支持 DB 版本化 + 灰度。能力越强，
风险越大：**改了字段定义（改标签、加必填、改枚举、改顺序），用例却没有跟着变，
指标会悄悄掉**，而且没人会重跑评测——Extend 把这种现象叫"模板方案的静默失败"。

所以评测门禁除了看指标，还要看"我评的是不是当前这版 schema"：
`schema_fp.fingerprint()` 给每张表单算一个短哈希，评测脚本把它写进基线；
下一次 `eval_gate.py --strict` 若发现当前 schema 与基线不一致，直接 FAIL，
提示"schema 变更后未重新验证"。

## 算哪些内容

只算**影响抽取与校验的字段定义**（formKey/title/routePath/keywords/fields 的标签/类型/必填/
枚举/提示/是否可填）。刻意**不算** version/status/source：这三项跟部署环境有关（本机 DB 可能没有
那张表、灰度比例也不同），进哈希会让同一份代码在不同机器上得出不同结论。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Optional

from .registry import SchemaRegistry, get_registry

# 与部署环境相关、不应参与指纹的字段
_VOLATILE_KEYS = ("version", "status", "source")


def _canonical(schema: Any) -> str:
    view = {key: value for key, value in schema.as_view().items() if key not in _VOLATILE_KEYS}
    return json.dumps(view, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def form_digests(registry: Optional[SchemaRegistry] = None) -> Dict[str, str]:
    """{formKey: 12 位十六进制摘要}，按 formKey 排序。"""
    reg = registry or get_registry()
    return {
        schema.form_key: hashlib.sha256(_canonical(schema).encode("utf-8")).hexdigest()[:12]
        for schema in sorted(reg.all_schemas(), key=lambda item: item.form_key)
    }


def fingerprint(registry: Optional[SchemaRegistry] = None) -> Dict[str, Any]:
    """整份 schema 集合的指纹：{digest, forms}。"""
    forms = form_digests(registry)
    payload = json.dumps(forms, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "digest": hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12],
        "forms": forms,
    }
