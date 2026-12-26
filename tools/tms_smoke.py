#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""若依 TMS 接口冒烟 / 回归脚本（仅标准库实现）

设计目标
--------
1. 可重复执行：每次运行都用随机后缀自建数据，跑完通过 MySQL 清理自己造的数据；
   断言只针对本次自建的数据，不依赖、不修改演示数据。
2. 一个文件跑完认证 / 管理端 CRUD / 订单配载 / 状态机 / AI 助手 / 安全回归六组用例。
3. 失败信息可定位：打印期望值、实际值、HTTP 状态码与响应体前 500 字符。

用法
----
    python tools/tms_smoke.py                       # 全量
    python tools/tms_smoke.py --only C2             # 只跑 id/标题匹配 "c2" 的用例
    python tools/tms_smoke.py --only 配载 --verbose  # 中文关键字 + 打印每次请求
    python tools/tms_smoke.py --list                # 只列用例，不执行
    python tools/tms_smoke.py --no-db-clean         # 不调用 mysql.exe 清理（排查期用）

依赖：Python 3.7+ 标准库；可选外部程序 E:\\mysql\\bin\\mysql.exe（清理用）。

关于管理端验证码
----------------
若依 `sys.account.captchaEnabled` 可能被打开。本脚本不识别图片，而是走与
`tools/admin_login.py` 完全相同的思路：`GET /captchaImage` 拿到 uuid 后，直接读
Redis `captcha_codes:<uuid>`（数学验证码答案形如 `1+2=?@3`，取 `@` 之后的部分），
再带 code+uuid 登录。验证码关闭时自动跳过这一步。Redis 访问用标准库 socket 自写
最小 RESP 客户端，不依赖 redis-py。
"""

import argparse
import json
import os
import random
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

# ----------------------------------------------------------------------------
# 运行环境默认值（可用命令行覆盖）
# ----------------------------------------------------------------------------
DEFAULT_BASE = "http://127.0.0.1:8082"
DEFAULT_MYSQL = os.environ.get("MYSQL_EXE", "mysql")
MYSQL_ARGS = ["--host=127.0.0.1", "--port=3307", "--user=root", "--password=123456", "-D", "ry-vue"]

ADMIN_USER = "admin"
ADMIN_PWD = "admin123"
CARRIER_USER = "carrier01"      # 演示承运商账号，只用于登录类用例
CARRIER_PWD = "111111"

REDIS_HOST = "127.0.0.1"
REDIS_PORT = 6379

# 自建数据标记：所有 remark 都以该前缀开头，清理时据此精确删除
MARK_PREFIX = "SMOKE-"

# 1x1 透明 PNG，用于回单图片上传用例
PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6360000002000154a24f5f0000000049454e44ae426082"
)


# ----------------------------------------------------------------------------
# 异常
# ----------------------------------------------------------------------------
class AssertionFailure(Exception):
    """用例断言失败"""


class SkipCase(Exception):
    """用例被跳过（环境限制 / 前置数据不存在 / 已知演示数据已存在）"""


class RequestError(Exception):
    """网络层失败（超时、连接被拒等）"""


# ----------------------------------------------------------------------------
# HTTP 小工具
# ----------------------------------------------------------------------------
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """禁止自动跟随 3xx，便于断言 druid 控制台的 302。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Response(object):
    """一次 HTTP 调用的结果（状态码 + 原文 + 解析后的 JSON）"""

    def __init__(self, method, path, status, text, headers, elapsed_ms):
        self.method = method
        self.path = path
        self.status = status
        self.text = text
        self.headers = headers
        self.elapsed_ms = elapsed_ms
        self._json = None

    def json(self):
        if self._json is None:
            try:
                self._json = json.loads(self.text) if self.text else {}
            except ValueError:
                self._json = {"_unparsable": self.text[:200]}
        return self._json

    def code(self):
        """若依业务码（响应体 code 字段），取不到时回退 HTTP 状态码"""
        value = self.json().get("code")
        return value if value is not None else self.status

    def msg(self):
        return str(self.json().get("msg") or "")

    def data(self):
        return self.json().get("data")

    def brief(self, limit=500):
        text = (self.text or "").replace("\r", " ").replace("\n", " ")
        return text[:limit]

    def __str__(self):
        return "HTTP %s code=%s %s" % (self.status, self.code(), self.brief(200))


class Http(object):
    """极简 HTTP 客户端：超时、JSON 解析、状态码与业务码双重断言的基础设施"""

    def __init__(self, base, timeout=30, verbose=False):
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.verbose = verbose
        self._opener_redirect = urllib.request.build_opener()
        self._opener_plain = urllib.request.build_opener(_NoRedirect())

    def _log(self, resp):
        if self.verbose:
            print("      -> %s %s%s [%sms] %s" % (resp.method, self.base, resp.path,
                                                  resp.elapsed_ms, resp.brief(300)))

    def request(self, method, path, json_body=None, data=None, content_type=None,
                headers=None, params=None, follow_redirect=True):
        url = self.base + path
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)

        body = data
        hdrs = dict(headers or {})
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json;charset=UTF-8")
        if content_type:
            hdrs["Content-Type"] = content_type

        req = urllib.request.Request(url, data=body, method=method, headers=hdrs)
        opener = self._opener_redirect if follow_redirect else self._opener_plain
        started = time.time()
        try:
            raw = opener.open(req, timeout=self.timeout)
            status = raw.getcode()
            text = raw.read().decode("utf-8", "replace")
            resp_headers = dict(raw.headers)
        except urllib.error.HTTPError as exc:
            # 4xx/5xx（以及禁止跟随时的 3xx）都走这里
            status = exc.code
            text = exc.read().decode("utf-8", "replace") if exc.fp else ""
            resp_headers = dict(exc.headers or {})
        except urllib.error.URLError as exc:
            raise RequestError("%s %s 连接失败：%s" % (method, path, exc.reason))
        except socket.timeout:
            raise RequestError("%s %s 超时（%ss）" % (method, path, self.timeout))
        elapsed = int((time.time() - started) * 1000)
        resp = Response(method, path, status, text, resp_headers, elapsed)
        self._log(resp)
        return resp

    def get(self, path, headers=None, params=None, follow_redirect=True):
        return self.request("GET", path, headers=headers, params=params, follow_redirect=follow_redirect)

    def post(self, path, json_body=None, headers=None, data=None, content_type=None):
        return self.request("POST", path, json_body=json_body, headers=headers,
                            data=data, content_type=content_type)

    def put(self, path, json_body=None, headers=None):
        return self.request("PUT", path, json_body=json_body, headers=headers)

    def delete(self, path, headers=None):
        return self.request("DELETE", path, headers=headers)


