/**
 * 工具注册表：工具定义（JSON Schema）+ 权限闸门 + 超时 + 结果裁剪 + 审计。
 *
 * 对应 DSH 的 `dsh-tools` 层：ToolDefinition 注册、guard（权限/参数）、executor（执行与超时）。
 * 这里刻意保持小：不做插件热加载，只把“模型能调用的能力”变成可审计的清单。
 */

export class ToolRegistry {
  constructor({ timeoutMs = 30000, maxResultChars = 12000, onAudit = null, logger = console } = {}) {
    this.tools = new Map();
    this.timeoutMs = timeoutMs;
    this.maxResultChars = maxResultChars;
    this.onAudit = onAudit;
    this.logger = logger;
  }

  register(definition) {
    const { name, description, parameters, handler, permission = 'read', requiredPermissions = [] } = definition;
    if (!/^[a-z][a-z0-9_]{1,48}$/.test(name || '')) {
      throw new Error(`工具名不合法：${name}`);
    }
    if (this.tools.has(name)) throw new Error(`工具重复注册：${name}`);
    if (!description || !handler) throw new Error(`工具 ${name} 缺少 description 或 handler`);
    if (!parameters || parameters.type !== 'object') throw new Error(`工具 ${name} 的 parameters 必须是 object schema`);
    if (!['read', 'write'].includes(permission)) throw new Error(`工具 ${name} 的 permission 只能是 read/write`);
    if (!Array.isArray(requiredPermissions) || requiredPermissions.some((item) => typeof item !== 'string' || !item)) {
      throw new Error(`工具 ${name} 的 requiredPermissions 必须是非空字符串数组`);
    }
    this.tools.set(name, {
      name,
      label: definition.label || name,
      description,
      parameters,
      handler,
      permission,
      requiredPermissions: [...new Set(requiredPermissions)],
      timeoutMs: definition.timeoutMs || this.timeoutMs,
      category: definition.category || 'general',
    });
  }

  get(name) {
    return this.tools.get(name);
  }

  list(permissions) {
    const items = [...this.tools.values()].filter((tool) => permissions === undefined || this.#allowed(tool, permissions));
    return items.map((t) => ({
      name: t.name,
      label: t.label,
      description: t.description,
      permission: t.permission,
      category: t.category,
      requiredPermissions: t.requiredPermissions,
      parameters: t.parameters,
    }));
  }

  openaiTools(permissions) {
    return [...this.tools.values()]
      .filter((tool) => permissions === undefined || this.#allowed(tool, permissions))
      .map((t) => ({
      type: 'function',
      function: { name: t.name, description: t.description, parameters: t.parameters },
    }));
  }

  /**
   * @param {string} name
   * @param {object} args 模型给出的参数
   * @param {{mode: string, sessionId?: string, runId?: string, callId?: string}} ctx
   */
  async execute(name, args, ctx = {}) {
    const tool = this.tools.get(name);
    const started = Date.now();
    if (!tool) {
      return this.#finish(name, args, ctx, started, { ok: false, error: `未知工具：${name}` });
    }
    if (!this.#allowed(tool, ctx.permissions)) {
      const missing = (tool.requiredPermissions || []).filter((item) => !(ctx.permissions || []).includes(item));
      return this.#finish(name, args, ctx, started, {
        ok: false,
        error: `无权限执行工具「${tool.label}」：缺少权限 ${missing.join('、') || '（未登录）'}`,
      });
    }
    if (tool.permission === 'write' && ctx.mode !== 'auto') {
      return this.#finish(name, args, ctx, started, {
        ok: false,
        error: '当前会话是只读模式，写操作已被拦截。请把执行模式切换为「全自动执行」后重试。',
      });
    }
    if (args !== undefined && (args === null || typeof args !== 'object' || Array.isArray(args))) {
      return this.#finish(name, args, ctx, started, { ok: false, error: '工具参数必须是 JSON 对象' });
    }

    try {
      const data = await this.#withTimeout(Promise.resolve(tool.handler(args || {}, ctx)), tool.timeoutMs);
      const shrunk = shrink(data, this.maxResultChars);
      return this.#finish(name, args, ctx, started, { ok: true, data: shrunk.value, truncated: shrunk.truncated });
    } catch (err) {
      const message = err?.name === 'ToolTimeoutError' ? `工具执行超时（${tool.timeoutMs}ms）` : err?.message || String(err);
      this.logger.warn?.(`[tool] ${name} 失败：${message}`);
      return this.#finish(name, args, ctx, started, { ok: false, error: message });
    }
  }

  #finish(name, args, ctx, started, result) {
    const record = {
      tool: name,
      args: args || {},
      ok: Boolean(result.ok),
      error: result.error || null,
      durationMs: Date.now() - started,
      sessionId: ctx.sessionId,
      runId: ctx.runId,
      callId: ctx.callId,
      mode: ctx.mode,
      userId: ctx.userId,
      userName: ctx.userName,
      at: new Date().toISOString(),
    };
    // 只对写操作与失败调用记审计，避免只读查询把审计文件刷爆
    if (this.onAudit && (result.ok === false || this.tools.get(name)?.permission === 'write')) {
      try {
        this.onAudit(record);
      } catch (err) {
        this.logger.warn?.(`[audit] 写入失败：${err.message}`);
      }
    }
    return { ...result, durationMs: record.durationMs };
  }

  #allowed(tool, permissions) {
    if (!tool.requiredPermissions?.length) return true;
    if (!Array.isArray(permissions)) return false;
    if (permissions.includes('*:*:*')) return true;
    return tool.requiredPermissions.every((permission) => permissions.includes(permission));
  }

  #withTimeout(promise, ms) {
    let timer;
    const timeout = new Promise((_, reject) => {
      timer = setTimeout(() => {
        const err = new Error(`工具执行超时（${ms}ms）`);
        err.name = 'ToolTimeoutError';
        reject(err);
      }, ms);
    });
    return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
  }
}

/** 把过大的工具结果裁成模型/界面能承受的大小，并明确标注被截断 */
export function shrink(value, maxChars) {
  if (value === undefined || value === null) return { value: value ?? null, truncated: false };
  let text;
  try {
    text = JSON.stringify(value);
  } catch {
    return { value: { _note: '结果无法序列化' }, truncated: true };
  }
  if (text.length <= maxChars) return { value, truncated: false };

  if (Array.isArray(value)) {
    const kept = [];
    for (const item of value) {
      kept.push(item);
      if (JSON.stringify(kept).length > maxChars * 0.8) {
        kept.pop();
        break;
      }
    }
    return {
      value: {
        _truncated: true,
        _note: `结果过长，仅返回前 ${kept.length}/${value.length} 条；如需更多请缩小查询范围`,
        items: kept,
      },
      truncated: true,
    };
  }

  if (value && typeof value === 'object') {
    const keys = Object.keys(value);
    const kept = {};
    let size = 0;
    for (const key of keys) {
      const piece = JSON.stringify({ [key]: value[key] });
      if (size + piece.length > maxChars * 0.8) break;
      kept[key] = value[key];
      size += piece.length;
    }
    return {
      value: { _truncated: true, _note: `结果过长，仅保留前 ${Object.keys(kept).length}/${keys.length} 个字段`, ...kept },
      truncated: true,
    };
  }

  return { value: { _truncated: true, _note: text.slice(0, Math.floor(maxChars * 0.7)) }, truncated: true };
}
