#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""跨模型调用小工具（OpenAI 兼容中转）。

用法：
  python tools/llm_relay.py --list
  python tools/llm_relay.py --model cn:kimi-k3-1 --prompt-file tmp/p.txt [--out tmp/o.md]
  python tools/llm_relay.py --model cn:glm-5.4 --prompt "你的问题" --max-tokens 2000

配置文件：<repo>/.llm-relay.json  =>  {"baseUrl": "...", "apiKey": "..."}
密钥只从配置文件读取，不接受命令行传入，避免进入 shell history / 对话记录。
"""
import argparse
import json
import os
import sys
import time
import urllib.request
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG_PATH = os.path.join(ROOT, ".llm-relay.json")


def load_cfg():
    if not os.path.exists(CFG_PATH):
        sys.exit("缺少配置文件 %s" % CFG_PATH)
    with open(CFG_PATH, "r", encoding="utf-8-sig") as f:
        cfg = json.load(f)
    base = (cfg.get("baseUrl") or "").rstrip("/")
    key = cfg.get("apiKey") or ""
    if not base or not key:
        sys.exit("配置文件缺少 baseUrl 或 apiKey")
    return base, key


def http_json(url, key, payload=None, timeout=300):
    data = None
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        sys.exit("HTTP %s: %s" % (e.code, body[:800]))
    except Exception as e:
        sys.exit("请求失败: %s" % e)
    return json.loads(body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="列出可用模型")
    ap.add_argument("--model", help="模型 id，例如 cn:kimi-k3-1")
    ap.add_argument("--prompt", help="提示词正文")
    ap.add_argument("--prompt-file", help="提示词文件（UTF-8）")
    ap.add_argument("--system", default="", help="系统提示词")
    ap.add_argument("--max-tokens", type=int, default=8000)
    ap.add_argument("--temperature", type=float, default=0.2)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--out", help="把回答写到此文件")
    args = ap.parse_args()

    base, key = load_cfg()

    if args.list:
        r = http_json(base + "/models", key, timeout=60)
        for m in r.get("data", []):
            print(m.get("id"))
        return

    prompt = args.prompt
    if args.prompt_file:
        with open(args.prompt_file, "r", encoding="utf-8") as f:
            prompt = f.read()
    if not prompt:
        sys.exit("必须提供 --prompt 或 --prompt-file")
    if not args.model:
        sys.exit("必须提供 --model")

    messages = []
    if args.system:
        messages.append({"role": "system", "content": args.system})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": args.model,
        "messages": messages,
        "max_tokens": args.max_tokens,
        "temperature": args.temperature,
        "stream": False,
    }
    t0 = time.time()
    r = http_json(base + "/chat/completions", key, payload, timeout=args.timeout)
    cost = time.time() - t0
    choices = r.get("choices") or []
    text = (choices[0].get("message", {}) or {}).get("content", "") if choices else ""
    usage = r.get("usage", {})
    footer = "\n\n---\n[model=%s  %.1fs  tokens in/out=%s/%s]\n" % (
        args.model, cost, usage.get("prompt_tokens"), usage.get("completion_tokens"))
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + footer)
        print("written: %s (%d chars)" % (args.out, len(text)))
    else:
        sys.stdout.write(text + footer)


if __name__ == "__main__":
    main()