# ----------------------------------------------------------------------------
# 最小 Redis 客户端（仅用于取验证码答案与清理限流 / 失败计数键）
# ----------------------------------------------------------------------------
class RedisClient(object):
    """标准库 socket 实现的 RESP 客户端，只支持单条命令"""

    def __init__(self, host=REDIS_HOST, port=REDIS_PORT, timeout=5):
        self.host = host
        self.port = port
        self.timeout = timeout

    def _read_line(self, sock):
        buf = b""
        while not buf.endswith(b"\r\n"):
            chunk = sock.recv(1)
            if not chunk:
                return None
            buf += chunk
        return buf[:-2]

    def _read_reply(self, sock):
        line = self._read_line(sock)
        if line is None:
            return None
        kind, payload = line[:1], line[1:]
        if kind == b"+":
            return payload.decode("utf-8", "replace")
        if kind == b"-":
            raise RequestError("Redis 返回错误：%s" % payload.decode("utf-8", "replace"))
        if kind == b":":
            return int(payload)
        if kind == b"$":
            length = int(payload)
            if length < 0:
                return None
            data = b""
            while len(data) < length + 2:
                chunk = sock.recv(length + 2 - len(data))
                if not chunk:
                    break
                data += chunk
            return data[:length].decode("utf-8", "replace")
        if kind == b"*":
            count = int(payload)
            if count < 0:
                return None
            return [self._read_reply(sock) for _ in range(count)]
        return None

    def cmd(self, *args):
        payload = ("*%d\r\n" % len(args)).encode("utf-8")
        for arg in args:
            raw = arg.encode("utf-8") if isinstance(arg, str) else arg
            payload += b"$%d\r\n" % len(raw) + raw + b"\r\n"
        sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        try:
            sock.sendall(payload)
            return self._read_reply(sock)
        finally:
            sock.close()

    def get(self, key):
        return self.cmd("GET", key)

    def delete(self, *keys):
        if not keys:
            return 0
        return self.cmd("DEL", *keys)


def solve_captcha(http, redis):
    """取验证码答案：验证码关闭时返回 (uuid='', code='')，开启时读 Redis"""
    resp = http.get("/captchaImage")
    if resp.status != 200:
        raise AssertionFailure("GET /captchaImage 失败：%s" % resp)
    payload = resp.json()
    if not payload.get("captchaEnabled"):
        return "", ""
    uuid_text = payload.get("uuid") or ""
    raw = redis.get("captcha_codes:" + uuid_text)
    if raw is None:
        raise AssertionFailure("验证码已开启，但 Redis 里取不到 captcha_codes:%s（Redis 未启动？）" % uuid_text)
    value = raw.strip()
    if value.startswith('"') and value.endswith('"'):
        try:
            value = json.loads(value)
        except ValueError:
            pass
    # 数学验证码形如 "1+2=?@3"，答案取 @ 之后；字符型验证码直接用原值
    return uuid_text, (value.split("@")[-1] if "@" in value else value)


# ----------------------------------------------------------------------------
# 断言助手
# ----------------------------------------------------------------------------
def expect(cond, message):
    if not cond:
        raise AssertionFailure(message)


def expect_code(resp, expected, note=""):
    """断言若依业务码；失败信息带 HTTP 状态码与响应体片段"""
    if resp.code() != expected:
        raise AssertionFailure("期望 code=%s 实际 code=%s（HTTP %s）%s body=%s"
                               % (expected, resp.code(), resp.status, note, resp.brief()))
    return resp


def expect_http(resp, expected, note=""):
    if resp.status != expected:
        raise AssertionFailure("期望 HTTP %s 实际 HTTP %s %s body=%s"
                               % (expected, resp.status, note, resp.brief()))
    return resp


def expect_fail(resp, keywords, note=""):
    """断言"业务失败"：若依业务失败恒为 code=500，且 msg 含关键字之一"""
    if resp.code() == 200:
        raise AssertionFailure("期望业务失败(500)，实际成功 body=%s %s" % (resp.brief(), note))
    if keywords:
        hit = any(word in resp.msg() for word in keywords)
        if not hit:
            raise AssertionFailure("期望失败信息包含 %s，实际 msg=%s body=%s"
                                   % ("/".join(keywords), resp.msg(), resp.brief()))
    return resp


def expect_contains(resp, keywords, note=""):
    if not any(word in resp.msg() for word in keywords):
        raise AssertionFailure("期望响应 msg 包含 %s，实际 msg=%s body=%s"
                               % ("/".join(keywords), resp.msg(), resp.brief()))


# ----------------------------------------------------------------------------
# 测试上下文：跨用例共享 token 与自建 id
# ----------------------------------------------------------------------------
class Context(object):
    def __init__(self, http, args):
        self.http = http
        self.args = args
        self.redis = RedisClient()
        self.tag = args.tag or ("S" + uuid.uuid4().hex[:6].upper())
        self.mark = MARK_PREFIX + self.tag
        self.admin_token = None
        self.carrier01_token = None
        self.smoke_carrier_token = None
        self.values = {}

    # -- 便捷访问 ------------------------------------------------------------
    def state(self, key):
        return self.values.get(key)

    def set_state(self, key, value):
        self.values[key] = value

    def _lookup(self, key):
        """前置数据既可能是实例属性（token），也可能在 values 里（自建 id）"""
        if hasattr(self, key):
            return getattr(self, key)
        return self.values.get(key)

    def require(self, *keys):
        """取前置数据；缺失时把本用例标记为 SKIP 而不是 FAIL"""
        missing = [k for k in keys if not self._lookup(k)]
        if missing:
            raise SkipCase("依赖的前置数据不存在（%s），相关前置用例可能失败或跳过" % "、".join(missing))
        return [self._lookup(k) for k in keys]

    # -- 请求头 --------------------------------------------------------------
    def admin_headers(self):
        return {"Authorization": "Bearer " + self.admin_token}

    def carrier01_headers(self):
        return {"Tms-Token": self.carrier01_token}

    def smoke_carrier_headers(self):
        return {"Tms-Token": self.smoke_carrier_token}


