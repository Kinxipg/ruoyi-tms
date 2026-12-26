"""把 schemas_data/*.yaml 发布成 tms_form_schema 里的一个新版本（幂等：内容没变就跳过）。

管理端「表单配置」页发布走的是 Java 接口；这个脚本是给开发和演示用的便捷通道：
改完 YAML 后执行 `python tools/publish_schema.py order shipment`，
侧车下一轮轮询（最迟 30s）就会读到新版本，不必重启。

约定：
- 同一 form_key 只保留一行 online，其余历史版本置 offline（管理端也是这个语义）；
- version = 该 form_key 当前最大版本 + 1；
- yaml_content 直接存文件原文（UTF-8），title 取 YAML 的 title。
"""

import io
import sys

import yaml
import pymysql

sys.path.insert(0, ".")
from app.settings import get_settings  # noqa: E402


def publish(form_key: str, settings=None) -> str:
    settings = settings or get_settings()
    path = "schemas_data/%s.yaml" % form_key
    content = io.open(path, encoding="utf-8").read()
    doc = yaml.safe_load(content)
    title = doc.get("title") or form_key

    conn = pymysql.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password,
        database=settings.db_name,
        charset="utf8mb4",
        connect_timeout=settings.db_connect_timeout,
    )
    try:
        with conn.cursor() as cur:
            table = settings.db_schema_table
            cur.execute(
                "select schema_id, version, yaml_content from %s "
                "where form_key=%%s and del_flag='0' order by version desc" % table,
                (form_key,),
            )
            rows = cur.fetchall()
            latest = rows[0] if rows else None
            if latest and (latest[2] or "").strip() == content.strip():
                return "%s 内容未变（v%s），跳过" % (form_key, latest[1])
            version = (latest[1] or 0) + 1 if latest else 1
            cur.execute(
                "update %s set status='offline' where form_key=%%s and del_flag='0'" % table,
                (form_key,),
            )
            cur.execute(
                "insert into %s (form_key, form_title, version, status, gray_ratio, yaml_content, "
                "remark, online_time, create_by, create_time) "
                "values (%%s, %%s, %%s, 'online', 0, %%s, 'tools/publish_schema.py', now(), 'admin', now())" % table,
                (form_key, title, version, content),
            )
        conn.commit()
    finally:
        conn.close()
    return "%s 已发布 v%s（%s）" % (form_key, version, title)


if __name__ == "__main__":
    keys = sys.argv[1:]
    if not keys:
        print("用法：python tools/publish_schema.py <formKey> [formKey ...]")
        raise SystemExit(1)
    for key in keys:
        print(publish(key))
