/**
 * 管理端用户身份与权限：工作台不再复用 .admin_token，而是验证浏览器带来的
 * Admin-Token，再以该用户自己的身份向 /getInfo 取权限。
 */
export class UserAuthError extends Error {
  constructor(message, statusCode = 401) {
    super(message);
    this.name = 'UserAuthError';
    this.statusCode = statusCode;
  }
}

function readCookie(header, name) {
  const text = String(header || '');
  for (const part of text.split(';')) {
    const index = part.indexOf('=');
    if (index < 0) continue;
    if (part.slice(0, index).trim() !== name) continue;
    const raw = part.slice(index + 1).trim();
    try {
      return decodeURIComponent(raw);
    } catch {
      return raw;
    }
  }
  return '';
}

export class UserAuth {
  constructor({ config, logger = console, fetchImpl = fetch }) {
    this.baseUrl = config.tms.baseUrl;
    this.logger = logger;
    this.fetchImpl = fetchImpl;
  }

  tokenFromRequest(req) {
    const authorization = String(req.headers?.authorization || '').trim();
    const match = /^Bearer\s+(.+)$/i.exec(authorization);
    if (match) return match[1].trim();
    return readCookie(req.headers?.cookie, 'Admin-Token');
  }

  async authenticate(req) {
    const token = this.tokenFromRequest(req);
    if (!token) throw new UserAuthError('未登录：请先登录 TMS 管理端', 401);

    let response;
    try {
      response = await this.fetchImpl(`${this.baseUrl}/getInfo`, {
        headers: { Authorization: `Bearer ${token}`, Accept: 'application/json' },
        signal: AbortSignal.timeout(8000),
      });
    } catch (err) {
      throw new UserAuthError(`无法验证登录状态：${err?.message || err}`, 503);
    }

    let json;
    try {
      json = await response.json();
    } catch {
      throw new UserAuthError(`登录校验返回非 JSON（HTTP ${response.status}）`, 502);
    }
    if (response.status === 401 || json.code === 401) {
      throw new UserAuthError('登录状态已失效，请重新登录 TMS 管理端', 401);
    }
    if (!response.ok || json.code !== 200 || !json.user) {
      throw new UserAuthError(json.msg || '登录校验失败', 403);
    }

    const permissions = Array.isArray(json.permissions) ? json.permissions : [];
    return {
      token,
      userId: json.user.userId,
      userName: json.user.userName || '',
      nickName: json.user.nickName || json.user.userName || '',
      roles: Array.isArray(json.roles) ? json.roles : [],
      permissions,
      isAdmin: permissions.includes('*:*:*'),
    };
  }

  hasPermission(user, permission) {
    return Boolean(user?.permissions?.includes('*:*:*') || user?.permissions?.includes(permission));
  }

  canUseWorkbench(user) {
    return this.hasPermission(user, 'tms:agent:use');
  }

  publicUser(user) {
    return {
      userId: user.userId,
      userName: user.userName,
      nickName: user.nickName,
      roles: user.roles,
      permissions: user.permissions,
    };
  }
}
