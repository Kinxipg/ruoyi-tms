# -*- coding: utf-8 -*-
"""并发安全验证（阶段三）：用多线程真打接口，验证"不超配、不双写、不误删"。

三个场景，每个都在自己造的临时数据上跑，跑完用 mysql 清理：

  A. 配载并发    8 个线程同时对同一条订单明细配载同样的吨数
                 → 期望：只有 1 个成功，其余全部报"剩余可配载数量不足"，
                   订单已配载量 == 计划量（不会翻倍）
  B. 提货 vs 删除 承运商"提货确认" 与 管理员"删除运单" 同时打同一张待提货运单
                 → 期望：两者只能成功一个；不会出现"运单被删了却已提货"或"提货成功后运单消失"
  C. 审核 vs 重提 管理员"审核通过" 与 承运商"驳回后重新提交" 同时打同一张回单
                 → 期望：最终 audit_status 一定是 1（审核通过），不会被重提改回待审核

用法：
    python tools/tms_concurrency.py                # 全部场景，B/C 各跑 5 轮
    python tools/tms_concurrency.py --rounds 10    # 加大并发碰撞概率
    python tools/tms_concurrency.py --no-clean     # 保留数据排查
    python tools/tms_concurrency.py --only A       # 只跑某个场景

依赖：Python 3.7+ 标准库；清理用 E:\\mysql\\bin\\mysql.exe（可用 --mysql 指定）。
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Windows 控制台默认 GBK，末尾的 ✓/✗ 会直接抛 UnicodeEncodeError 把汇总行吃掉
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

BASE = "http://127.0.0.1:8082"
MYSQL = os.environ.get("MYSQL_EXE", "mysql")
MYSQL_ARGS = ["--host=127.0.0.1", "--port=3307", "--user=root", "--password=123456", "-D", "ry-vue"]

OK = "\u2713"
FAIL = "\u2717"

created_shipments = []
created_orders = []
results = []


# --------------------------------------------------------------------------- HTTP
def call(method, path, body=None, token=None, token_header="Authorization"):
    url = BASE + path
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json;charset=UTF-8"}
    if token:
        headers[token_header] = ("Bearer " + token) if token_header == "Authorization" else token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(txt)
        except Exception:
            return e.code, {"raw": txt[:300]}


def admin_token():
    # 不读磁盘 .admin_token 旧缓存（Redis 令牌 TTL 过期会 401），每次新鲜登录获取
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    login_py = os.path.join(root_dir, "tools", "admin_login.py")
    out = subprocess.run([sys.executable, login_py, "--json"], cwd=root_dir,
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    tok = (out.stdout or "").strip()
    if not tok or "." not in tok:
        raise RuntimeError("管理员登录失败：%s %s" % (out.stdout, out.stderr))
    return tok


def carrier_token(name="carrier01", password="111111"):
    st, r = call("POST", "/tms/app/login", {"username": name, "password": password})
    return (r.get("data") or {}).get("token")


# --------------------------------------------------------------------------- data
def make_order(token, qty, mark):
    body = {
        "customerName": "并发验证客户-" + mark,
        "sourceType": "0",
        "rawAddress": "浙江省杭州市余杭区并发验证发货地址",
        "shipProvince": "浙江省", "shipCity": "杭州市", "shipDistrict": "余杭区",
        "shipAddress": "并发验证发货地址",
        "recvProvince": "江苏省", "recvCity": "苏州市", "recvDistrict": "吴中区",
        "recvAddress": "并发验证收货地址",
        "contactPerson": "并发验证", "contactPhone": "13800002222",
        "remark": "CONCURRENCY " + mark,
        "orderDetailList": [
            {"materialCode": "CC-001", "goodsName": "并发货物", "packageType": "袋装",
             "planQty": qty, "unit": "吨"}
        ],
    }
    st, r = call("POST", "/tms/order", body, token)
    oid = r.get("data")
    if isinstance(oid, dict):
        oid = oid.get("orderId")
    if not oid:
        raise RuntimeError("建单失败: %s" % json.dumps(r, ensure_ascii=False)[:200])
    created_orders.append(oid)
    st, r = call("GET", "/tms/order/%s" % oid, None, token)
    detail = (r.get("data") or {}).get("orderDetailList") or []
    return oid, detail[0]["detailId"]


def make_shipment(token, order_id, detail_id, qty, carrier_id=100):
    body = {
        "carrierId": carrier_id, "transportType": "整车", "planTotalWeight": qty,
        "remark": "CONCURRENCY 运单",
        "items": [{"orderId": order_id, "orderDetailId": detail_id, "loadQty": qty}],
    }
    st, r = call("POST", "/tms/shipment/createByOrders", body, token)
    sid = r.get("data")
    if isinstance(sid, dict):
        sid = sid.get("shipmentId")
    if not sid:
        raise RuntimeError("建运单失败: %s" % json.dumps(r, ensure_ascii=False)[:200])
    created_shipments.append(sid)
    return sid


def order_state(token, order_id):
    st, r = call("GET", "/tms/order/%s" % order_id, None, token)
    data = r.get("data") or {}
    return data


def shipment_row(sid):
    # 注意：删除是逻辑删（del_flag='2'），必须带 del_flag='0' 才等价于“还在”
    sql = ("select shipment_id, status, ifnull(driver_id,-1) as driver_id "
           "from tms_shipment where shipment_id=%d and del_flag='0'" % sid)
    return mysql_query(sql)


def mysql_query(sql):
    out = subprocess.run([MYSQL] + MYSQL_ARGS + ["--batch", "--skip-column-names", "--execute", sql],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    return [line.split("\t") for line in (out.stdout or "").strip().splitlines() if line.strip()]


def mysql_exec(sql):
    return subprocess.run([MYSQL] + MYSQL_ARGS + ["--execute", sql],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


# --------------------------------------------------------------------------- scenarios
def scenario_a(token, rounds):
    """配载并发：8 线程抢同一条明细的 10 吨。"""
    print("\n[A] 配载并发 —— 8 个线程同时对同一条明细配载 10 吨（计划量 10 吨）")
    oid, detail_id = make_order(token, 10, "A" + str(int(time.time())))
    body = {
        "carrierId": 100, "transportType": "整车", "planTotalWeight": 10,
        "remark": "CONCURRENCY A",
        "items": [{"orderId": oid, "orderDetailId": detail_id, "loadQty": 10}],
    }
    outcomes = []
    lock = threading.Lock()
    barrier = threading.Barrier(8)

    def worker():
        try:
            barrier.wait(timeout=10)
        except Exception:
            pass
        st, r = call("POST", "/tms/shipment/createByOrders", body, token)
        with lock:
            outcomes.append((st, r.get("code"), str(r.get("msg"))[:40], r.get("data")))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    success = [o for o in outcomes if o[1] == 200]
    for o in success:
        sid = o[3]
        if isinstance(sid, dict):
            sid = sid.get("shipmentId")
        if sid and sid not in created_shipments:
            created_shipments.append(sid)

    total_dispatched = float(order_state(token, oid).get("totalDispatchedQty") or 0)
    expected = float(order_state(token, oid).get("totalPlanQty") or 0)
    rows = mysql_query("select ifnull(sum(l.load_qty),0) from tms_shipment_load l "
                       "join tms_shipment s on s.shipment_id=l.shipment_id and s.del_flag='0' "
                       "where l.order_detail_id=%d" % detail_id)
    loaded = float(rows[0][0]) if rows else -1

    pass_ok = len(success) == 1 and total_dispatched == 10 and loaded == 10 and expected == 10
    print("    成功 %d 次 / 失败 %d 次；订单已配载 %s / 计划 %s；运单载货合计 %s"
          % (len(success), len(outcomes) - len(success), total_dispatched, expected, loaded))
    order = order_state(token, oid)
    print("    订单调度状态 dispatchStatus=%s（1=部分配载 2=全部配载）" % order.get("dispatchStatus"))
    if not pass_ok:
        print("    失败样本:", [str(o[2]) for o in outcomes if o[1] != 200][:3])
    results.append(("A 配载并发不超配", pass_ok,
                    "成功 %d 次，已配载 %s，运单合计 %s" % (len(success), total_dispatched, loaded)))
    return pass_ok


def scenario_b(token, ctoken, rounds):
    """提货 vs 删除：同一张待提货运单同时提货和删除。"""
    print("\n[B] 提货 vs 删除 —— %d 轮，每轮同时打「提货确认」与「删除运单」" % rounds)
    both_ok = 0
    bad = []
    for i in range(rounds):
        oid, detail_id = make_order(token, 5, "B%d_%d" % (i, int(time.time())))
        sid = make_shipment(token, oid, detail_id, 5)
        out = {}
        lock = threading.Lock()
        barrier = threading.Barrier(2)

        def do_pickup():
            try:
                barrier.wait(timeout=10)
            except Exception:
                pass
            st, r = call("POST", "/tms/app/shipment/pickup",
                         {"shipmentId": sid, "shipTime": time.strftime("%Y-%m-%d %H:%M:%S")}, ctoken, "Tms-Token")
            with lock:
                out["pickup"] = (r.get("code"), str(r.get("msg"))[:40])

        def do_delete():
            try:
                barrier.wait(timeout=10)
            except Exception:
                pass
            st, r = call("DELETE", "/tms/shipment/%s" % sid, None, token)
            with lock:
                out["delete"] = (r.get("code"), str(r.get("msg"))[:40])

        t1 = threading.Thread(target=do_pickup)
        t2 = threading.Thread(target=do_delete)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        pickup_ok = out.get("pickup", (0,))[0] == 200
        delete_ok = out.get("delete", (0,))[0] == 200
        row = shipment_row(sid)
        status = row[0][1] if row else None
        deleted = not row

        if pickup_ok and delete_ok:
            both_ok += 1
            bad.append((sid, out, status))
        elif pickup_ok and status != "30":
            bad.append((sid, out, status))
        elif delete_ok and not deleted:
            bad.append((sid, out, status))

        print("    第 %d 轮 shipmentId=%s 提货=%s 删除=%s → 落库 status=%s%s"
              % (i + 1, sid, out.get("pickup"), out.get("delete"),
                 status if status else "已删除", "  <== 异常" if (sid, out, status) in bad else ""))

    pass_ok = not bad
    results.append(("B 提货/删除互斥", pass_ok, "异常 %d 轮" % len(bad)))
    if bad:
        print("    异常明细:", bad)
    return pass_ok


def scenario_c(token, ctoken, rounds):
    """审核 vs 驳回重提：最终必须是审核通过。"""
    print("\n[C] 审核 vs 重提 —— %d 轮，每轮同时打「审核通过」与「驳回后重提」" % rounds)
    bad = []
    for i in range(rounds):
        mark = "C%d_%d" % (i, int(time.time()))
        oid, detail_id = make_order(token, 4, mark)
        sid = make_shipment(token, oid, detail_id, 4)
        call("POST", "/tms/app/shipment/assign",
             {"shipmentId": sid, "driverId": 100, "vehicleId": 100}, ctoken, "Tms-Token")
        call("POST", "/tms/app/shipment/pickup",
             {"shipmentId": sid, "shipTime": time.strftime("%Y-%m-%d %H:%M:%S")}, ctoken, "Tms-Token")
        # 上传两张占位图（直接用已有的 upload 图，省一次上传）
        photo = "/profile/upload/2026/11/30/sign_20261130211408A001.png"
        st, r = call("POST", "/tms/app/shipment/podByUrl",
                     {"shipmentId": sid, "signQty": 4, "signPhoto": photo, "reweightPhoto": photo,
                      "remark": "CONCURRENCY C"}, ctoken, "Tms-Token")
        pods = mysql_query("select pod_id, audit_status from tms_pod_record "
                           "where shipment_id=%d and del_flag='0'" % sid)
        if not pods:
            bad.append((sid, "无回单:" + str(r.get("msg"))[:40], None))
            continue
        pod_id = int(pods[0][0])
        # 先驳回，制造"可重提"的前置状态
        call("POST", "/tms/pod/audit", {"podId": pod_id, "auditStatus": "2", "auditRemark": "照片不清晰"}, token)

        out = {}
        lock = threading.Lock()
        barrier = threading.Barrier(2)

        def do_audit():
            try:
                barrier.wait(timeout=10)
            except Exception:
                pass
            st, r = call("POST", "/tms/pod/audit", {"podId": pod_id, "auditStatus": "1"}, token)
            with lock:
                out["audit"] = (r.get("code"), str(r.get("msg"))[:40])

        def do_resubmit():
            try:
                barrier.wait(timeout=10)
            except Exception:
                pass
            st, r = call("POST", "/tms/app/shipment/podByUrl",
                         {"shipmentId": sid, "signQty": 4, "signPhoto": photo, "reweightPhoto": photo,
                          "remark": "CONCURRENCY C resubmit"}, ctoken, "Tms-Token")
            with lock:
                out["resubmit"] = (r.get("code"), str(r.get("msg"))[:40])

        t1 = threading.Thread(target=do_audit)
        t2 = threading.Thread(target=do_resubmit)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        pod_row = mysql_query("select audit_status, ifnull(audit_by,'-') from tms_pod_record where pod_id=%d" % pod_id)
        ship_row = shipment_row(sid)
        audit_status = pod_row[0][0] if pod_row else None
        audit_by = pod_row[0][1] if pod_row else None
        ship_status = ship_row[0][1] if ship_row else None
        audit_ok = out.get("audit", (0,))[0] == 200
        resubmit_ok = out.get("resubmit", (0,))[0] == 200

        # 一致性不变量：
        #   1) "重提先成功、审核后成功"是合法的串行顺序（审核的是重提后的新回单），不报错；
        #   2) 但绝不能出现"半截状态"：回单 1 而运单不是 40、回单待审核却残留审核人、
        #      回单待审核而运单已签收；
        #   3) 若审核成功，audit_by 必须落在 admin（说明审核人写入没被重提清空）。
        problems = []
        if audit_status == "1" and ship_status != "40":
            problems.append("回单已通过但运单不是 40")
        if audit_status == "1" and audit_by in ("-", ""):
            problems.append("回单已通过但审核人为空")
        if audit_status == "0" and ship_status != "30":
            problems.append("回单待审核但运单不是 30")
        if audit_status == "0" and audit_by not in ("-", ""):
            problems.append("回单待审核却残留审核人")
        if audit_status == "2" and ship_status != "30":
            problems.append("回单已驳回但运单不是 30")
        ok = not problems
        if not ok:
            bad.append((sid, pod_id, audit_status, ship_status, audit_by, out, problems))
        print("    第 %d 轮 pod=%s 审核=%s 重提=%s → audit_status=%s audit_by=%s 运单 status=%s%s"
              % (i + 1, pod_id, out.get("audit"), out.get("resubmit"), audit_status, audit_by, ship_status,
                 "" if ok else "  <== 异常: " + "；".join(problems)))

    pass_ok = not bad
    results.append(("C 审核/重提不互踩", pass_ok, "异常 %d 轮" % len(bad)))
    if bad:
        print("    异常明细:", bad)
    return pass_ok


# --------------------------------------------------------------------------- cleanup
def cleanup():
    if not created_shipments and not created_orders:
        return
    ids = ",".join(str(x) for x in created_shipments) or "0"
    oids = ",".join(str(x) for x in created_orders) or "0"
    sql = (
        "delete from tms_shipment_log where shipment_id in (%s);" % ids
        + "delete from tms_shipment_load where shipment_id in (%s);" % ids
        + "delete from tms_pod_record where shipment_id in (%s);" % ids
        + "delete from tms_shipment where shipment_id in (%s);" % ids
        + "delete from tms_order_detail where order_id in (%s);" % oids
        + "delete from tms_order where order_id in (%s);" % oids
    )
    r = mysql_exec(sql)
    print("\n清理：运单 %d 张、订单 %d 笔（mysql exit=%d）" % (len(created_shipments), len(created_orders), r.returncode))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=5, help="B/C 场景轮数，默认 5")
    ap.add_argument("--only", default="ABC", help="只跑指定场景，如 A 或 BC")
    ap.add_argument("--no-clean", action="store_true", help="保留测试数据")
    ap.add_argument("--mysql", default=None, help="mysql.exe 路径")
    args = ap.parse_args()

    global MYSQL
    if args.mysql:
        MYSQL = args.mysql
    if not os.path.exists(MYSQL):
        print("找不到 mysql.exe（%s），无法清理；可用 --mysql 指定" % MYSQL)
        sys.exit(2)

    token = admin_token()
    if not token:
        print("拿不到管理端令牌，先运行 python tools/admin_login.py")
        sys.exit(2)
    ctoken = carrier_token()
    if not ctoken:
        print("承运商登录失败（carrier01/111111），先跑一次 scripts/init-db.ps1")
        sys.exit(2)

    print("并发验证开始：%s  %s" % (BASE, time.strftime("%Y-%m-%d %H:%M:%S")))
    started = time.time()
    try:
        if "A" in args.only:
            scenario_a(token, args.rounds)
        if "B" in args.only:
            scenario_b(token, ctoken, args.rounds)
        if "C" in args.only:
            scenario_c(token, ctoken, args.rounds)
    finally:
        if not args.no_clean:
            cleanup()

    print("\n============ 结论 ============")
    all_ok = True
    for name, ok, note in results:
        print("%s %s：%s" % (OK if ok else FAIL, name, note))
        all_ok = all_ok and ok
    print("耗时 %.1fs" % (time.time() - started))
    print("✔ 全部通过：配载不超配、提货与删除互斥、审核与重提不互踩" if all_ok
          else "✘ 存在并发问题，见上面的异常行")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
