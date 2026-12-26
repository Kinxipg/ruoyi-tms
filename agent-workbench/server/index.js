import http from 'node:http';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import { loadConfig } from './config.js';
import { LlmClient } from './kernel/llm.js';
import { ToolRegistry } from './kernel/tools.js';
import { RunBus } from './kernel/bus.js';
import { SessionStore } from './kernel/session.js';
import { AgentRunner } from './kernel/agent.js';
import { ApprovalManager } from './kernel/approval.js';
import { registerPlanTools } from './kernel/plan-tools.js';
import { AuthManager } from './tms/auth.js';
import { TmsClient, runWithUserToken } from './tms/client.js';
import { registerTmsTools } from './tms/tools.js';
import { UserAuth } from './user-auth.js';

const logger = {
  info: (...args) => console.log(new Date().toISOString(), ...args),
  warn: (...args) => console.warn(new Date().toISOString(), ...args),
  error: (...args) => console.error(new Date().toISOString(), ...args),
};

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
};

const MAX_BODY = 256 * 1024;

async function main() {
  const config = loadConfig();
  const webDir = path.join(config.appRoot, 'web');
  const dataDir = config.dataDir;
  await fsp.mkdir(dataDir, { recursive: true });

  const store = new SessionStore(path.join(dataDir, 'sessions'));
  await store.init();
  await markInterruptedSessions(store);

  const auditFile = path.join(dataDir, 'audit.jsonl');
  const onAudit = (record) => {
    try {
      fs.appendFileSync(auditFile, `${JSON.stringify(record)}\n`, 'utf8');
    } catch (err) {
      logger.warn(`[audit] 写入失败：${err.message}`);
    }
  };

  const auth = new AuthManager({ config, logger });
  await auth.init();
  const tms = new TmsClient({ config, auth, logger });
  const userAuth = new UserAuth({ config, logger });
  const approvals = new ApprovalManager({
    secret: config.approval.secret,
    timeoutMs: config.approval.timeoutMs,
    onAudit,
    logger,
  });

  const tools = new ToolRegistry({
    timeoutMs: config.policy.toolTimeoutMs,
    maxResultChars: config.policy.maxToolResultChars,
    onAudit,
    logger,
  });
  registerTmsTools(tools, { client: tms, config, logger });
  registerPlanTools(tools);

  const llm = new LlmClient(config.llm, logger);
  const bus = new RunBus();
  const agent = new AgentRunner({ llm, tools, store, bus, config, logger, approvals });

  const state = {
    backendOk: null,
    backendLatency: null,
    backendCheckedAt: null,
    backendError: null,
  };
  let probePromise = null;
  await probeBackend();

  function probeBackend() {
    if (probePromise) return probePromise;
    probePromise = (async () => {
      const previous = state.backendOk;
      try {
        const result = await tms.ping();
        state.backendOk = true;
        state.backendLatency = result.latencyMs;
        state.backendError = null;
        if (previous === false) logger.info('[tms] 后端已恢复连接');
      } catch (err) {
        state.backendOk = false;
        state.backendLatency = null;
        state.backendError = err.message;
        if (previous !== false) logger.warn(`[tms] 后端不可用：${err.message}`);
      }
      state.backendCheckedAt = new Date().toISOString();
      return state;
    })().finally(() => {
      probePromise = null;
    });
    return probePromise;
  }

  const isSuper = (actor) => Boolean(actor?.isAdmin || actor?.permissions?.includes('*:*:*'));
  const canAccessSession = (actor, session) =>
    isSuper(actor) ||
    (session.ownerId !== null && session.ownerId !== undefined && String(session.ownerId) === String(actor.userId));
  const listVisibleSessions = async (actor) => (await store.list()).filter((session) => canAccessSession(actor, session));
  const findSessionByRun = async (actor, runId) => {
    for (const item of await store.list()) {
      if (!canAccessSession(actor, item)) continue;
      const session = await store.get(item.id);
      if (session?.runs?.some((run) => run.id === runId)) return session;
    }
    return null;
  };

  const server = http.createServer(async (req, res) => {
    const startedAt = Date.now();
    const url = new URL(req.url, `http://${req.headers.host || 'localhost'}`);
    try {
      if (url.pathname.startsWith('/api/')) {
        await handleApi(req, res, url);
      } else {
        await serveStatic(req, res, url, webDir);
      }
    } catch (err) {
      logger.error(`[http] ${req.method} ${url.pathname} 失败：${err.stack || err.message}`);
      if (!res.headersSent) sendJson(res, err.statusCode || 500, { error: err.message });
      else res.end();
    } finally {
      if (url.pathname.startsWith('/api/') && req.method !== 'GET') {
        logger.info(`[api] ${req.method} ${url.pathname} ${res.statusCode} ${Date.now() - startedAt}ms`);
      }
    }
  });

  async function handleApi(req, res, url) {
    const { pathname } = url;
    const method = req.method;

    if (pathname === '/api/health' && method === 'GET') {
      return sendJson(res, 200, {
        ok: true,
        uptimeSec: Math.round(process.uptime()),
        model: llm.model,
        tools: tools.list().length,
        activeRuns: agent.activeCount,
        pendingApprovals: approvals.pendingCount,
        backend: state,
      });
    }

    let actor;
    try {
      actor = await userAuth.authenticate(req);
    } catch (err) {
      return sendJson(res, err.statusCode || 401, { error: err.message });
    }
    if (!userAuth.canUseWorkbench(actor)) {
      return sendJson(res, 403, { error: '无权限使用智能调度工作台：缺少权限 tms:agent:use' });
    }

    return runWithUserToken(actor.token, async () => {
    if (pathname === '/api/bootstrap' && method === 'GET') {
      const sessions = await listVisibleSessions(actor);
      return sendJson(res, 200, {
        ui: config.ui,
        model: llm.model,
        policy: { maxBatch: config.policy.maxBatch, defaultMode: config.policy.defaultMode },
        user: userAuth.publicUser(actor),
        tools: tools.list(actor.permissions),
        sessions,
        backend: state,
        now: new Date().toISOString(),
      });
    }

    if (pathname === '/api/backend' && method === 'GET') {
      await probeBackend();
      return sendJson(res, 200, state);
    }

    if (pathname === '/api/stats' && method === 'GET') {
      const sessions = await listVisibleSessions(actor);
      const totals = sessions.reduce(
        (acc, session) => ({
          messages: acc.messages + (session.messageCount || 0),
          runs: acc.runs + (session.runCount || 0),
        }),
        { messages: 0, runs: 0 }
      );
      const stats = {
        generatedAt: new Date().toISOString(),
        sessions: { total: sessions.length, messages: totals.messages, runs: totals.runs },
        tms: null,
        tmsError: null,
      };
      try {
        const can = (permission) => userAuth.hasPermission(actor, permission);
        const [orders, shipments, pods, pendingPods] = await Promise.all([
          can('tms:order:list') ? tms.adminRows('/tms/order/list', { pageNum: 1, pageSize: 1 }) : null,
          can('tms:shipment:list') ? tms.adminRows('/tms/shipment/list', { pageNum: 1, pageSize: 1 }) : null,
          can('tms:pod:list') ? tms.adminRows('/tms/pod/list', { pageNum: 1, pageSize: 1 }) : null,
          can('tms:pod:list') ? tms.adminRows('/tms/pod/list', { pageNum: 1, pageSize: 1, auditStatus: '0' }) : null,
        ]);
        stats.tms = {
          orders: orders ? orders.total : null,
          shipments: shipments ? shipments.total : null,
          pods: pods ? pods.total : null,
          pendingPods: pendingPods ? pendingPods.total : null,
        };
      } catch (err) {
        stats.tmsError = err.message;
      }
      return sendJson(res, 200, stats);
    }

    if (pathname === '/api/ocr' && method === 'POST') {
      if (!userAuth.hasPermission(actor, 'tms:assistant:fill')) {
        return sendJson(res, 403, { error: '无权限使用图片识别：缺少权限 tms:assistant:fill' });
      }
      const body = await readJson(req, 8 * 1024 * 1024);
      const base64 = String(body.dataBase64 || '').replace(/^data:[^;]+;base64,/, '');
      const formKey = String(body.formKey || 'driver').trim();
      if (!base64 || !/^[A-Za-z0-9+/=\r\n]+$/.test(base64)) {
        return sendJson(res, 400, { error: '图片数据为空或格式不正确' });
      }
      const mime = String(body.mime || 'image/png').slice(0, 80);
      const fileName = String(body.fileName || `image.${mime.includes('jpeg') ? 'jpg' : 'png'}`).slice(0, 120);
      const form = new FormData();
      form.append('file', new Blob([Buffer.from(base64, 'base64')], { type: mime }), fileName);
      const target = `${config.assistant.baseUrl}/api/v1/assistant/ocr?formKey=${encodeURIComponent(formKey)}&model=${encodeURIComponent(config.llm.model || '')}`;
      try {
        const resp = await fetch(target, {
          method: 'POST',
          headers: {
            'X-Assistant-Key': config.assistant.key,
            'X-User': actor.userName || '',
            'X-Trace-Id': `wb-ocr-${Date.now()}`,
          },
          body: form,
          signal: AbortSignal.timeout(config.assistant.timeoutMs || 90000),
        });
        const text = await resp.text();
        let payload;
        try {
          payload = JSON.parse(text);
        } catch {
          return sendJson(res, 502, { error: `OCR 服务返回异常（HTTP ${resp.status}）` });
        }
        if (!resp.ok) {
          return sendJson(res, 502, { error: payload?.detail?.message || payload?.detail || payload?.message || `OCR 服务错误（HTTP ${resp.status}）` });
        }
        return sendJson(res, 200, { ok: true, result: payload });
      } catch (err) {
        return sendJson(res, 502, { error: `OCR 服务不可用：${err.message}` });
      }
    }

    const approvalMatch = pathname.match(/^\/api\/approvals\/([A-Za-z0-9_-]+)$/);
    if (approvalMatch && method === 'POST') {
      const body = await readJson(req);
      const decision = approvals.decide(approvalMatch[1], actor, body);
      if (!decision.ok) return sendJson(res, decision.statusCode || 400, { error: decision.error });
      return sendJson(res, 200, { ok: true, status: decision.status, approvalId: decision.approvalId });
    }

    if (pathname === '/api/audit' && method === 'GET') {
      const limit = Math.min(200, Math.max(1, Number(url.searchParams.get('limit') || 50)));
      const lines = await readTail(auditFile, limit);
      const rows = isSuper(actor) ? lines : lines.filter((row) => String(row.userId) === String(actor.userId));
      return sendJson(res, 200, { rows });
    }

    if (pathname === '/api/sessions') {
      if (method === 'GET') return sendJson(res, 200, { rows: await listVisibleSessions(actor) });
      if (method === 'POST') {
        const body = await readJson(req);
        const session = await store.create({
          title: body.title || '新任务',
          mode: normalizeMode(body.mode),
          ownerId: actor.userId,
          ownerName: actor.nickName || actor.userName,
        });
        return sendJson(res, 201, { session });
      }
    }

    const sessionMatch = pathname.match(/^\/api\/sessions\/([A-Za-z0-9_-]+)$/);
    if (sessionMatch) {
      const id = sessionMatch[1];
      if (method === 'GET') {
        const session = await store.get(id);
        if (!session || !canAccessSession(actor, session)) return sendJson(res, 404, { error: '会话不存在' });
        return sendJson(res, 200, { session, running: agent.isRunning(id) });
      }
      if (method === 'PATCH') {
        const session = await store.get(id);
        if (!session || !canAccessSession(actor, session)) return sendJson(res, 404, { error: '会话不存在' });
        const body = await readJson(req);
        if (typeof body.title === 'string' && body.title.trim()) session.title = body.title.trim().slice(0, 60);
        if (body.mode) session.mode = normalizeMode(body.mode);
        if (body.pinned !== undefined) session.pinned = Boolean(body.pinned);
        await store.save(session);
        return sendJson(res, 200, { session });
      }
      if (method === 'DELETE') {
        const session = await store.get(id);
        if (!session || !canAccessSession(actor, session)) return sendJson(res, 404, { error: '会话不存在' });
        if (agent.isRunning(id)) return sendJson(res, 409, { error: '会话正在执行，请先停止任务' });
        await store.delete(id);
        return sendJson(res, 200, { ok: true });
      }
    }

    const exportMatch = pathname.match(/^\/api\/sessions\/([A-Za-z0-9_-]+)\/export$/);
    if (exportMatch && method === 'GET') {
      const session = await store.get(exportMatch[1]);
      if (!session || !canAccessSession(actor, session)) return sendJson(res, 404, { error: '会话不存在' });
      const safeTitle = String(session.title || '未命名任务').replace(/[\\/:*?"<>|]/g, '_').slice(0, 40);
      return sendJson(res, 200, {
        filename: `${safeTitle}-${session.id}.md`,
        content: buildSessionMarkdown(session),
      });
    }

    const messageMatch = pathname.match(/^\/api\/sessions\/([A-Za-z0-9_-]+)\/messages$/);
    if (messageMatch && method === 'POST') {
      const id = messageMatch[1];
      const session = await store.get(id);
      if (!session || !canAccessSession(actor, session)) return sendJson(res, 404, { error: '会话不存在' });
      const body = await readJson(req);
      if (!body.text || !String(body.text).trim()) return sendJson(res, 400, { error: '消息不能为空' });
      const started = await agent.start({ sessionId: id, text: body.text, mode: normalizeMode(body.mode), actor });
      return sendJson(res, 202, { run: started.run, session: started.session, streamUrl: `/api/runs/${started.run.id}/events` });
    }

    const cancelMatch = pathname.match(/^\/api\/runs\/([A-Za-z0-9_-]+)\/cancel$/);
    if (cancelMatch && method === 'POST') {
      const session = await findSessionByRun(actor, cancelMatch[1]);
      if (!session) return sendJson(res, 404, { error: '任务不存在或已结束' });
      const ok = agent.cancel(cancelMatch[1]);
      return sendJson(res, ok ? 200 : 404, { ok, message: ok ? '已发送停止指令' : '任务不存在或已结束' });
    }

    const eventMatch = pathname.match(/^\/api\/runs\/([A-Za-z0-9_-]+)\/events$/);
    if (eventMatch && method === 'GET') {
      const session = await findSessionByRun(actor, eventMatch[1]);
      if (!session) return sendJson(res, 404, { error: '任务事件不存在或服务已重启' });
      return streamRunEvents(req, res, eventMatch[1], Number(url.searchParams.get('from') || 0));
    }

    return sendJson(res, 404, { error: `未知接口：${method} ${pathname}` });
    });
  }

  function streamRunEvents(req, res, runId, fromSeq) {
    const events = bus.events(runId);
    if (!events.length && !bus.runs.has(runId)) {
      return sendJson(res, 404, { error: '任务事件不存在或服务已重启' });
    }
    res.writeHead(200, {
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'no-cache, no-transform',
      Connection: 'keep-alive',
      'X-Accel-Buffering': 'no',
    });
    res.write(': connected\n\n');
    let finished = false;
    const write = (event) => {
      if (finished) return;
      res.write(`id: ${event.seq}\n`);
      res.write(`data: ${JSON.stringify(event)}\n\n`);
      if (event.type === 'run.end') {
        finished = true;
        setTimeout(() => res.end(), 60);
      }
    };
    const unsubscribe = bus.subscribe(runId, fromSeq, write);
    const heartbeat = setInterval(() => {
      if (!finished) res.write(': ping\n\n');
    }, 15000);
    req.on('close', () => {
      clearInterval(heartbeat);
      unsubscribe();
      finished = true;
    });
    if (bus.isClosed(runId)) {
      finished = true;
      setTimeout(() => res.end(), 60);
    }
  }

  async function serveStatic(req, res, url, root) {
    if (req.method !== 'GET' && req.method !== 'HEAD') {
      return sendJson(res, 405, { error: '只支持 GET' });
    }
    let pathname = decodeURIComponent(url.pathname);
    if (pathname === '/' || pathname === '') pathname = '/index.html';
    const filePath = path.resolve(root, `.${pathname}`);
    if (!filePath.startsWith(root + path.sep) && filePath !== path.join(root, 'index.html')) {
      return sendJson(res, 403, { error: '非法路径' });
    }
    let stat;
    try {
      stat = await fsp.stat(filePath);
    } catch {
      return sendJson(res, 404, { error: '文件不存在' });
    }
    if (stat.isDirectory()) return sendJson(res, 404, { error: '文件不存在' });
    const ext = path.extname(filePath).toLowerCase();
    res.writeHead(200, {
      'Content-Type': MIME[ext] || 'application/octet-stream',
      'Content-Length': stat.size,
      'Cache-Control': ext === '.html' ? 'no-cache' : 'public, max-age=3600',
    });
    if (req.method === 'HEAD') return res.end();
    fs.createReadStream(filePath).pipe(res);
  }

  server.keepAliveTimeout = 65000;
  server.listen(config.server.port, config.server.host, () => {
    logger.info(`[workbench] TMS Agent 工作台已启动：http://${config.server.host}:${config.server.port}`);
    logger.info(`[workbench] 模型 ${llm.model} · 工具 ${tools.list().length} 个 · 数据目录 ${dataDir}`);
    logger.info(`[workbench] TMS 后端 ${config.tms.baseUrl} · ${state.backendOk ? `可用(${state.backendLatency}ms)` : '不可用'}`);
  });

  const shutdown = async (signal) => {
    logger.info(`[workbench] 收到 ${signal}，正在退出…`);
    server.close(() => process.exit(0));
    setTimeout(() => process.exit(0), 3000);
  };
  process.on('SIGINT', () => shutdown('SIGINT'));
  process.on('SIGTERM', () => shutdown('SIGTERM'));
}

function buildSessionMarkdown(session) {
  const lines = [
    `# ${session.title || '未命名任务'}`,
    '',
    `- 会话 ID：${session.id}`,
    `- 执行模式：${session.mode === 'auto' ? '全自动' : '只读'}`,
    `- 创建时间：${session.createdAt || ''}`,
    `- 更新时间：${session.updatedAt || ''}`,
    `- 用量：输入 ${session.usage?.prompt || 0} / 输出 ${session.usage?.completion || 0} / 合计 ${session.usage?.total || 0} tokens`,
    '',
  ];
  if (session.plan?.length) {
    lines.push('## 执行计划', '');
    for (const item of session.plan) {
      lines.push(`- [${item.status === 'done' ? 'x' : ' '}] ${item.title}${item.status === 'doing' ? '（进行中）' : ''}${item.note ? ` — ${item.note}` : ''}`);
    }
    lines.push('');
  }
  lines.push('## 对话', '');
  for (const message of session.messages || []) {
    if (message.role === 'user') {
      lines.push('### 用户', '', message.content || '', '');
    } else if (message.role === 'assistant') {
      if (message.reasoning) lines.push('<details><summary>思考过程</summary>', '', message.reasoning, '', '</details>', '');
      if (message.content) lines.push('### 助手', '', message.content, '');
      if (message.tool_calls?.length) {
        for (const call of message.tool_calls) {
          lines.push(`> 调用工具 \`${call.function?.name || ''}\`：\`${call.function?.arguments || '{}'}\``, '');
        }
      }
    } else if (message.role === 'tool') {
      lines.push(`<details><summary>工具结果 · ${message.name || 'tool'}</summary>`, '', '```json', message.content || '', '```', '', '</details>', '');
    }
  }
  return lines.join('\n');
}

function normalizeMode(mode) {
  return mode === 'readonly' ? 'readonly' : 'auto';
}

function sendJson(res, status, payload) {
  const text = JSON.stringify(payload);
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(text),
    'Cache-Control': 'no-store',
  });
  res.end(text);
}

