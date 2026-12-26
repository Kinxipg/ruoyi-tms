# -*- coding: utf-8 -*-
"""幂等执行 stage2_full_migration.sql + 事务发布 order v2 与演示非内置表单 warehouse Schema。

用法（清 PYTHONNOUSERSITE/PYTHONPATH 后）：
    python tools/apply_full_migration.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parents[1]

DEMO_WAREHOUSE_YAML = """formKey: warehouse
title: 仓库档案
routePath: /tms/dynamic-form?formKey=warehouse
keywords:
  - 仓库
  - 库房
  - 仓储
fields:
  - prop: warehouseCode
    label: 仓库编码
    type: text
    required: true
    aliases: [whCode]
    hint: 唯一仓库编码，如 WH-SH-01
  - prop: warehouseName
    label: 仓库名称
    type: text
    required: true
    aliases: [whName]
    hint: 仓库中文名称
  - prop: province
    label: 所在省
    type: datasource
    provider: region:province
    required: true
  - prop: city
    label: 所在市
    type: datasource
    provider: region:city
    parent: province
    required: true
  - prop: district
    label: 所在区/县
    type: datasource
    provider: region:district
    parent: city
  - prop: address
    label: 详细地址
    type: textarea
    required: true
  - prop: managerName
    label: 负责人
    type: text
  - prop: managerPhone
    label: 负责人电话
    type: phone
    required: true
  - prop: attachmentUrl
    label: 仓库照片/资料附件
    type: attachment
    extractTo: remark
    hint: 上传资料图片后回填附件地址，识别文字写入备注
  - prop: status
    label: 启用状态
    type: select
    enum: [启用, 停用]
    defaultValue: 启用
  - prop: remark
    label: 备注
    type: textarea
"""


def split_sql_statements(text: str) -> list[str]:
    """去掉 DELIMITER $$ 存储过程块，按语句分割（单独在 pymysql 中执行）。"""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    stmts: list[str] = []
    lines = text.splitlines()
    buf = []
    delimiter = ";"
    for line in lines:
        stripped = line.strip()
        if stripped.upper().startswith("DELIMITER "):
            delimiter = stripped.split()[1]
            continue
        if stripped.startswith("--"):
            continue
        buf.append(line)
        joined = "\n".join(buf).strip()
        if joined.endswith(delimiter):
            stmt = joined[: -len(delimiter)].strip()
            if stmt:
                stmts.append(stmt)
            buf = []
    if buf:
        joined = "\n".join(buf).strip()
        if joined:
            stmts.append(joined)
    return stmts


def main() -> None:
    sql_path = ROOT / "sql" / "stage2_full_migration.sql"
    stmts = split_sql_statements(sql_path.read_text(encoding="utf-8"))
    conn = pymysql.connect(host="127.0.0.1", port=3307, user="root", password="123456", database="ry-vue", charset="utf8mb4", autocommit=False)
    try:
        cur = conn.cursor()
        ok_count = 0
        for st in stmts:
            if st.upper().startswith("USE "):
                continue
            if st.startswith("INSERT INTO tms_form_schema"):
                # 由下面参数化事务处理
                continue
            cur.execute(st)
            ok_count += 1
        conn.commit()
        print(f"SQL 迁移执行成功（{ok_count} 条幂等语句）")

        # 发布 order 最新 YAML 为 online v2
        order_yaml = (ROOT / "assistant-service" / "schemas_data" / "order.yaml").read_text(encoding="utf-8")
        cur.execute("SELECT schema_id, version, yaml_content FROM tms_form_schema WHERE form_key='order' AND status='online' AND del_flag='0'")
        online_rows = cur.fetchall()
        if not online_rows or any("rawAddress" not in r[2] for r in online_rows):
            cur.execute("SELECT COALESCE(MAX(version), 0) FROM tms_form_schema WHERE form_key='order'")
            next_ver = int(cur.fetchone()[0]) + 1
            cur.execute("UPDATE tms_form_schema SET status='offline', update_by='migration', update_time=NOW() WHERE form_key='order' AND status='online'")
            cur.execute(
                "INSERT INTO tms_form_schema (form_key, form_title, version, status, gray_ratio, yaml_content, remark, online_time, create_by, create_time, del_flag) "
                "VALUES ('order','订单信息',%s,'online',0,%s,'v2: rawAddress/recvAddress/costDept/package/unit schema 发布',NOW(),'migration',NOW(),'0')",
                (next_ver, order_yaml),
            )
            print(f"order Schema 已发布 v{next_ver} online，旧 online 置 offline 快照保留")
        else:
            print("order Schema online 已含 rawAddress，无需重复发布")

        # 发布演示非内置表单 warehouse Schema（仅写 DB，不动本地 schemas_data 基线）
        cur.execute("SELECT schema_id, yaml_content FROM tms_form_schema WHERE form_key='warehouse' AND status='online' AND del_flag='0'")
        wh = cur.fetchone()
        if not wh or "extractTo" not in (wh[1] or ""):
            cur.execute("SELECT COALESCE(MAX(version), 0) FROM tms_form_schema WHERE form_key='warehouse'")
            wh_ver = int(cur.fetchone()[0]) + 1
            cur.execute("UPDATE tms_form_schema SET status='offline', update_by='migration', update_time=NOW() WHERE form_key='warehouse' AND status='online'")
            cur.execute(
                "INSERT INTO tms_form_schema (form_key, form_title, version, status, gray_ratio, yaml_content, remark, online_time, create_by, create_time, del_flag) "
                "VALUES ('warehouse','仓库档案',%s,'online',0,%s,'非内置表单零代码接入演示 Schema',NOW(),'migration',NOW(),'0')",
                (wh_ver, DEMO_WAREHOUSE_YAML),
            )
            print(f"warehouse 演示非内置 Schema 已发布 online（version={wh_ver}）")
        conn.commit()

        # 验证汇总
        cur.execute("SELECT form_key, version, status, del_flag FROM tms_form_schema ORDER BY form_key, version")
        print("SCHEMA VERSIONS:", cur.fetchall())
        cur.execute("SELECT COUNT(*) FROM sys_role_menu WHERE role_id=100")
        print("ROLE 100 MENU COUNT:", cur.fetchone()[0])
        cur.execute("SELECT dict_type, dict_label, dict_value FROM sys_dict_data WHERE dict_type IN ('tms_carry_unit','tms_package_type') ORDER BY dict_type, dict_sort")
        print("DICTS:", cur.fetchall())
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
