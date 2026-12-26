import net from 'node:net';
import fs from 'node:fs/promises';

/**
 * 最小 RESP 客户端：只支持单条命令，用来读若依的验证码答案。
 * 不引第三方依赖（与 tools/admin_login.py 同样的思路）。
 */
export function redisCommand(host, port, args, timeout = 4000) {
  return new Promise((resolve, reject) => {
    const socket = net.createConnection({ host, port });
    let buffer = '';
    let settled = false;
    const timer = setTimeout(() => {
      finish(new Error(`Redis ${host}:${port} 响应超时`));
    }, timeout);

    const finish = (err, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      socket.destroy();
      if (err) reject(err);
      else resolve(value);
    };

    socket.setEncoding('utf8');
    socket.on('connect', () => {
      let payload = `*${args.length}\r\n`;
      for (const arg of args) {
        const text = String(arg);
        payload += `$${Buffer.byteLength(text)}\r\n${text}\r\n`;
      }
      socket.write(payload);
    });
    socket.on('data', (chunk) => {
      buffer += chunk;
      try {
        const parsed = parseResp(buffer);
        if (parsed) finish(null, parsed.value);
      } catch (err) {
        finish(err);
      }
    });
    socket.on('error', (err) => finish(new Error(`Redis 连接失败：${err.message}`)));
  });
}

function parseResp(text) {
  const eol = text.indexOf('\r\n');
  if (eol < 0) return null;
  const type = text[0];
  const head = text.slice(1, eol);
  const rest = text.slice(eol + 2);
  if (type === '+') return { value: head };
  if (type === '-') throw new Error(`Redis 返回错误：${head}`);
  if (type === ':') return { value: Number(head) };
  if (type === '$') {
    const length = Number(head);
    if (length < 0) return { value: null };
    const end = rest.indexOf('\r\n');
    if (rest.length < length) return null;
    return { value: rest.slice(0, length) };
  }
  if (type === '*') {
    const count = Number(head);
    if (count <= 0) return { value: [] };
    const items = [];
    let cursor = rest;
    for (let i = 0; i < count; i += 1) {
      const item = parseResp(cursor);
      if (!item) return null;
      items.push(item.value);
      const consumed = respLength(cursor);
      cursor = cursor.slice(consumed);
    }
    return { value: items };
  }
  throw new Error('无法解析 Redis 响应');
}

function respLength(text) {
  // 只用于数组解析，粗略计算已消费长度：逐条重解析
  const eol = text.indexOf('\r\n');
  const type = text[0];
  const head = text.slice(1, eol);
  const lineLength = eol + 2;
  if (type === '$') {
    const length = Number(head);
    return length < 0 ? lineLength : lineLength + length + 2;
  }
  if (type === '+') return lineLength;
  if (type === ':') return lineLength;
  if (type === '-') return lineLength;
  if (type === '*') {
    let cursor = lineLength;
    for (let i = 0; i < Number(head); i += 1) cursor += respLength(text.slice(cursor));
    return cursor;
  }
  return text.length;
}

export async function redisGet(host, port, key) {
  return redisCommand(host, port, ['GET', key]);
}

/**
 * 令牌管理：
 * - 管理端 JWT 优先读 `.admin_token`，401 时用“验证码答案 + 登录”自动续期；
 * - 承运商令牌按 carrierId 缓存，走 /tms/app/login。
 */
export class AuthManager {
  constructor({ config, logger = console }) {
    this.config = config;
    this.logger = logger;
    this.admin = null;
    this.adminFile = config.tms.admin.tokenFile;
    this.app = new Map();
  }

  async init() {
    try {
      const token = (await fs.readFile(this.adminFile, 'utf8')).trim();
      if (token) this.admin = { token, expiresAt: Date.now() + 30 * 60 * 1000 };
    } catch {
      /* 没有令牌文件时首次请求再登录 */
    }
  }

  async adminToken(force = false) {
    if (!force && this.admin && this.admin.expiresAt > Date.now()) return this.admin.token;
    return this.adminLogin();
  }

  async adminLogin() {
    const { baseUrl, admin, redis } = this.config.tms;
    // 若依的验证码接口是 GET，只能取到 uuid + 图片；验证码答案从 Redis 读取。
    const captcha = await this.#get(`${baseUrl}/captchaImage`);
    const enabled = Boolean(captcha?.captchaEnabled);
    let code = '';
    let uuid = '';
    if (enabled) {
      uuid = captcha.uuid;
      const cached = await redisGet(redis.host, redis.port, `captcha_codes:${uuid}`);
      if (cached == null) {
        throw new Error(`Redis 中找不到验证码答案（captcha_codes:${uuid}），请确认 Redis 已启动`);
      }
      let value = String(cached).trim();
      if (value.startsWith('"') && value.endsWith('"')) {
        try {
          value = JSON.parse(value);
        } catch {
          /* 保持原值 */
        }
      }
      code = value.includes('@') ? value.split('@').pop() : value;
    }
    const response = await this.#post(`${baseUrl}/login`, {
      username: admin.username,
      password: admin.password,
      code,
      uuid,
    });
    if (response.code !== 200 || !response.token) {
      throw new Error(`管理端登录失败：${response.msg || '未知原因'}`);
    }
    this.admin = { token: response.token, expiresAt: Date.now() + 30 * 60 * 1000 };
    await fs.writeFile(this.adminFile, response.token, 'utf8').catch(() => {});
    return response.token;
  }

  invalidateAdmin() {
    this.admin = null;
  }

  carrierConfig(carrierId) {
    const id = Number(carrierId);
    const carrier = this.config.tms.carriers.find((item) => Number(item.carrierId) === id);
    if (!carrier) {
      throw new Error(
        `未配置承运商 ${carrierId} 的登录账号（当前可用：${this.config.tms.carriers.map((c) => c.carrierId).join(', ')}）`,
      );
    }
    return carrier;
  }

  async appToken(carrierId, force = false) {
    const id = Number(carrierId);
    const cached = this.app.get(id);
    if (!force && cached && cached.expiresAt > Date.now()) return cached.token;
    return this.appLogin(id);
  }

  async appLogin(carrierId) {
    const carrier = this.carrierConfig(carrierId);
    const response = await this.#post(`${this.config.tms.baseUrl}/tms/app/login`, {
      username: carrier.username,
      password: carrier.password,
    });
    if (response.code !== 200 || !response.data?.token) {
      throw new Error(`承运商「${carrier.carrierName}」登录失败：${response.msg || '未知原因'}`);
    }
    const token = response.data.token;
    this.app.set(Number(carrierId), { token, expiresAt: Date.now() + 6 * 60 * 60 * 1000 });
    return token;
  }

  invalidateApp(carrierId) {
    this.app.delete(Number(carrierId));
  }

  async #post(url, body) {
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json;charset=UTF-8' },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(15000),
    });
    const text = await response.text();
    try {
      return JSON.parse(text);
    } catch {
      throw new Error(`${url} 返回了非 JSON 响应（HTTP ${response.status}）：${text.slice(0, 160)}`);
    }
  }

  async #get(url) {
    const response = await fetch(url, { signal: AbortSignal.timeout(15000) });
    const text = await response.text();
    try {
      return JSON.parse(text);
    } catch {
      throw new Error(`${url} 返回了非 JSON 响应（HTTP ${response.status}）：${text.slice(0, 160)}`);
    }
  }
}