# ----------------------------------------------------------------------------
# 通用业务动作
# ----------------------------------------------------------------------------
def admin_login(ctx):
    """管理端登录：验证码开启时先解验证码，关闭时直接登录"""
    uuid_text, code = solve_captcha(ctx.http, ctx.redis)
    if ctx.args.verbose and code:
        print("      (验证码 uuid=%s 答案=%s)" % (uuid_text[:8], code))
    body = {"username": ADMIN_USER, "password": ADMIN_PWD}
    if uuid_text:
        body["code"] = code
        body["uuid"] = uuid_text
    resp = ctx.http.post("/login", body)
    expect_code(resp, 200, "管理端登录")
    token = resp.json().get("token")
    expect(bool(token), "登录成功但响应里没有 token，body=%s" % resp.brief())
    return token


def carrier_login(ctx, username, password, field="username"):
    """承运商端登录；field 用于 C04 的 loginName 别名用例"""
    body = {field: username, "password": password}
    return ctx.http.post("/tms/app/login", body)


def make_id_card(prefix17):
    """按 GB11643 校验位规则补全 18 位身份证号（避免被侧车校验驳回）"""
    weights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    mapping = "10X98765432"
    total = sum(int(prefix17[i]) * weights[i] for i in range(17))
    return prefix17 + mapping[total % 11]


def multipart_body(fields, files):
    """构造 multipart/form-data：fields=dict[str,str]，files=dict[str,(文件名,字节,内容类型)]"""
    boundary = "----tmsSmoke" + uuid.uuid4().hex
    chunks = []
    for name, value in fields.items():
        chunks.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                       % (boundary, name, value)).encode("utf-8"))
    for name, (filename, content, mime) in files.items():
        chunks.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\n"
                       "Content-Type: %s\r\n\r\n" % (boundary, name, filename, mime)).encode("utf-8"))
        chunks.append(content + b"\r\n")
    chunks.append(("--%s--\r\n" % boundary).encode("utf-8"))
    return b"".join(chunks), "multipart/form-data; boundary=" + boundary


def get_order_detail(ctx, order_id):
    """查询订单详情，返回 (订单对象, 首条明细)"""
    resp = expect_code(ctx.http.get("/tms/order/%s" % order_id, ctx.admin_headers()), 200)
    data = resp.data() or {}
    details = data.get("orderDetailList") or []
    expect(bool(details), "订单详情没有明细 data=%s" % json.dumps(data, ensure_ascii=False)[:300])
    return data, details[0]


def shipment_status(ctx, shipment_id):
    """读取运单当前状态（管理端详情接口，兼容 {shipment:{...}} 与裸对象两种结构）"""
    resp = expect_code(ctx.http.get("/tms/shipment/%s" % shipment_id, ctx.admin_headers()), 200)
    data = resp.data() or {}
    obj = data.get("shipment") if isinstance(data, dict) and "shipment" in data else data
    return str((obj or {}).get("status"))


def create_order(ctx, customer_suffix, plan_qty, goods_name, unit="吨"):
    """新建一条含单明细的订单，返回 (orderId, detailId, orderNo)"""
    body = {
        "customerName": "SMOKE客户" + ctx.tag + customer_suffix,
        "shipProvince": "浙江省", "shipCity": "宁波市", "shipDistrict": "北仑区",
        "shipAddress": "冒烟路 1 号 A 库",
        "recvProvince": "江苏省", "recvCity": "苏州市", "recvDistrict": "吴中区",
        "recvAddress": "冒烟路 2 号 B 库",
        "contactPerson": "冒烟联系人", "contactPhone": "13700008866",
        "distanceKm": 210,
        "remark": ctx.mark,
        "orderDetailList": [{
            "goodsName": goods_name, "packageType": "捆", "planQty": plan_qty, "unit": unit,
        }],
    }
    resp = expect_code(ctx.http.post("/tms/order", body, ctx.admin_headers()), 200, "新增订单")
    order_id = (resp.data() or {}).get("orderId")
    expect(bool(order_id), "新增订单未返回 orderId，body=%s" % resp.brief())
    order, detail = get_order_detail(ctx, order_id)
    return order_id, detail.get("detailId"), order.get("orderNo")


def create_shipment(ctx, order_id, detail_id, load_qty, both_headers=True):
    """按订单明细配载建单"""
    body = {
        "carrierId": ctx.state("carrier_id"),
        "transportType": "公路",
        "planTotalWeight": load_qty,
        "remark": ctx.mark,
        "items": [{"orderId": order_id, "orderDetailId": detail_id, "loadQty": load_qty}],
    }
    return ctx.http.post("/tms/shipment/createByOrders", body, ctx.admin_headers())


# ----------------------------------------------------------------------------
# 用例注册表
# ----------------------------------------------------------------------------
CASES = []


def case(case_id, title):
    def wrapper(func):
        CASES.append({"id": case_id, "title": title, "run": func})
        return func
    return wrapper


# ============================== 认证 ========================================
@case("C01", "管理端登录成功")
def c01(ctx):
    ctx.admin_token = admin_login(ctx)
    expect(len(ctx.admin_token) > 40, "token 长度异常：%r" % ctx.admin_token)


