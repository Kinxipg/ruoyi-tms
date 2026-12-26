import crypto from 'node:crypto';

function shortId() {
  return `apr_${Date.now().toString(36)}${crypto.randomBytes(3).toString('hex')}`;
}

function secretMatches(expected, actual) {
  if (typeof expected !== 'string' || typeof actual !== 'string' || !expected) return false;
  const a = Buffer.from(expected, 'utf8');
  const b = Buffer.from(actual, 'utf8');
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

/**
 * 写操作人工审批：每次写工具调用都要生成一张待确认单。
 * 用户必须在界面里核对、可以修改参数，并输入授权密钥后才能继续。
 */
export class ApprovalManager {
  constructor({ secret = '', timeoutMs = 300000, onAudit = null, logger = console } = {}) {
    this.secret = secret;
    this.timeoutMs = timeoutMs;
    this.onAudit = onAudit;
    this.logger = logger;
    this.pending = new Map();
  }

  get pendingCount() {
    return this.pending.size;
  }

  create({ runId, sessionId, callId, actorId, userName, name, label, description, args, step }) {
    const id = shortId();
    let resolve;
    const promise = new Promise((done) => {
      resolve = done;
    });
    const expiresAt = new Date(Date.now() + this.timeoutMs).toISOString();
    const entry = {
      id,
      runId,
      sessionId,
      callId,
      actorId,
      userName,
      name,
      label: label || name,
      description: description || '',
      args: args || {},
      step,
      status: 'pending',
      createdAt: new Date().toISOString(),
      expiresAt,
      resolve,
    };
    entry.timer = setTimeout(() => {
      this.#finish(id, { approved: false, error: '授权等待超时，操作未执行', reason: 'timeout' });
    }, this.timeoutMs);
    this.pending.set(id, entry);
    return { id, promise, expiresAt };
  }

  decide(id, actor, body = {}) {
    const entry = this.pending.get(id);
    if (!entry) return { ok: false, statusCode: 404, error: '审批单不存在或已过期' };
    if (String(entry.actorId) !== String(actor?.userId)) {
      return { ok: false, statusCode: 403, error: '只能由发起该操作的账号本人确认' };
    }
    if (body.approve === true) {
      if (!secretMatches(this.secret, body.key)) {
        return { ok: false, statusCode: 400, error: '授权密钥不正确' };
      }
      let args = entry.args;
      if (body.args !== undefined) {
        if (!body.args || typeof body.args !== 'object' || Array.isArray(body.args)) {
          return { ok: false, statusCode: 400, error: '修改后的参数必须是 JSON 对象' };
        }
        args = body.args;
      }
      this.#finish(id, { approved: true, args, error: null, reason: 'approved' });
      return { ok: true, statusCode: 200, status: 'approved', approvalId: id };
    }
    if (body.approve === false) {
      this.#finish(id, { approved: false, error: '用户拒绝授权，操作未执行', reason: 'rejected' });
      return { ok: true, statusCode: 200, status: 'rejected', approvalId: id };
    }
    return { ok: false, statusCode: 400, error: '缺少 approve=true/false' };
  }

  cancelRun(runId, reason = '任务已取消') {
    for (const entry of [...this.pending.values()]) {
      if (entry.runId === runId) {
        this.#finish(entry.id, { approved: false, error: `${reason}，操作未执行`, reason: 'canceled' });
      }
    }
  }

  #finish(id, outcome) {
    const entry = this.pending.get(id);
    if (!entry) return;
    clearTimeout(entry.timer);
    this.pending.delete(id);
    const result = {
      approvalId: id,
      approved: Boolean(outcome.approved),
      args: outcome.args || entry.args,
      error: outcome.error || null,
      reason: outcome.reason || '',
    };
    try {
      if (this.onAudit) {
        this.onAudit({
          tool: 'approval',
          args: { tool: entry.name, callId: entry.callId, decision: outcome.reason || '' },
          ok: Boolean(outcome.approved),
          error: outcome.error || null,
          durationMs: 0,
          sessionId: entry.sessionId,
          runId: entry.runId,
          callId: entry.callId,
          mode: 'auto',
          userId: entry.actorId,
          userName: entry.userName,
          at: new Date().toISOString(),
        });
      }
    } catch (err) {
      this.logger.warn?.(`[approval] 审计写入失败：${err.message}`);
    }
    entry.resolve(result);
  }
}
