#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开发期取管理端 JWT 的小工具：读验证码答案（Redis）→ 调 /login → 写 .admin_token。

用法：
  python tools/admin_login.py                  # 默认 admin/admin123 @ http://127.0.0.1:8082
  python tools/admin_login.py --json           # 只打印 token（便于脚本消费）
  python tools/admin_login.py --user admin --pwd admin123 --base http://127.0.0.1:8082

说明：若依的验证码答案存在 Redis（key=captcha_codes:<uuid>，数学验证码形如 "1+2=?@3"，
取 '@' 之后的部分）。仅用于本地开发联调，生产环境验证码应保持开启且不可绕过。
"""
import argparse
import json
import os
import socket
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOKEN_FILE = os.path.join(ROOT, ".admin_token")


def resp_cmd(host, port, *args, timeout=5):
    """最小 RESP 客户端（只支持单条命令），避免依赖 redis-py。"""
    payload = ("*%d\r\n" % len(args)).encode()
    for a in args:
        b = a.encode("utf-8")
        payload += b"$%d\r\n" % len(b) + b + b"\r\n"
    s = socket.create_connection((host, port), timeout=timeout)
    try:
        s.sendall(payload)
        buf = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
            if buf.endswith(b"\r\n") and (b"\r\n" in buf):
                # 简单判断：类型行 + 数据行已到齐
                if buf.startswith(b"$"):
                    try:
                        n = int(buf.split(b"\r\n", 1)[0][1:])
                    except ValueError:
                        break
                    if n == -1:
                        break
                    if len(buf.split(b"\r\n", 1)[1]) >= n:
                        break
                else:
                    break
        return buf
    finally:
        s.close()


def redis_get(host, port, key):
    raw = resp_cmd(host, port, "GET", key)
    if not raw.startswith(b"$"):
        return None
    parts = raw.split(b"\r\n", 1)
    n = int(parts[0][1:])
    if n == -1:
        return None
    return parts[1][:n].decode("utf-8", "replace")


def http_post_json(url, body, timeout=15):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json;charset=UTF-8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def http_get_json(url, timeout=15):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8082")
    ap.add_argument("--user", default="admin")
    ap.add_argument("--pwd", default="admin123")
    ap.add_argument("--redis-host", default="127.0.0.1")
    ap.add_argument("--redis-port", type=int, default=6379)
    ap.add_argument("--json", action="store_true", help="只输出 token 本身")
    args = ap.parse_args()

    cap = http_get_json(args.base + "/captchaImage")
    uuid = cap.get("uuid")
    enabled = bool(cap.get("captchaEnabled"))
    code = ""

    if enabled:
        raw = redis_get(args.redis_host, args.redis_port, "captcha_codes:" + uuid)
        if raw is None:
            sys.exit("Redis 里找不到验证码答案 captcha_codes:%s（Redis 未启动？）" % uuid)
        val = raw.strip()
        if val.startswith('"') and val.endswith('"'):
            val = json.loads(val)
        # 数学验证码："1+2=?@3" -> 取 @ 之后
        code = val.split("@")[-1] if "@" in val else val
    else:
        uuid = ""

    body = {"username": args.user, "password": args.pwd, "code": code, "uuid": uuid}
    r = http_post_json(args.base + "/login", body)
    if r.get("code") != 200 or not r.get("token"):
        sys.exit("登录失败: %s" % json.dumps(r, ensure_ascii=False)[:300])
    token = r["token"]
    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        f.write(token)
    if args.json:
        print(token)
    else:
        print("登录成功：user=%s token=%s..." % (args.user, token[:24]))
        print("已写入 %s" % TOKEN_FILE)


if __name__ == "__main__":
    main()
