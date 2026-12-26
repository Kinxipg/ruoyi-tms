"""把 assistant-service/schemas_data/*.yaml 生成为 SQL 种子（sql/tms_form_schema_seed.sql）。

背景：阶段二 v2 P0 起，表单 Schema 的权威来源是数据库 tms_form_schema；仓库里的 YAML 只作为
「离线兜底 + 出厂默认」。为了保证「全新库导入即可演示」，本脚本把当前 YAML 转成 INSERT 种子，
由 scripts/init-db.ps1 在 DDL 之后导入。

用法：
    python tools/gen_schema_seed.py                 # 生成/覆盖 sql/tms_form_schema_seed.sql
    python tools/gen_schema_seed.py --check         # 只校验种子与 YAML 是否一致（CI 用，不一致返回 1）
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from typing import Any, Dict, List

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_DIR = os.path.join(ROOT, "assistant-service", "schemas_data")
OUT_PATH = os.path.join(ROOT, "sql", "tms_form_schema_seed.sql")

HEADER = """-- ----------------------------------------------------------------------------
-- 若依 TMS：表单 Schema 出厂种子（由 tools/gen_schema_seed.py 自动生成，请勿手改）
--
-- 作用：把仓库里的 schemas_data/*.yaml 镜像成「数据库在线版本 v1」，
--       使侧车 registry 的「DB 优先、YAML 兜底」在全新库上开箱即用。
-- 生成时间基线：{digest}
-- 重新生成：python tools/gen_schema_seed.py
-- ----------------------------------------------------------------------------

SET NAMES utf8mb4;

DELETE FROM tms_form_schema WHERE form_key IN ({keys}) AND create_by = 'bootstrap';

"""


def _escape(text: str) -> str:
    """MySQL 单引号转义（反斜杠也要转，避免 \\n 之类被当成转义序列）。"""
    return (
        text.replace("\\", "\\\\")
        .replace("'", "''")
        .replace("\r\n", "\n")
    )


def load_schemas() -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for name in sorted(os.listdir(SCHEMA_DIR)):
        if not name.endswith((".yaml", ".yml")):
            continue
        path = os.path.join(SCHEMA_DIR, name)
        with open(path, "r", encoding="utf-8") as handle:
            content = handle.read()
        raw = yaml.safe_load(content) or {}
        form_key = str(raw.get("formKey") or raw.get("form_key") or "").strip()
        if not form_key:
            raise SystemExit("YAML 缺少 formKey：%s" % path)
        items.append(
            {
                "form_key": form_key,
                "title": str(raw.get("title") or form_key),
                "yaml": content if content.endswith("\n") else content + "\n",
                "file": name,
                "digest": hashlib.sha256(content.encode("utf-8")).hexdigest()[:12],
            }
        )
    return items


def render(items: List[Dict[str, Any]]) -> str:
    digest = ",".join("%s@%s" % (item["form_key"], item["digest"]) for item in items)
    keys = ",".join("'%s'" % item["form_key"] for item in items)
    body = [HEADER.format(digest=digest, keys=keys)]
    for item in items:
        body.append(
            "INSERT INTO tms_form_schema\n"
            "  (form_key, form_title, version, status, gray_ratio, yaml_content, remark, online_time, create_by)\n"
            "VALUES\n"
            "  ('%s', '%s', 1, 'online', 0, '%s', '出厂种子（镜像 schemas_data/%s）', NOW(), 'bootstrap');\n\n"
            % (
                _escape(item["form_key"]),
                _escape(item["title"]),
                _escape(item["yaml"]),
                _escape(item["file"]),
            )
        )
    return "".join(body)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="只校验，不写文件")
    args = parser.parse_args()

    items = load_schemas()
    sql = render(items)

    if args.check:
        if not os.path.exists(OUT_PATH):
            print("种���文件不存在：%s" % OUT_PATH)
            return 1
        with open(OUT_PATH, "r", encoding="utf-8") as handle:
            current = handle.read()
        if current != sql:
            print("种子与 schemas_data/ 不一致，请重新生成：python tools/gen_schema_seed.py")
            return 1
        print("种子与 schemas_data/ 一致（%d 个表单）" % len(items))
        return 0

    with open(OUT_PATH, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(sql)
    print("已生成 %s（%d 个表单：%s）" % (OUT_PATH, len(items), ", ".join(i["form_key"] for i in items)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