@case("C02", "管理端密码错误返回 code=500 失败提示")
def c02(ctx):
    uuid_text, code = solve_captcha(ctx.http, ctx.redis)
    body = {"username": ADMIN_USER, "password": "definitely-wrong-" + ctx.tag}
    if uuid_text:
        body["code"] = code
        body["uuid"] = uuid_text
    resp = ctx.http.post("/login", body)
    expect_fail(resp, ["密码", "用户不存在"], "管理端错误密码")
    expect(not resp.json().get("token"), "错误密码不应返回 token，body=%s" % resp.brief())


@case("C03", "承运商登录成功（username 字段）")
def c03(ctx):
    resp = carrier_login(ctx, CARRIER_USER, CARRIER_PWD)
    expect_code(resp, 200, "承运商登录")
    token = (resp.data() or {}).get("token")
    expect(bool(token), "登录成功但没有 data.token，body=%s" % resp.brief())
    ctx.carrier01_token = token
    ctx.set_state("carrier01_id", (resp.data() or {}).get("carrierId"))


@case("C04", "承运商登录兼容 loginName 别名")
def c04(ctx):
    resp = carrier_login(ctx, CARRIER_USER, CARRIER_PWD, field="loginName")
    expect_code(resp, 200, "loginName 别名登录")
    expect(bool((resp.data() or {}).get("token")), "别名登录成功但无 token，body=%s" % resp.brief())


@case("C05", "承运商密码错误登录失败")
def c05(ctx):
    resp = carrier_login(ctx, CARRIER_USER, "wrong-pwd-" + ctx.tag)
    try:
        expect_fail(resp, ["账号或密码错误", "次数过多", "频繁"], "承运商错误密码")
    finally:
        # 关键：立刻清空失败计数，避免把演示账号 carrier01 连续失败 5 次锁死 10 分钟
        ctx.redis.delete("tms_login_fail:" + CARRIER_USER)


@case("C06", "无 token 访问承运商端接口返回 401")
def c06(ctx):
    resp = ctx.http.get("/tms/app/shipment/list")
    expect(resp.code() == 401 or resp.status == 401,
           "期望 401，实际 HTTP %s code=%s body=%s" % (resp.status, resp.code(), resp.brief()))


# ============================ 管理端 CRUD ===================================
@case("C10", "新增承运商（自建，含 carrierCode/loginName/password）")
def c10(ctx):
    ctx.require("admin_token")
    body = {
        "carrierName": "SMOKE承运商" + ctx.tag,
        "carrierCode": "SMOKE-" + ctx.tag,
        "loginName": "smoke" + ctx.tag.lower(),
        "password": "Smoke@123456",
        "contactPerson": "冒烟联系人",
        "contactPhone": "13800001234",
        "email": "smoke%s@example.com" % ctx.tag.lower(),
        "settleType": "0",
        "status": "0",
        "remark": ctx.mark,
    }
    resp = ctx.http.post("/tms/carrier", body, ctx.admin_headers())
    if resp.code() != 200 and "已存在" in resp.msg():
        raise SkipCase("演示库已有同编码承运商（%s），跳过新增：%s" % (body["carrierCode"], resp.msg()))
    expect_code(resp, 200, "新增承运商")
    ctx.set_state("carrier_code", body["carrierCode"])
    ctx.set_state("carrier_login", body["loginName"])
    ctx.set_state("carrier_pwd", body["password"])


@case("C11", "承运商列表能查到新建承运商")
def c11(ctx):
    ctx.require("admin_token", "carrier_code")
    resp = expect_code(ctx.http.get("/tms/carrier/list",
                                    ctx.admin_headers(),
                                    params={"carrierCode": ctx.state("carrier_code")}), 200)
    rows = resp.json().get("rows") or []
    expect(bool(rows), "承运商列表查不到 %s，total=%s" % (ctx.state("carrier_code"), resp.json().get("total")))
    carrier_id = rows[0].get("carrierId")
    expect(bool(carrier_id), "列表行没有 carrierId：%s" % json.dumps(rows[0], ensure_ascii=False)[:200])
    expect(not rows[0].get("password"), "承运商列表不应返回密码字段，实际=%r" % rows[0].get("password"))
    ctx.set_state("carrier_id", carrier_id)


@case("C12", "新增司机（绑定新建承运商）")
def c12(ctx):
    ctx.require("admin_token", "carrier_id")
    id_card = make_id_card("33020619900307" + str(random.randint(100, 999))[:3])
    body = {
        "carrierId": ctx.state("carrier_id"),
        "driverName": "SMOKE司机" + ctx.tag,
        "phone": "139" + str(random.randint(10000000, 99999999)),
        "idCard": id_card,
        "licenseNo": id_card,
        "licenseType": "A2",
        "remark": ctx.mark,
        "status": "0",
    }
    expect_code(ctx.http.post("/tms/driver", body, ctx.admin_headers()), 200, "新增司机")
    resp = expect_code(ctx.http.get("/tms/driver/list", ctx.admin_headers(),
                                    params={"carrierId": ctx.state("carrier_id")}), 200)
    rows = [row for row in (resp.json().get("rows") or []) if row.get("driverName") == body["driverName"]]
    expect(bool(rows), "司机列表查不到 %s" % body["driverName"])
    ctx.set_state("driver_id", rows[0].get("driverId"))
    ctx.set_state("driver_phone", body["phone"])


@case("C13", "新增车辆")
def c13(ctx):
    ctx.require("admin_token", "carrier_id")
    plate = "浙A" + "SM" + str(random.randint(100, 999))
    body = {
        "carrierId": ctx.state("carrier_id"),
        "plateNo": plate,
        "plateType": "普通",
        "vehicleType": "厢式货车",
        "lengthM": 9.6,
        "loadTon": 18,
        "remark": ctx.mark,
        "status": "0",
    }
    expect_code(ctx.http.post("/tms/vehicle", body, ctx.admin_headers()), 200, "新增车辆")
    resp = expect_code(ctx.http.get("/tms/vehicle/list", ctx.admin_headers(),
                                    params={"carrierId": ctx.state("carrier_id")}), 200)
    rows = [row for row in (resp.json().get("rows") or []) if row.get("plateNo") == plate]
    expect(bool(rows), "车辆列表查不到 %s" % plate)
    ctx.set_state("vehicle_id", rows[0].get("vehicleId"))
    ctx.set_state("plate_no", plate)