function readJson(req, limit = MAX_BODY) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > limit) {
        const err = new Error('请求体过大');
        err.statusCode = 413;
        reject(err);
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => {
      if (!chunks.length) return resolve({});
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString('utf8')));
      } catch (err) {
        const error = new Error(`请求体不是合法 JSON：${err.message}`);
        error.statusCode = 400;
        reject(error);
      }
    });
    req.on('error', reject);
  });
}

async function readTail(file, limit) {
  try {
    const text = await fsp.readFile(file, 'utf8');
    return text
      .split('\n')
      .filter(Boolean)
      .slice(-limit)
      .reverse()
      .map((line) => {
        try {
          return JSON.parse(line);
        } catch {
          return { raw: line };
        }
      });
  } catch {
    return [];
  }
}

async function markInterruptedSessions(store) {
  const items = await store.list();
  for (const item of items) {
    if (!item.running) continue;
    const session = await store.get(item.id);
    if (!session) continue;
    let changed = false;
    for (const run of session.runs || []) {
      if (run.status === 'running') {
        run.status = 'interrupted';
        run.endedAt = new Date().toISOString();
        changed = true;
      }
    }
    if (changed) await store.save(session);
  }
}

main().catch((err) => {
  console.error('[workbench] 启动失败：', err);
  process.exit(1);
});
