import { AsyncLocalStorage } from 'node:async_hooks';

const userTokenContext = new AsyncLocalStorage();

/** 在本次调用链里使用当前登录用户的 Admin-Token 调 TMS，而不是工作台的管理员 token。 */
export function runWithUserToken(token, fn) {
  return userTokenContext.run(token, fn);
}

export class TmsError extends Error {
  constructor(message, { status, code, path, payload } = {}) {
    super(message);
    this.name = 'TmsError';
    this.status = status;
    this.code = code;
    this.path = path;
    this.payload = payload;
  }
}

function buildQuery(query) {
  if (!query) return '';
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue;
    if (Array.isArray(value)) params.set(key, value.join(','));
    else params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `?${text}` : '';
}

/**
 * TMS 后端客户端：统一处理鉴权、401 续期、非 200 业务码、网络重试。
 * 管理端走 JWT，承运商端走 /tms/app 的 Bearer 令牌。
 */
export class TmsClient {
  constructor({ config, auth, logger = console }) {
    this.config = config;
    this.auth = auth;
    this.logger = logger;
    this.baseUrl = config.tms.baseUrl;
  }

  async admin(path, { method = 'GET', query, body, timeoutMs } = {}) {
    return this.#request('admin', path, { method, query, body, timeoutMs });
  }

  async app(carrierId, path, { method = 'GET', query, body, timeoutMs } = {}) {
    return this.#request('app', path, { method, query, body, carrierId, timeoutMs });
  }

  /** 列表接口：返回 { rows, total } */
  async adminRows(path, query) {
    const result = await this.admin(path, { query });
    return { rows: result.rows || [], total: Number(result.total || 0) };
  }

  /** 详情接口：返回 data */
  async adminData(path, query) {
    const result = await this.admin(path, { query });
    return result.data;
  }

  async appData(carrierId, path, query) {
    const result = await this.app(carrierId, path, { query });
    return result.data;
  }

  async ping() {
    const startedAt = Date.now();
    await this.admin('/tms/order/list', { query: { pageNum: 1, pageSize: 1 }, timeoutMs: 8000 });
    return { ok: true, latencyMs: Date.now() - startedAt };
  }

  async #request(kind, path, { method = 'GET', query, body, carrierId, timeoutMs } = {}) {
    const url = `${this.baseUrl}${path}${buildQuery(query)}`;
    const attempts = 2;
    let lastError;
    const scopedUserToken = kind === 'admin' ? userTokenContext.getStore() : null;
    for (let attempt = 1; attempt <= attempts; attempt += 1) {
      const token = kind === 'admin' ? scopedUserToken || await this.auth.adminToken() : await this.auth.appToken(carrierId);
      const headers = { Accept: 'application/json' };
      if (token) headers.Authorization = `Bearer ${token}`;
      if (body !== undefined) headers['Content-Type'] = 'application/json;charset=UTF-8';
      try {
        const response = await fetch(url, {
          method,
          headers,
          body: body === undefined ? undefined : JSON.stringify(body),
          signal: AbortSignal.timeout(timeoutMs || this.config.policy.toolTimeoutMs),
        });
        const text = await response.text();
        let json;
        try {
          json = text ? JSON.parse(text) : {};
        } catch {
          throw new TmsError(`${path} 返回非 JSON（HTTP ${response.status}）：${text.slice(0, 120)}`, {
            status: response.status,
            path,
          });
        }
        if (response.status === 401 || json.code === 401) {
          if (scopedUserToken) {
            throw new TmsError('登录状态已失效，请重新登录 TMS 管理端', { status: 401, path });
          }
          if (kind === 'admin') this.auth.invalidateAdmin();
          else this.auth.invalidateApp(carrierId);
          if (attempt < attempts) continue;
          throw new TmsError('登录态失效且自动续期失败，请检查后端账号配置', { status: 401, path });
        }
        if (!response.ok) {
          throw new TmsError(json.msg || `${path} 请求失败（HTTP ${response.status}）`, {
            status: response.status,
            code: json.code,
            path,
            payload: json,
          });
        }
        if (json.code !== undefined && json.code !== 200) {
          throw new TmsError(json.msg || `业务失败（code=${json.code}）`, {
            code: json.code,
            path,
            payload: json,
          });
        }
        return json;
      } catch (err) {
        lastError = err;
        const retryable = !(err instanceof TmsError) || err.status >= 500 || (err.status === 401 && !scopedUserToken);
        if (attempt < attempts && retryable) {
          await new Promise((resolve) => setTimeout(resolve, 500));
          continue;
        }
        break;
      }
    }
    if (lastError instanceof TmsError) throw lastError;
    const detail = lastError?.cause?.code || lastError?.message || '未知错误';
    throw new TmsError(`无法连接 TMS 后端（${this.baseUrl}）：${detail}`, { path });
  }
}