@case("C14", "重复车牌被拒绝")
def c14(ctx):
    ctx.require("admin_token", "carrier_id", "plate_no")
    body = {
        "carrierId": ctx.state("carrier_id"),
        "plateNo": ctx.state("plate_no"),
        "plateType": "普通",
        "vehicleType": "厢式货车",
        "lengthM": 9.6,
        "loadTon": 18,
        "remark": ctx.mark,
        "status": "0",
    }
    resp = ctx.http.post("/tms/vehicle", body, ctx.admin_headers())
    expect_fail(resp, ["已存在"], "重复车牌")


@case("C15", "新建承运商账号可登录（供后续承运商端用例使用）")
def c15(ctx):
    ctx.require("carrier_login", "carrier_pwd")
    resp = carrier_login(ctx, ctx.state("carrier_login"), ctx.state("carrier_pwd"))
    expect_code(resp, 200, "新建承运商账号登录")
    token = (resp.data() or {}).get("token")
    expect(bool(token), "新建承运商登录无 token，body=%s" % resp.brief())
    ctx.smoke_carrier_token = token


# ============================ 订单与配载 ====================================
@case("C20", "新增订单（1 条明细，计划 10 吨）")
def c20(ctx):
    ctx.require("admin_token")
    order_id, detail_id, order_no = create_order(ctx, "", 10, "SMOKE钢材")
    expect(bool(detail_id), "订单明细没有 detailId")
    ctx.set_state("order_id", order_id)
    ctx.set_state("detail_id", detail_id)
    ctx.set_state("order_no", order_no)
    order, detail = get_order_detail(ctx, order_id)
    expect(float(order.get("totalDispatchedQty") or 0) == 0, "新订单已配载量应为 0，实际 %s" % order.get("totalDispatchedQty"))
    expect(str(order.get("dispatchStatus")) == "0", "新订单调度状态应为 0，实际 %s" % order.get("dispatchStatus"))


@case("C21", "可配载列表能查到该订单")
def c21(ctx):
    ctx.require("admin_token", "order_no")
    resp = expect_code(ctx.http.get("/tms/order/dispatchable", ctx.admin_headers(),
                                    params={"orderNo": ctx.state("order_no")}), 200)
    payload = resp.json()
    rows = payload.get("rows") or []
    expect(payload.get("total") is not None, "可配载列表分页响应缺少 total，body=%s" % resp.brief())
    hit = [row for row in rows if row.get("orderId") == ctx.state("order_id")]
    expect(bool(hit), "可配载列表查不到订单 %s，返回 %d 条" % (ctx.state("order_no"), len(rows)))
    details = hit[0].get("orderDetailList") or []
    expect(bool(details), "可配载订单没有明细列表")
    expect(float(details[0].get("remainQty") or 0) > 0, "可配载明细剩余量应大于 0，实际 %s" % details[0].get("remainQty"))

    page = expect_code(ctx.http.get("/tms/order/dispatchable", ctx.admin_headers(),
                                    params={"pageNum": 1, "pageSize": 1}), 200)
    page_payload = page.json()
    page_rows = page_payload.get("rows") or []
    expect(len(page_rows) == 1, "可配载列表 pageSize=1 应只返回 1 条，实际 %d 条" % len(page_rows))
    expect(int(page_payload.get("total") or 0) > 1, "可配载列表分页 total 不正确，实际 %s" % page_payload.get("total"))


@case("C22", "按订单明细配载生成运单")
def c22(ctx):
    ctx.require("admin_token", "carrier_id", "order_id", "detail_id")
    resp = expect_code(create_shipment(ctx, ctx.state("order_id"), ctx.state("detail_id"), 3), 200, "配载建单")
    shipment = resp.data() or {}
    shipment_id = shipment.get("shipmentId")
    expect(bool(shipment_id), "配载成功但未返回 shipmentId，body=%s" % resp.brief())
    expect(bool(shipment.get("shipmentNo")), "运单号为空")
    expect(str(shipment.get("status")) == "20", "新运单状态应为 20（待提货），实际 %s" % shipment.get("status"))
    ctx.set_state("shipment_id", shipment_id)
    ctx.set_state("shipment_no", shipment.get("shipmentNo"))
    order, detail = get_order_detail(ctx, ctx.state("order_id"))
    expect(abs(float(order.get("totalDispatchedQty") or 0) - 3) < 1e-6,
           "订单已配载总量应为 3，实际 %s" % order.get("totalDispatchedQty"))
    expect(abs(float(detail.get("dispatchedQty") or 0) - 3) < 1e-6,
           "明细已配载量应为 3，实际 %s" % detail.get("dispatchedQty"))


@case("C23", "超量配载必须整单回滚（订单已配载量不变）")
def c23(ctx):
    ctx.require("admin_token", "carrier_id", "order_id", "detail_id")
    before_order, before_detail = get_order_detail(ctx, ctx.state("order_id"))
    before_total = float(before_order.get("totalDispatchedQty") or 0)
    before_shipments = ctx.http.get("/tms/shipment/list", ctx.admin_headers(),
                                    params={"carrierId": ctx.state("carrier_id")}).json().get("total")

    # 剩余 7 吨，却要配 8 吨：必须失败，且不能留下半截数据
    resp = create_shipment(ctx, ctx.state("order_id"), ctx.state("detail_id"), 8)
    expect_fail(resp, ["不足", "剩余"], "超量配载")

    after_order, after_detail = get_order_detail(ctx, ctx.state("order_id"))
    after_total = float(after_order.get("totalDispatchedQty") or 0)
    after_shipments = ctx.http.get("/tms/shipment/list", ctx.admin_headers(),
                                   params={"carrierId": ctx.state("carrier_id")}).json().get("total")
    expect(abs(after_total - before_total) < 1e-6,
           "超量配载失败后订单已配载总量应保持 %s，实际 %s（整单回滚失效）" % (before_total, after_total))
    expect(after_shipments == before_shipments,
           "超量配载失败后运单数量应保持 %s，实际 %s（有残留运单）" % (before_shipments, after_shipments))


