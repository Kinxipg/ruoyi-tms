#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""若依 TMS 批量造数：快速插入 10000 条测试订单（含订单明细）。

特点
----
1. 纯数据库批量插入（pymysql executemany，每批 1000 条），不走 HTTP 接口，万条数据秒级完成；
2. 可重复执行、可精确清理：所有订单 remark 以 ``BULK1W `` 开头、order_no 以 ``TMSB1W`` 开头，
   ``--clean`` 按此标记删除（先删明细再删订单）；
3. 数据自洽：dispatch_status='0'（待调度）、明细 dispatched_qty=0，符合
   “待调度 = 无配载”的业务约束，不改动任何既有演示数据；
4. 幂等保护：默认发现已有 BULK1W 数据会拒绝执行；需要重来用 ``--replace``。

用法（在项目根目录执行）
------------------------
    python tools/tms_bulk_orders.py                 # 插入 10000 条订单（默认）
    python tools/tms_bulk_orders.py --count 20000   # 自定义条数
    python tools/tms_bulk_orders.py --replace       # 先清掉旧的 BULK1W 数据再插入
    python tools/tms_bulk_orders.py --clean         # 只清理 BULK1W 数据
    python tools/tms_bulk_orders.py --dry-run       # 只打印计划，不写库

依赖：pymysql（本机 Python 3.13 已安装）。连接默认 127.0.0.1:3307 / root / ry-vue，
可用 --host --port --user --password --database 覆盖。
"""
import argparse
import datetime
import sys
import time

try:
    import pymysql
except ImportError:  # pragma: no cover
    print("缺少 pymysql，请先 pip install pymysql", file=sys.stderr)
    raise

MARK_PREFIX = "BULK1W "
ORDER_NO_PREFIX = "TMSB1W"
DEFAULT_COUNT = 10000
DEFAULT_BATCH = 1000

# (省, 市, 区, 街道/道路) —— 与演示数据的发货/收货地风格保持一致
CITIES = [
    ("浙江省", "宁波市", "北仑区", "霞浦街道临港工业区化工路"),
    ("江苏省", "南京市", "栖霞区", "尧化门街道恒达路"),
    ("山东省", "烟台市", "芝罘区", "幸福南路万华工业园"),
    ("广东省", "广州市", "黄埔区", "云埔工业区开创大道"),
    ("浙江省", "绍兴市", "上虞区", "杭州湾上虞经济技术开发区纬七路"),
    ("江苏省", "苏州市", "吴中区", "木渎镇金枫路"),
    ("上海市", "上海市", "浦东新区", "外高桥保税区富特北路"),
    ("江苏省", "无锡市", "惠山区", "堰桥街道惠山大道"),
    ("浙江省", "杭州市", "余杭区", "良渚街道通运路物流中心"),
    ("安徽省", "合肥市", "蜀山区", "经济开发区繁华大道"),
    ("湖北省", "武汉市", "洪山区", "洪山街道书城路"),
    ("福建省", "泉州市", "泉港区", "石化工业园区 2 号路"),
    ("江西省", "九江市", "浔阳区", "滨江东路"),
    ("湖南省", "岳阳市", "云溪区", "岳阳绿色化工产业园"),
    ("四川省", "成都市", "双流区", "西南航空港经济开发区"),
]

CUSTOMERS = [
    "宁波蓝天化工有限公司",
    "恒力新材料（南京）有限公司",
    "万华化学（烟台）有限公司",
    "台化兴业（宁波）有限公司",
    "浙江龙盛集团股份有限公司",
    "江苏华昌化工股份有限公司",
    "山东海化集团有限公司",
    "上海赛科石油化工有限责任公司",
    "安徽昊源化工集团有限公司",
    "湖北宜化化工股份有限公司",
    "福建联合石油化工有限公司",
    "江西九江石油化工有限公司",
    "岳阳兴长石化股份有限公司",
    "成都化工研究所有限公司",
    "江苏盐业集团有限责任公司",
    "浙江巨化集团有限公司",
    "山东东岳化工有限公司",
    "江苏三木集团有限公司",
    "广东光华科技股份有限公司",
    "浙江闰土股份有限公司",
]

# (物料编码, 货品名称, 包装类型, 单位)
GOODS = [
    ("M-NAOH-32", "32% 液碱", "吨桶", "吨"),
    ("M-PVC-SG5", "PVC 树脂 SG-5", "袋装", "吨"),
    ("M-RESIN-01", "环氧树脂 E-51", "打托", "桶"),
    ("M-ADD-07", "固化剂 T-31", "吨桶", "吨"),
    ("M-MDI-01", "聚合 MDI", "吨桶", "吨"),
    ("M-PPG-02", "聚醚多元醇", "打托", "桶"),
    ("M-BARREL-03", "包装钢桶", "袋装", "个"),
    ("M-STYRENE-01", "苯乙烯", "吨桶", "吨"),
    ("M-DYE-09", "分散染料 E-RD", "袋装", "吨"),
    ("M-ACID-31", "31% 盐酸", "吨桶", "吨"),
]

SURNAMES = "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏"
GIVEN = ["敏", "浩", "婷", "立", "明", "伟", "强", "丽", "军", "超",
         "峰", "静", "磊", "洋", "帆", "颖", "杰", "斌", "昊", "琳"]
PLAN_QTY = [5, 8, 10, 12, 18, 20, 25, 30, 40, 50, 60, 100]


def _addr_text(city, i):
    """给街道门牌号加一个随序号变化的号码。"""
    return "%s %d 号" % (city[3], 10 + (i % 80))


def build_rows(count):
    """生成 count 条订单行的 tuple，以及每条订单的明细计划。

    返回 (order_rows, detail_plan)
      order_rows: list[tuple]，列顺序见 INSERT_ORDER 的字段列表
      detail_plan: dict[order_no] -> list[tuple]，明细列不含 order_id，列序见 INSERT_DETAIL
    """
    base_time = datetime.datetime.now().replace(microsecond=0)
    date_tag = base_time.strftime("%Y%m%d")
    order_rows = []
    detail_plan = {}

    for i in range(1, count + 1):
        ship = CITIES[i % len(CITIES)]
        # 偏移量取 1..len-1，保证收货城市 ≠ 发货城市
        recv = CITIES[(i + 1 + (i // len(CITIES)) % (len(CITIES) - 1)) % len(CITIES)]
        order_no = "%s%s%05d" % (ORDER_NO_PREFIX, date_tag, i)
        # 创建时间分散在最近 30 天，便于按时间筛选/演示
        create_time = base_time - datetime.timedelta(days=(i % 30), seconds=(i * 37) % 86400)
        contact = SURNAMES[i % len(SURNAMES)] + GIVEN[(i * 3) % len(GIVEN)]
        phone = "1%02d%08d" % (30 + (i % 60), i % 100000000)  # 合法 11 位手机号
        distance = round(50 + (i * 37) % 1800 + (i % 10) / 10.0, 2)
        remark = "%s批量造数 #%05d" % (MARK_PREFIX, i)

        order_rows.append((
            order_no, "0", CUSTOMERS[i % len(CUSTOMERS)],
            ship[0], ship[1], ship[2], _addr_text(ship, i),
            recv[0], recv[1], recv[2], _addr_text(recv, i),
            contact, phone, distance,
            "0", "0", "admin", create_time, remark,
        ))

        # 每条订单 1~3 条明细（i%3 == 0/1/2 → 1/2/3 条，全量 10000 条时共 20000 条明细）
        detail_plan[order_no] = []
        for k in range(1 + (i % 3)):
            goods = GOODS[(i + k * 2) % len(GOODS)]
            qty = PLAN_QTY[(i + k * 3) % len(PLAN_QTY)]
            if goods[3] == "个":
                qty = 60
            detail_plan[order_no].append((
                goods[0], goods[1], goods[2], qty, 0, goods[3],
                "admin", create_time, MARK_PREFIX + "明细",
            ))

    return order_rows, detail_plan


INSERT_ORDER = (
    "INSERT INTO tms_order (order_no, source_type, customer_name, ship_province, ship_city, "
    "ship_district, ship_address, recv_province, recv_city, recv_district, recv_address, "
    "contact_person, contact_phone, distance_km, dispatch_status, del_flag, create_by, "
    "create_time, remark) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
    "%s, %s, %s, %s, %s)"
)

INSERT_DETAIL = (
    "INSERT INTO tms_order_detail (order_id, material_code, goods_name, package_type, plan_qty, "
    "dispatched_qty, unit, create_by, create_time, remark) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
)


def _where_mark(alias=""):
    p = alias + "." if alias else ""
    return p + "remark LIKE 'BULK1W %' AND " + p + "order_no LIKE 'TMSB1W%'"


def count_bulk(cur):
    cur.execute("SELECT COUNT(*) FROM tms_order WHERE " + _where_mark())
    orders = cur.fetchone()[0]
    cur.execute(
        "SELECT COUNT(*) FROM tms_order_detail d JOIN tms_order o ON o.order_id = d.order_id "
        "WHERE " + _where_mark("o")
    )
    details = cur.fetchone()[0]
    return orders, details


def delete_bulk(cur):
    """清理 BULK1W 数据；有运单引用时拒绝删除（避免破坏配载数据）。"""
    cur.execute(
        "SELECT COUNT(*) FROM tms_shipment_load l "
        "JOIN tms_order_detail d ON d.detail_id = l.order_detail_id "
        "JOIN tms_order o ON o.order_id = d.order_id "
        "WHERE " + _where_mark("o")
    )
    refs = cur.fetchone()[0]
    if refs:
        raise RuntimeError("BULK1W 数据已被 %d 条配载记录引用，拒绝清理，请先处理相关运单。" % refs)
    cur.execute(
        "DELETE d FROM tms_order_detail d JOIN tms_order o ON o.order_id = d.order_id "
        "WHERE " + _where_mark("o")
    )
    n_detail = cur.rowcount
    cur.execute("DELETE FROM tms_order WHERE " + _where_mark())
    n_order = cur.rowcount
    return n_order, n_detail


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="若依 TMS 批量造数：快速插入 N 条测试订单（含明细）")
    parser.add_argument("--count", type=int, default=DEFAULT_COUNT, help="要插入的订单条数（默认 10000）")
    parser.add_argument("--batch", type=int, default=DEFAULT_BATCH, help="每批插入条数（默认 1000）")
    parser.add_argument("--clean", action="store_true", help="只清理 BULK1W 数据，不插入")
    parser.add_argument("--replace", action="store_true", help="先清理旧 BULK1W 数据再插入")
    parser.add_argument("--dry-run", action="store_true", help="只生成并打印计划，不写库")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3307)
    parser.add_argument("--user", default="root")
    parser.add_argument("--password", default="123456")
    parser.add_argument("--database", default="ry-vue")
    args = parser.parse_args()

    if args.count <= 0:
        parser.error("--count 必须大于 0")

    order_rows, detail_plan = build_rows(args.count)
    detail_count = sum(len(v) for v in detail_plan.values())
    print("计划：订单 %d 条，订单明细 %d 条（每单 1~3 条）" % (args.count, detail_count))

    if args.dry_run:
        print("dry-run：未写库。样例：")
        print("  order_no=%s customer=%s city=%s" % (order_rows[0][0], order_rows[0][2], order_rows[0][4]))
        print("  detail=%r" % (detail_plan[order_rows[0][0]][0],))
        return

    conn = pymysql.connect(host=args.host, port=args.port, user=args.user,
                           password=args.password, database=args.database,
                           charset="utf8mb4", autocommit=False)
    try:
        cur = conn.cursor()
        before_total = None
        cur.execute("SELECT COUNT(*) FROM tms_order")
        before_total = cur.fetchone()[0]
        bulk_orders, bulk_details = count_bulk(cur)
        print("库中原有：tms_order=%d，其中 BULK1W 订单=%d、明细=%d"
              % (before_total, bulk_orders, bulk_details))

        if args.clean:
            n_order, n_detail = delete_bulk(cur)
            conn.commit()
            cur.execute("SELECT COUNT(*) FROM tms_order")
            print("已清理：订单 %d 条，明细 %d 条。清理后 tms_order=%d"
                  % (n_order, n_detail, cur.fetchone()[0]))
            return

        if bulk_orders and not args.replace:
            print("已存在 BULK1W 数据 %d 条订单，未执行。请用 --replace 先清后用，或 --clean 清理。"
                  % bulk_orders)
            return

        t0 = time.perf_counter()
        if args.replace and bulk_orders:
            n_order, n_detail = delete_bulk(cur)
            print("--replace：已清理旧 BULK1W 订单 %d 条、明细 %d 条" % (n_order, n_detail))

        inserted_detail = 0
        for start in range(0, args.count, args.batch):
            chunk = order_rows[start:start + args.batch]
            cur.executemany(INSERT_ORDER, chunk)

            nos = [row[0] for row in chunk]
            placeholders = ",".join(["%s"] * len(nos))
            cur.execute("SELECT order_id, order_no FROM tms_order WHERE order_no IN (" + placeholders + ")", nos)
            id_map = {row[1]: row[0] for row in cur.fetchall()}
            detail_rows = []
            for no in nos:
                oid = id_map.get(no)
                if oid is None:  # 不应发生：order_no 唯一
                    raise RuntimeError("未能回查订单号 %s 的 order_id" % no)
                for d in detail_plan[no]:
                    detail_rows.append((oid,) + d)
            cur.executemany(INSERT_DETAIL, detail_rows)
            inserted_detail += len(detail_rows)

        conn.commit()
        elapsed = time.perf_counter() - t0

        cur.execute("SELECT COUNT(*) FROM tms_order")
        after_total = cur.fetchone()[0]
        cur.execute(
            "SELECT COUNT(*) FROM tms_order_detail d JOIN tms_order o ON o.order_id = d.order_id "
            "WHERE " + _where_mark("o")
        )
        after_bulk_detail = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM tms_order WHERE " + _where_mark())
        after_bulk_order = cur.fetchone()[0]
        print("插入完成：订单 %d 条 + 明细 %d 条，耗时 %.3f 秒（%.0f 条/秒）"
              % (args.count, inserted_detail, elapsed, args.count / max(elapsed, 1e-9)))
        print("校验：BULK1W 订单=%d，BULK1W 明细=%d，tms_order 总数=%d"
              % (after_bulk_order, after_bulk_detail, after_total))

        # 抽样展示
        cur.execute("SELECT order_no, customer_name, ship_city, recv_city, distance_km, dispatch_status "
                    "FROM tms_order WHERE " + _where_mark() + " ORDER BY order_id LIMIT 3")
        for r in cur.fetchall():
            print("  样例 %s | %s | %s -> %s | %.2f km | 状态 %s" % r)
        cur.execute("SELECT order_no, goods_name, plan_qty, unit FROM tms_order_detail d "
                    "JOIN tms_order o ON o.order_id = d.order_id WHERE o." + _where_mark() +
                    " ORDER BY d.detail_id LIMIT 3")
        for r in cur.fetchall():
            print("  明细 %s | %s | %s%s" % r)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