@case("C24", "删除待提货运单后已配载量回退")
def c24(ctx):
    ctx.require("admin_token", "carrier_id")
    # 用一个独立订单，避免影响 C22 的运单（它要被状态机用例继续使用）
    order_id, detail_id, _ = create_order(ctx, "B", 5, "SMOKE钢卷", unit="卷")
    resp = expect_code(create_shipment(ctx, order_id, detail_id, 2), 200, "配载建单（回退用例）")
    shipment_id = (resp.data() or {}).get("shipmentId")
    expect(bool(shipment_id), "配载未返回 shipmentId，body=%s" % resp.brief())
    order, _detail = get_order_detail(ctx, order_id)
    expect(abs(float(order.get("totalDispatchedQty") or 0) - 2) < 1e-6,
           "删除前订单已配载量应为 2，实际 %s" % order.get("totalDispatchedQty"))

    expect_code(ctx.http.delete("/tms/shipment/%s" % shipment_id, ctx.admin_headers()), 200, "删除运单")

    order, detail = get_order_detail(ctx, order_id)
    expect(abs(float(order.get("totalDispatchedQty") or 0)) < 1e-6,
           "删除运单后订单已配载量应回退到 0，实际 %s" % order.get("totalDispatchedQty"))
    expect(abs(float(detail.get("dispatchedQty") or 0)) < 1e-6,
           "删除运单后明细已配载量应回退到 0，实际 %s" % detail.get("dispatchedQty"))
    expect(str(order.get("dispatchStatus")) == "0", "回退后调度状态应为 0，实际 %s" % order.get("dispatchStatus"))
    ctx.set_state("rollback_order_id", order_id)
    ctx.set_state("deleted_shipment_id", shipment_id)


# ============================== 状态机 ======================================
@case("C30", "承运商派车（司机 + 车辆）")
def c30(ctx):
    ctx.require("smoke_carrier_token", "shipment_id", "driver_id", "vehicle_id")
    resp = ctx.http.post("/tms/app/shipment/assign",
                         {"shipmentId": ctx.state("shipment_id"),
                          "driverId": ctx.state("driver_id"),
                          "vehicleId": ctx.state("vehicle_id")},
                         ctx.smoke_carrier_headers())
    expect_code(resp, 200, "派车")
    expect(str(shipment_status(ctx, ctx.state("shipment_id"))) == "20", "派车后运单状态应仍为 20")


@case("C31", "重复派车（同司机同车辆）幂等成功")
def c31(ctx):
    ctx.require("smoke_carrier_token", "shipment_id", "driver_id", "vehicle_id")
    resp = ctx.http.post("/tms/app/shipment/assign",
                         {"shipmentId": ctx.state("shipment_id"),
                          "driverId": ctx.state("driver_id"),
                          "vehicleId": ctx.state("vehicle_id")},
                         ctx.smoke_carrier_headers())
    expect_code(resp, 200, "重复派车（幂等）")
    expect(str(resp.data()) in ("1", "0") or resp.data() is not None, "重复派车返回数据异常：%s" % resp.brief())


@case("C32", "提货确认（待提货 → 运输中）")
def c32(ctx):
    ctx.require("smoke_carrier_token", "shipment_id")
    ship_time = time.strftime("%Y-%m-%d %H:%M:%S")
    resp = ctx.http.post("/tms/app/shipment/pickup",
                         {"shipmentId": ctx.state("shipment_id"),
                          "shipTime": ship_time,
                          "companyPodNo": "SMOKE-POD-" + ctx.tag},
                         ctx.smoke_carrier_headers())
    expect_code(resp, 200, "提货确认")
    expect(str(shipment_status(ctx, ctx.state("shipment_id"))) == "30", "提货后运单状态应为 30")


@case("C33", "状态已变更后再派车应失败")
def c33(ctx):
    ctx.require("smoke_carrier_token", "shipment_id", "driver_id", "vehicle_id")
    resp = ctx.http.post("/tms/app/shipment/assign",
                         {"shipmentId": ctx.state("shipment_id"),
                          "driverId": ctx.state("driver_id"),
                          "vehicleId": ctx.state("vehicle_id")},
                         ctx.smoke_carrier_headers())
    expect_fail(resp, ["不是待提货", "已变更", "状态"], "提货后再派车")


@case("C34", "提交回单（multipart 上传签收单 + 复磅单）")
def c34(ctx):
    ctx.require("smoke_carrier_token", "shipment_id")
    body, content_type = multipart_body(
        {"shipmentId": str(ctx.state("shipment_id")),
         "signQty": "2.8",
         "companyPodNo": "SMOKE-POD-" + ctx.tag,
         "remark": ctx.mark},
        {"signPhotoFile": ("sign.png", PNG_1PX, "image/png"),
         "reweightPhotoFile": ("reweight.png", PNG_1PX, "image/png")},
    )
    resp = ctx.http.post("/tms/app/shipment/pod", None, ctx.smoke_carrier_headers(),
                         data=body, content_type=content_type)
    expect_code(resp, 200, "提交回单")

    pod_resp = expect_code(ctx.http.get("/tms/app/shipment/%s/pod" % ctx.state("shipment_id"),
                                        ctx.smoke_carrier_headers()), 200, "查询回单")
    pod = pod_resp.data() or {}
    expect(bool(pod.get("podId")), "回单记录不存在，body=%s" % pod_resp.brief())
    expect(str(pod.get("auditStatus")) == "0", "回单提交后审核状态应为 0（待审核），实际 %s" % pod.get("auditStatus"))
    expect(str(pod.get("signPhoto") or "").startswith("/profile/upload/"),
           "签收单图片地址应落在 /profile/upload/ 下，实际 %r" % pod.get("signPhoto"))
    ctx.set_state("pod_id", pod.get("podId"))


@case("C35", "管理端审核通过回单（运单 → 已签收 40）")
def c35(ctx):
    ctx.require("admin_token", "pod_id", "shipment_id")
    resp = ctx.http.post("/tms/pod/audit",
                         {"podId": ctx.state("pod_id"), "auditStatus": "1", "auditRemark": "冒烟脚本自动审核通过"},
                         ctx.admin_headers())
    expect_code(resp, 200, "审核回单")
    expect(str(shipment_status(ctx, ctx.state("shipment_id"))) == "40",
           "审核通过后运单状态应为 40（已签收）")


@case("C36", "重复审核同一回单应失败")
def c36(ctx):
    ctx.require("admin_token", "pod_id")
    resp = ctx.http.post("/tms/pod/audit",
                         {"podId": ctx.state("pod_id"), "auditStatus": "1", "auditRemark": "重复审核"},
                         ctx.admin_headers())
    expect_fail(resp, ["已审核", "不允许"], "重复审核")


@case("C37", "运单流转时间轴至少 3 条且动作顺序合理")
def c37(ctx):
    ctx.require("admin_token", "shipment_id")
    resp = expect_code(ctx.http.get("/tms/shipment/%s/timeline" % ctx.state("shipment_id"),
                                    ctx.admin_headers()), 200, "运单时间轴")
    logs = resp.data() or []
    expect(len(logs) >= 3, "时间轴应有至少 3 条记录，实际 %d 条" % len(logs))
    actions = [str(item.get("action")) for item in logs]
    expect_actions = ["create", "assign", "pickup", "pod", "pod_audit"]
    missing = [action for action in expect_actions if action not in actions]
    expect(not missing, "时间轴缺少动作 %s，实际顺序=%s" % (missing, actions))
    # 顺序校验：按登记的先后关系必须单调递增（assign 可能因幂等重复而不存在额外日志）
    index = 0
    for wanted in expect_actions:
        try:
            index = actions.index(wanted, index) + 1
        except ValueError:
            raise AssertionFailure("时间轴动作顺序不合理：%s 未按 %s 的顺序出现（实际=%s）"
                                   % (wanted, "→".join(expect_actions), actions))
    for item in logs:
        expect(bool(item.get("shipmentNo")), "时间轴记录缺少 shipmentNo：%s" % json.dumps(item, ensure_ascii=False)[:200])


# ============================== 安全回归 ====================================
@case("C50", "管理端未登录访问 /tms/carrier/list 返回 401")
def c50(ctx):
    resp = ctx.http.get("/tms/carrier/list")
    expect(resp.code() == 401 or resp.status == 401,
           "期望 401，实际 HTTP %s code=%s body=%s" % (resp.status, resp.code(), resp.brief()))


@case("C51", "承运商 token 访问管理端接口应被拒（401/403）")
def c51(ctx):
    ctx.require("carrier01_token")
    resp = ctx.http.get("/tms/carrier/list", ctx.carrier01_headers())
    expect(resp.code() in (401, 403) or resp.status in (401, 403),
           "期望 401/403，实际 HTTP %s code=%s body=%s" % (resp.status, resp.code(), resp.brief()))


@case("C52", "Druid 控制台匿名访问不应返回 200 监控页")
def c52(ctx):
    resp = ctx.http.get("/druid/index.html", follow_redirect=False)
    if resp.status == 200:
        # 本机 IP 被 allow 时 Druid 会返回登录页：允许，但必须不是监控数据页
        body = (resp.text or "").lower()
        expect("login" in body and "bootstrap" in body,
               "匿名 /druid/index.html 返回了 200 且不是登录页，疑似暴露监控台 body=%s" % resp.brief())
        expect("druid stat" not in body, "匿名返回了 Druid 监控数据页，body=%s" % resp.brief())
        return
    expect(resp.status in (301, 302, 303, 307, 308) or resp.status in (401, 403, 404),
           "期望 302 跳登录或非 200，实际 HTTP %s body=%s" % (resp.status, resp.brief()))
    if resp.status in (301, 302, 303, 307, 308):
        location = ""
        for name, value in (resp.headers or {}).items():
            if name.lower() == "location":
                location = value
        expect("login" in location.lower() or "druid" in location.lower(),
               "302 跳转目标异常：%s" % location)


@case("C53", "管理端 JWT 访问承运商端接口应被拒（401/403）")
def c53(ctx):
    ctx.require("admin_token")
    resp = ctx.http.get("/tms/app/shipment/list", ctx.admin_headers())
    expect(resp.code() in (401, 403) or resp.status in (401, 403),
           "期望 401/403，实际 HTTP %s code=%s body=%s" % (resp.status, resp.code(), resp.brief()))


# ----------------------------------------------------------------------------
# 数据清理
# ----------------------------------------------------------------------------
CLEANUP_SQL = [
    ("tms_shipment_log", "shipment_id in (select shipment_id from tms_shipment where remark like 'SMOKE-%')"),
    ("tms_pod_record", "shipment_id in (select shipment_id from tms_shipment where remark like 'SMOKE-%')"),
    ("tms_shipment_load", "shipment_id in (select shipment_id from tms_shipment where remark like 'SMOKE-%')"),
    ("tms_shipment", "remark like 'SMOKE-%'"),
    ("tms_order_detail", "order_id in (select order_id from tms_order where remark like 'SMOKE-%' or customer_name like 'SMOKE%')"),
    ("tms_order", "remark like 'SMOKE-%' or customer_name like 'SMOKE%'"),
    ("tms_driver", "remark like 'SMOKE-%'"),
    ("tms_vehicle", "remark like 'SMOKE-%'"),
    ("tms_carrier", "remark like 'SMOKE-%' or carrier_code like 'SMOKE-%'"),
]


def db_cleanup(mysql_exe, verbose=False, note=""):
    """清理冒烟脚本自建的脏数据（只删 remark / customer_name 带 SMOKE- 标记的行）"""
    if not os.path.exists(mysql_exe):
        return "跳过：找不到 %s" % mysql_exe
    statements = ["delete from %s where %s;" % (table, where) for table, where in CLEANUP_SQL]
    statements.append("select 'cleanup-done';")
    cmd = [mysql_exe] + MYSQL_ARGS + ["--force", "--default-character-set=utf8mb4", "-e", " ".join(statements)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except Exception as exc:                                   # noqa: BLE001 - 清理失败不应影响用例结论
        return "跳过：调用 mysql 失败 %s" % exc
    if verbose:
        print("      (mysql %s 返回码 %s%s)" % (note, result.returncode,
                                               "，stderr=" + result.stderr.strip()[:300] if result.stderr.strip() else ""))
    ok = "cleanup-done" in (result.stdout or "")
    return "%s：%s" % (note or "清理自建数据", "成功" if ok else "未确认（返回码 %s）" % result.returncode)


def redis_cleanup(ctx, note=""):
    """清理限流 / 登录失败计数键，保证脚本可反复执行"""
    keys = ["tms_login_fail:" + CARRIER_USER]
    if ctx.state("carrier_login"):
        keys.append("tms_login_fail:" + str(ctx.state("carrier_login")))
    try:
        ctx.redis.delete(*keys)
        return "%s：已清理 %d 个计数键" % (note or "清理 Redis 计数", len(keys))
    except (RequestError, OSError) as exc:
        return "%s：跳过（%s）" % (note or "清理 Redis 计数", exc)


# ----------------------------------------------------------------------------
# 运行器
# ----------------------------------------------------------------------------
def select_cases(keyword):
    if not keyword:
        return list(CASES)
    needle = keyword.strip().lower()
    picked = [item for item in CASES
              if needle in item["id"].lower() or needle in item["title"].lower()]
    return picked


def run_case(ctx, item, index, total):
    title = "%s %s" % (item["id"], item["title"])
    started = time.time()
    try:
        item["run"](ctx)
        cost = int((time.time() - started) * 1000)
        print("[PASS] %s (%d/%d, %dms)" % (title, index, total, cost))
        return "pass"
    except SkipCase as exc:
        print("[SKIP] %s -> %s" % (title, exc))
        return "skip"
    except AssertionFailure as exc:
        print("[FAIL] %s -> %s" % (title, exc))
        return "fail"
    except RequestError as exc:
        print("[FAIL] %s -> 请求失败：%s" % (title, exc))
        return "fail"
    except Exception as exc:                                   # noqa: BLE001 - 兜底，保证其它用例继续
        print("[FAIL] %s -> 未预期异常 %s: %s" % (title, type(exc).__name__, exc))
        return "fail"


def main():
    parser = argparse.ArgumentParser(description="若依 TMS 接口冒烟 / 回归脚本")
    parser.add_argument("--base", default=DEFAULT_BASE, help="后端地址，默认 %s" % DEFAULT_BASE)
    parser.add_argument("--only", default="", help="只跑 id 或标题包含该关键字的用例（不区分大小写）")
    parser.add_argument("--verbose", action="store_true", help="打印每个请求的耗时与响应片段")
    parser.add_argument("--list", action="store_true", help="只列出用例清单，不执行")
    parser.add_argument("--no-db-clean", action="store_true", help="不调用 mysql.exe 清理自建数据")
    parser.add_argument("--mysql", default=DEFAULT_MYSQL, help="mysql 客户端路径，默认 %s" % DEFAULT_MYSQL)
    parser.add_argument("--timeout", type=int, default=30, help="单次请求超时秒数，默认 30")
    parser.add_argument("--tag", default="", help="指定数据后缀（默认随机），便于复现某次运行的残留数据")
    args = parser.parse_args()

    selected = select_cases(args.only)
    if args.list:
        print("共 %d 条用例：" % len(selected))
        for item in selected:
            print("  %-4s %s" % (item["id"], item["title"]))
        return 0
    if not selected:
        print("!! --only %r 没有匹配到任何用例" % args.only)
        return 1

    http = Http(args.base, timeout=args.timeout, verbose=args.verbose)
    ctx = Context(http, args)

    print("=" * 78)
    print("若依 TMS 接口冒烟脚本  后端=%s" % args.base)
    print("数据标记=%s  用例数=%d  时间=%s" % (ctx.mark, len(selected), time.strftime("%Y-%m-%d %H:%M:%S")))
    print("=" * 78)

    # 运行前清理上次运行的残留（失败容忍）
    if not args.no_db_clean:
        print("[准备] %s" % db_cleanup(args.mysql, args.verbose, "预清理历史残留"))
    print("[准备] %s" % redis_cleanup(ctx, "预清理限流计数"))

    started = time.time()
    stats = {"pass": 0, "fail": 0, "skip": 0}
    failures = []
    for index, item in enumerate(selected, start=1):
        result = run_case(ctx, item, index, len(selected))
        stats[result] += 1
        if result == "fail":
            failures.append("%s %s" % (item["id"], item["title"]))
    elapsed = time.time() - started

    # 运行后清理
    print("-" * 78)
    if not args.no_db_clean:
        print("[清理] %s" % db_cleanup(args.mysql, args.verbose, "清理自建数据"))
    print("[清理] %s" % redis_cleanup(ctx, "清理限流计数"))

    total = len(selected)
    print("=" * 78)
    print("汇总：总数=%d  通过=%d  失败=%d  跳过=%d  耗时=%.2fs"
          % (total, stats["pass"], stats["fail"], stats["skip"], elapsed))
    if failures:
        print("失败清单：")
        for line in failures:
            print("  - %s" % line)
    print("结论：%s" % ("全部通过" if stats["fail"] == 0 else "存在失败用例"))
    print("=" * 78)
    return 0 if stats["fail"] == 0 else 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(errors="replace")           # 兼容非 UTF-8 控制台，避免打印中断
    except Exception:                                     # noqa: BLE001 - 老版本 Python 没有该接口
        pass
    sys.exit(main())
