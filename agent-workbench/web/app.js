/* TMS Agent 工作台 · 前端（原生 ES2022，无构建、无外部依赖） */

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const ICONS = {
  spark: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  send: '<path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
  check: '<path d="M20 6L9 17l-5-5"/>',
  x: '<path d="M18 6L6 18M6 6l12 12"/>',
  alert: '<circle cx="12" cy="12" r="9"/><path d="M12 8v4M12 16h.01"/>',
  tool: '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.3 2.3-2.1-2.1 2.4-2.2z"/>',
  chevron: '<path d="M9 6l6 6-6 6"/>',
  truck: '<path d="M3 6h11v9H3zM14 10h4l3 3v2h-7z"/><circle cx="7" cy="18" r="1.6"/><circle cx="18" cy="18" r="1.6"/>',
  package: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
  clipboard: '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4h6v3H9zM9 12h6M9 16h4"/>',
  activity: '<path d="M3 12h4l2-7 4 14 2-7h6"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  trash: '<path d="M4 7h16M9 7V5h6v2M6 7l1 13h10l1-13"/>',
  shield: '<path d="M12 3l7 3v6c0 5-3.5 8-7 9-3.5-1-7-4-7-9V6l7-3z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  pin: '<path d="M9 3h6l1 7 3 3H5l3-3 1-7zM12 13v8"/>',
  route: '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/><path d="M8.5 6H14a3 3 0 0 1 3 3v1M15.5 18H10a3 3 0 0 1-3-3v-1"/>',
  sparkles: '<path d="M5 12l1.2 3.3L9.5 16.5 6.2 17.7 5 21l-1.2-3.3L.5 16.5l3.3-1.2L5 12zM17 3l1.6 4.4L23 9l-4.4 1.6L17 15l-1.6-4.4L11 9l4.4-1.6L17 3z"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
  arrowDown: '<path d="M12 5v14M19 12l-7 7-7-7"/>',
};

function icon(name, cls = '') {
  return `<svg class="${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ICONS.spark}</svg>`;
}

const state = {
  ui: { title: 'TMS Agent 工作台', subtitle: '运输调度 · 自主执行' },
  tools: [],
  permissions: [],
  sessions: [],
  session: null,
  sessionId: null,
  mode: 'auto',
  running: false,
  runId: null,
  blocks: [],
  stats: { steps: 0, tools: 0, prompt: 0, completion: 0 },
  lastSeq: 0,
  streamAbort: null,
  streamBlock: null,
  models: [],
  streamErrors: 0,
  startTs: null,
  searchQuery: '',
  workbenchStats: null,
  attachment: null,
};

const uid = (prefix) => `${prefix}_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

/* ------------------------------------------------------------------ 基础工具 */

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    credentials: 'include',
    ...options,
  });
  const text = await res.text();
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { error: text.slice(0, 200) };
  }
  if (!res.ok) throw new Error(data.error || `请求失败（HTTP ${res.status}）`);
  return data;
}

function escapeHtml(text) {
  return String(text ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function escapeAttr(text) {
  return escapeHtml(text).replace(/`/g, '&#96;');
}

function timeText(ts) {
  if (!ts) return '';
  const date = new Date(ts);
  if (Number.isNaN(date.getTime())) return '';
  return `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
}

function relativeDay(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '更早';
  const now = new Date();
  const day = 24 * 3600 * 1000;
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const value = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
  if (value === start) return '今天';
  if (value === start - day) return '昨天';
  if (value > start - 7 * day) return '本周';
  return '更早';
}

let toastTimer;
function toast(message, kind = '') {
  const el = $('#toast');
  el.textContent = message;
  el.className = `toast show ${kind}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.className = 'toast';
  }, 3200);
}

function canSend() {
  if (state.running) return false;
  if (state.attachment?.status === 'recognizing') return false;
  return Boolean($('#input').value.trim() || state.attachment?.ocr);
}

async function copyText(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    try {
      // 某些嵌入式环境里权限弹窗会让 writeText 一直不返回，超时后走兼容方案
      await Promise.race([
        navigator.clipboard.writeText(text),
        new Promise((_, reject) => setTimeout(() => reject(new Error('clipboard timeout')), 800)),
      ]);
      return true;
    } catch (err) {
      console.warn('[copy] Clipboard API 不可用：', err && err.message);
    }
  }
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  document.body.appendChild(area);
  area.select();
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch {
    ok = false;
  }
  area.remove();
  return ok;
}

/* ------------------------------------------------------------------ Markdown */

function inlineFormat(text) {
  return text
    .replace(/`([^`]+)`/g, (_, code) => `<code>${code}</code>`)
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer">$1</a>')
    .replace(/(^|[\s(])\*([^*\n]+)\*/g, '$1<em>$2</em>');
}

function renderMarkdown(src) {
  const raw = String(src || '').replace(/\r\n/g, '\n');
  const codes = [];
  const withPlaceholders = raw.replace(/```[a-zA-Z0-9_-]*\n([\s\S]*?)```/g, (_, code) => {
    codes.push(code.replace(/\n$/, ''));
    return `\u0000CODE${codes.length - 1}\u0000`;
  });
  const lines = escapeHtml(withPlaceholders).split('\n');
  const out = [];
  let i = 0;

  const isTableSeparator = (line) => /^\s*\|?[\s:-]*-[\s:|-]*\|?\s*$/.test(line) && line.includes('-');
  const splitRow = (line) => line.replace(/^\s*\|/, '').replace(/\|\s*$/, '').split('|').map((cell) => cell.trim());

  while (i < lines.length) {
    const line = lines[i];

    const codeMatch = line.match(/^\u0000CODE(\d+)\u0000$/);
    if (codeMatch) {
      out.push(`<pre><code>${escapeHtml(codes[Number(codeMatch[1])] || '')}</code></pre>`);
      i += 1;
      continue;
    }
    if (!line.trim()) {
      i += 1;
      continue;
    }
    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      const level = Math.min(4, heading[1].length + 1);
      out.push(`<h${level}>${inlineFormat(heading[2])}</h${level}>`);
      i += 1;
      continue;
    }
    if (line.includes('|') && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const header = splitRow(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) {
        rows.push(splitRow(lines[i]));
        i += 1;
      }
      out.push(
        `<table><thead><tr>${header.map((h) => `<th>${inlineFormat(h)}</th>`).join('')}</tr></thead><tbody>${rows
          .map((row) => `<tr>${row.map((cell) => `<td>${inlineFormat(cell)}</td>`).join('')}</tr>`)
          .join('')}</tbody></table>`
      );
      continue;
    }
    if (/^\s*[-*]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*]\s+/, ''));
        i += 1;
      }
      out.push(`<ul>${items.map((item) => `<li>${inlineFormat(item)}</li>`).join('')}</ul>`);
      continue;
    }
    if (/^\s*\d+[.)]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+[.)]\s+/, ''));
        i += 1;
      }
      out.push(`<ol>${items.map((item) => `<li>${inlineFormat(item)}</li>`).join('')}</ol>`);
      continue;
    }
    if (/^\s*&gt;\s?/.test(line)) {
      const quote = [];
      while (i < lines.length && /^\s*&gt;\s?/.test(lines[i])) {
        quote.push(lines[i].replace(/^\s*&gt;\s?/, ''));
        i += 1;
      }
      out.push(`<blockquote>${quote.map((item) => inlineFormat(item)).join('<br>')}</blockquote>`);
      continue;
    }
    if (/^\s*(---|\*\*\*)\s*$/.test(line)) {
      out.push('<hr>');
      i += 1;
      continue;
    }
    const paragraph = [line];
    i += 1;
    while (i < lines.length && lines[i].trim() && !/^(#{1,4})\s|^\s*[-*]\s|^\s*\d+[.)]\s|^\u0000CODE|^\s*&gt;/.test(lines[i])) {
      if (lines[i].includes('|') && i + 1 < lines.length && isTableSeparator(lines[i + 1])) break;
      paragraph.push(lines[i]);
      i += 1;
    }
    out.push(`<p>${paragraph.map((row) => inlineFormat(row)).join('<br>')}</p>`);
  }
  return out.join('');
}

/* ------------------------------------------------------------------ UI：会话列表 */

function renderSessions() {
  const list = $('#sessionList');
  $('#sessionCount').textContent = state.sessions.length ? String(state.sessions.length) : '';
  if (!state.sessions.length) {
    list.innerHTML = '<p class="session-empty">还没有任务<br>在右侧输入框描述你要做的事</p>';
    return;
  }
  const keyword = state.searchQuery.trim().toLowerCase();
  const filtered = keyword
    ? state.sessions.filter((session) =>
        `${session.title || ''} ${session.lastText || ''}`.toLowerCase().includes(keyword)
      )
    : state.sessions;
  if (!filtered.length) {
    list.innerHTML = `<p class="session-empty">没有匹配「${escapeHtml(state.searchQuery)}」的任务</p>`;
    return;
  }
  const parts = [];
  const appendGroup = (label, items) => {
    if (!items.length) return;
    parts.push(`<div class="session-group">${label}</div>`);
    for (const item of items) {
      const active = item.id === state.sessionId ? ' active' : '';
      parts.push(`
        <button class="session-item${active}" data-session="${item.id}" type="button">
          <span class="session-title">${escapeHtml(item.title || '新任务')}</span>
          <span class="session-preview">${escapeHtml(item.lastText || '暂无消息')}</span>
          <span class="session-meta">${item.messageCount} 条 · ${timeText(item.updatedAt)}${item.running ? ' · <span style="color:var(--accent)">执行中</span>' : ''}</span>
          <span class="session-pin${item.pinned ? ' on' : ''}" data-pin="${item.id}" role="button" tabindex="0" aria-label="${item.pinned ? '取消置顶' : '置顶任务'}" title="${item.pinned ? '取消置顶' : '置顶任务'}">${icon('pin')}</span>
          <span class="session-del" data-del="${item.id}" role="button" tabindex="0" aria-label="删除任务">${icon('trash')}</span>
        </button>`);
    }
  };
  appendGroup('置顶', filtered.filter((session) => session.pinned));
  const groups = new Map();
  for (const session of filtered.filter((item) => !item.pinned)) {
    const label = relativeDay(session.updatedAt);
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(session);
  }
  for (const [label, items] of groups) {
    appendGroup(label, items);
  }
  list.innerHTML = parts.join('');
}

/* ------------------------------------------------------------------ UI：工具与监控 */

const CATEGORY_NAMES = { query: '查询', dispatch: '调度', carrier: '承运商', review: '审核', masterdata: '基础资料', plan: '计划', general: '其他' };

function renderTools() {
  $('#toolCount').textContent = `${state.tools.length} 个`;
  const groups = new Map();
  for (const tool of state.tools) {
    const key = tool.category || 'general';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(tool);
  }
  $('#toolList').innerHTML = [...groups.entries()]
    .map(
      ([category, items]) => `
      <div class="tool-group-label">${CATEGORY_NAMES[category] || category}</div>
      ${items
        .map(
          (tool) => `<div class="tool-row" title="${escapeAttr(tool.description)}">
            <span class="dot ${tool.permission === 'write' ? 'ok' : ''}"></span>
            <span class="nm">${escapeHtml(tool.label || tool.name)}</span>
            <span class="pfx ${tool.permission}">${tool.permission === 'write' ? '写' : '读'}</span>
          </div>`
        )
        .join('')}`
    )
    .join('');
}

function renderMonitor(status = null) {
  const statusMap = {
    running: { label: '执行中', cls: 'running' },
    succeeded: { label: '已完成', cls: 'ok' },
    failed: { label: '执行失败', cls: 'err' },
    canceled: { label: '已停止', cls: '' },
    limit: { label: '达到步数上限', cls: '' },
    interrupted: { label: '已中断', cls: '' },
  };
  const current = statusMap[status] || (state.running ? statusMap.running : { label: '空闲', cls: 'idle' });
  $('.monitor-state').innerHTML = `
    <span class="dot ${current.cls === 'running' ? 'ok' : current.cls}"></span>
    <span class="monitor-label ${current.cls === 'idle' ? 'idle' : ''}">${current.label}</span>
    ${state.running ? '<span class="spinner" style="margin-left:auto"></span>' : ''}`;
  const stats = $$('.stats dd');
  stats[0].textContent = String(state.stats.steps);
  stats[1].textContent = String(state.stats.tools);
  stats[2].textContent = state.stats.prompt ? state.stats.prompt.toLocaleString() : '0';
  stats[3].textContent = state.stats.completion ? state.stats.completion.toLocaleString() : '0';
  $('.monitor-mode').innerHTML = `<span>当前模式</span><b>${state.mode === 'auto' ? '全自动执行' : '只读分析'}</b>`;
}

function renderPlan(plan = state.session?.plan) {
  const panel = $('#planPanel');
  if (!panel) return;
  const items = Array.isArray(plan) ? plan : [];
  if (!items.length) {
    panel.hidden = true;
    $('#planList').innerHTML = '';
    $('#planProgress').textContent = '';
    return;
  }
  panel.hidden = false;
  const done = items.filter((item) => item.status === 'done').length;
  $('#planProgress').textContent = `${done} / ${items.length} 已完成`;
  $('#planList').innerHTML = items
    .map((item, index) => {
      const status = ['pending', 'doing', 'done'].includes(item.status) ? item.status : 'pending';
      const mark =
        status === 'done' ? icon('check') : status === 'doing' ? '<span class="spinner"></span>' : String(index + 1);
      return `<li class="plan-item ${status}">
        <span class="plan-mark">${mark}</span>
        <span class="plan-text">${escapeHtml(item.title || '')}${
          item.note ? `<small class="plan-note">${escapeHtml(item.note)}</small>` : ''
        }</span>
      </li>`;
    })
    .join('');
}

async function refreshStats({ silent = false } = {}) {
  try {
    const data = await api('/api/stats');
    state.workbenchStats = data;
    const values = {
      orders: data.tms?.orders,
      shipments: data.tms?.shipments,
      pods: data.tms?.pods,
      pendingPods: data.tms?.pendingPods,
      sessions: data.sessions?.total,
      runs: data.sessions?.runs,
    };
    $$('#briefStats dd[data-stat]').forEach((el) => {
      const value = values[el.dataset.stat];
      el.textContent = value == null ? '—' : Number(value).toLocaleString('zh-CN');
    });
    const restricted = data.tms && Object.values(data.tms).some((value) => value === null);
    $('#statsUpdated').textContent = data.tmsError
      ? 'TMS 统计不可用'
      : restricted
        ? '部分统计受权限限制'
        : `更新于 ${timeText(data.generatedAt)}`;
    $('#statsUpdated').title = data.tmsError || (restricted ? '当前账号的权限不足，部分统计已隐藏' : '每 60 秒自动刷新');
  } catch {
    if (!silent) $('#statsUpdated').textContent = '统计不可用';
  }
}

async function refreshAudit() {
  try {
    const { rows } = await api('/api/audit?limit=12');
    if (!rows.length) {
      $('#auditList').innerHTML = '<p class="empty-mini">还没有写操作记录。<br>Agent 的每次写操作与失败调用都会写入审计。</p>';
      return;
    }
    $('#auditList').innerHTML = rows
      .map(
        (row) => `<div class="audit-row ${row.ok ? '' : 'fail'}">
          <b>${escapeHtml(row.tool)}</b>
          <span>${timeText(row.at)} · ${row.ok ? '成功' : '失败'} · ${row.durationMs}ms</span>
        </div>`
      )
      .join('');
  } catch {
    /* 审计读取失败不影响主流程 */
  }
}

let backendBusy = false;
let backendLastOk = null;

async function refreshBackend({ silent = false } = {}) {
  if (backendBusy) return;
  backendBusy = true;
  const text = $('#backendText');
  if (!silent) text.textContent = '正在检测 TMS…';
  try {
    const status = await api('/api/backend');
    $('#backendDot').className = `dot ${status.backendOk ? 'ok' : 'err'}`;
    text.textContent = status.backendOk
      ? `TMS 已连接 · ${status.backendLatency}ms`
      : 'TMS 后端不可用 · 点击重试';
    $('#backendStatus').title = status.backendOk
      ? 'TMS 后端连接正常，点击重新检测'
      : `${status.backendError || 'TMS 后端不可用'}（点击重试）`;
    if (backendLastOk === false && status.backendOk) toast('TMS 后端已恢复连接');
    backendLastOk = status.backendOk;
  } catch {
    $('#backendDot').className = 'dot err';
    text.textContent = '工作台服务不可用 · 点击重试';
    $('#backendStatus').title = '无法连接工作台服务（点击重试）';
    backendLastOk = false;
  } finally {
    backendBusy = false;
  }
}

/* ------------------------------------------------------------------ UI：时间线 */

function parsePayload(content) {
  try {
    return JSON.parse(content);
  } catch {
    return { ok: true, data: content };
  }
}

function buildBlocks(session) {
  const blocks = [];
  const callMap = new Map();
  for (const message of session.messages || []) {
    if (message.role === 'user') {
      blocks.push({ id: message.id || uid('u'), type: 'user', text: message.content, ts: message.ts });
    } else if (message.role === 'assistant') {
      const hasCalls = Boolean(message.tool_calls?.length);
      if (message.content || !hasCalls) {
        blocks.push({
          id: message.id || uid('a'),
          type: 'assistant',
          content: message.content || '',
          reasoning: message.reasoning || '',
          ts: message.ts,
          streaming: false,
        });
      }
      for (const call of message.tool_calls || []) {
        const block = {
          id: call.id || uid('t'),
          type: 'tool',
          callId: call.id,
          name: call.function?.name || 'tool',
          args: safeParse(call.function?.arguments),
          status: 'ok',
          durationMs: null,
          preview: '',
        };
        blocks.push(block);
        callMap.set(call.id, block);
      }
    } else if (message.role === 'tool') {
      const block = callMap.get(message.tool_call_id);
      if (!block) continue;
      const payload = parsePayload(message.content);
      block.status = payload.ok === false ? 'fail' : 'ok';
      block.error = payload.error || '';
      block.preview = JSON.stringify(payload.data ?? { error: payload.error }, null, 2);
    }
  }
  return blocks;
}

function safeParse(text) {
  if (!text) return {};
  try {
    return JSON.parse(text);
  } catch {
    return { _raw: String(text).slice(0, 200) };
  }
}

function toolArgsText(block) {
  const args = block.args || {};
  return Object.keys(args).length ? JSON.stringify(args) : '';
}

function toolHTML(block) {
  const toolMeta = state.tools.find((tool) => tool.name === block.name);
  const label = toolMeta?.label || block.name;
  const permission = toolMeta?.permission || 'read';
  const statusText = block.status === 'running' ? '执行中' : block.status === 'fail' ? '失败' : '完成';
  const argsText = toolArgsText(block);
  return `<details class="tool-card ${block.status}" data-block="${block.id}">
    <summary>
      <span class="tool-ico">${icon('tool')}</span>
      <span class="tool-name">${escapeHtml(label)}</span>
      <span class="tool-badge ${permission}">${permission === 'write' ? '写操作' : '查询'}</span>
      <span class="tool-args">${escapeHtml(argsText)}</span>
      ${block.durationMs != null ? `<span class="tool-dur">${block.durationMs}ms</span>` : ''}
      <span class="tool-state ${block.status}" title="${statusText}">${
        block.status === 'running' ? '<span class="spinner"></span>' : block.status === 'fail' ? icon('x') : icon('check')
      }</span>
    </summary>
    <div class="tool-body">
      <div><div class="lbl">参数</div><pre>${escapeHtml(JSON.stringify(block.args || {}, null, 2))}</pre></div>
      ${block.error ? `<div class="tool-error">${icon('alert')} ${escapeHtml(block.error)}</div>` : ''}
      ${block.preview ? `<div><div class="lbl">结果</div><pre>${escapeHtml(block.preview)}</pre></div>` : ''}
    </div>
  </details>`;
}

function approvalHTML(block) {
  const statusText = block.status === 'pending' ? '等待人工确认' : block.status === 'approved' ? '已批准' : '已拒绝';
  return `<div class="approval-card ${escapeAttr(block.status || 'pending')}" data-block="${escapeAttr(block.id)}">
    <div class="approval-head">
      <span class="approval-ico">${icon('shield')}</span>
      <span class="approval-title">写操作待确认 · ${escapeHtml(block.label || block.name || '')}</span>
      <span class="approval-badge">${statusText}</span>
    </div>
    <div class="approval-desc">${escapeHtml(block.description || '该操作会修改 TMS 数据，请核对后确认。')}</div>
    <pre class="approval-args">${escapeHtml(JSON.stringify(block.args || {}, null, 2))}</pre>
    ${block.error ? `<div class="approval-desc" style="color:#b13a3a">${escapeHtml(block.error)}</div>` : ''}
    ${block.status === 'pending' ? `<div class="approval-foot"><button class="approval-open" type="button" data-approval-open="${escapeAttr(block.approvalId)}">审核并确认</button><span class="approval-note">需要输入授权密钥后才会执行</span></div>` : ''}
  </div>`;
}

function assistantHTML(block) {
  const isStreaming = block.streaming;
  const reasoning = block.reasoning
    ? `<details class="reasoning"${block.reasoningOpen ? ' open' : ''}>
        <summary>${icon('chevron')} 思考过程 <span style="color:#5c6e86">${block.reasoning.length} 字</span>
        ${isStreaming && !block.content ? '<span class="thinking-dots"><i></i><i></i><i></i></span>' : ''}</summary>
        <p>${escapeHtml(block.reasoning)}</p>
      </details>`
    : '';
  let body = '';
  if (block.content) {
    body = `<div class="md">${renderMarkdown(block.content)}${isStreaming ? '<span class="stream-caret"></span>' : ''}</div>`;
  } else if (isStreaming) {
    body = `<div class="md"><span class="thinking-dots"><i></i><i></i><i></i></span></div>`;
  }
  const copy = !isStreaming && block.content
    ? `<div class="msg-actions"><button class="msg-copy" type="button" data-copy="${escapeAttr(block.id)}" title="复制回答" aria-label="复制回答">${icon('copy')}<span>复制</span></button></div>`
    : '';
  return `<div class="msg msg-ai" data-block="${block.id}">
    <div class="ai-head"><div class="ai-avatar">A</div><span class="ai-name">调度 Agent</span><span class="ai-time">${timeText(block.ts)}</span></div>
    <div class="ai-body">${reasoning}${body}${copy}</div>
  </div>`;
}

function blockHTML(block) {
  if (block.type === 'user') {
    return `<div class="msg msg-user" data-block="${block.id}">
      <div class="bubble">${escapeHtml(block.text)}</div>
      <div class="time">${timeText(block.ts)}</div>
    </div>`;
  }
  if (block.type === 'assistant') {
    if (!block.content && !block.streaming && !block.reasoning) return '';
    return assistantHTML(block);
  }
  if (block.type === 'tool') return toolHTML(block);
  if (block.type === 'approval') return approvalHTML(block);
  if (block.type === 'error') {
    return `<div class="msg-error">${icon('alert')}<span>${escapeHtml(block.message)}</span></div>`;
  }
  return '';
}

function emptyStateHTML() {
  return `<div class="empty">
    <span class="empty-badge">${icon('sparkles')} TMS Agent · 自主执行</span>
    <h2>把重复调度交给 Agent，<br><em>你专注异常与决策</em></h2>
    <p class="lead">它能查订单、配载建单、派车、提货确认、审核回单——每一步都调用真实的 TMS 接口，并把过程与审计留在工作台里。</p>
    <div class="cap-grid">
      <div class="cap"><div class="cap-ico">${icon('search')}</div><b>查得清楚</b><span>订单余量、运单状态、回单待审、司机车辆，一次问全。</span></div>
      <div class="cap"><div class="cap-ico">${icon('package')}</div><b>配得准确</b><span>按剩余可配载量生成运单，绝不超配；支持批量调度。</span></div>
      <div class="cap"><div class="cap-ico">${icon('truck')}</div><b>派得下去</b><span>校验司机车辆归属，派车、提货确认一气呵成。</span></div>
      <div class="cap"><div class="cap-ico">${icon('clipboard')}</div><b>审得放心</b><span>回单通过/驳回留痕，驳回必须写清意见。</span></div>
    </div>
    <div class="empty-note">${icon('shield')} 全自动模式下的每个写操作都会记入审计文件，可随时回溯。</div>
  </div>`;
}

function updateToBottom() {
  const chat = $('#chat');
  const gap = chat.scrollHeight - chat.scrollTop - chat.clientHeight;
  $('#toBottom').hidden = gap < 160;
}

function renderChat({ keepScroll = false } = {}) {
  const chat = $('#chat');
  const nearBottom = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 120;
  const html = state.blocks.length ? state.blocks.map(blockHTML).join('') : emptyStateHTML();
  chat.innerHTML = `<div class="chat-inner">${html}</div>`;
  if (nearBottom || !keepScroll) chat.scrollTop = chat.scrollHeight;
  requestAnimationFrame(updateToBottom);
}

function renderStreaming() {
  const block = state.streamBlock;
  if (!block) return;
  const node = document.querySelector(`[data-block="${block.id}"]`);
  if (!node) {
    renderChat({ keepScroll: true });
    return;
  }
  if (block.reasoning) {
    let details = node.querySelector('.reasoning');
    if (!details) {
      renderChat({ keepScroll: true });
      return;
    }
    const p = details.querySelector('p');
    if (p) p.textContent = block.reasoning;
    const summary = details.querySelector('summary span');
    if (summary) summary.textContent = `${block.reasoning.length} 字`;
  }
  const md = node.querySelector('.md');
  if (md) md.innerHTML = `${renderMarkdown(block.content || '')}${block.streaming ? '<span class="stream-caret"></span>' : ''}`;
  else if (block.content) renderChat({ keepScroll: true });
  const chat = $('#chat');
  if (chat.scrollHeight - chat.scrollTop - chat.clientHeight < 220) chat.scrollTop = chat.scrollHeight;
  updateToBottom();
}

let streamRenderTimer = null;
function scheduleStreamRender() {
  if (streamRenderTimer) return;
  streamRenderTimer = requestAnimationFrame(() => {
    streamRenderTimer = null;
    renderStreaming();
  });
}

/* ------------------------------------------------------------------ Agent 事件 */

function ensureStreamBlock() {
  let block = state.streamBlock;
  if (block && block.streaming) return block;
  block = { id: uid('a'), type: 'assistant', content: '', reasoning: '', ts: Date.now(), streaming: true };
  state.blocks.push(block);
  state.streamBlock = block;
  renderChat({ keepScroll: true });
  return block;
}

function handleEvent(event) {
  state.lastSeq = Math.max(state.lastSeq, event.seq || 0);
  switch (event.type) {
    case 'run.start':
      state.running = true;
      state.runId = event.runId;
      state.stats = { steps: 0, tools: 0, prompt: 0, completion: 0 };
      state.steps = 0;
      state.startTs = Date.now();
      updateRunningUI();
      renderMonitor('running');
      break;
    case 'step.start':
      state.stats.steps = event.step;
      renderMonitor('running');
      break;
    case 'reasoning.delta': {
      const block = ensureStreamBlock();
      block.reasoning += event.text;
      if (!block.reasoningOpen && !block.content) block.reasoningOpen = true;
      scheduleStreamRender();
      break;
    }
    case 'assistant.delta': {
      const block = ensureStreamBlock();
      block.content += event.text;
      scheduleStreamRender();
      break;
    }
    case 'assistant.message': {
      const block = ensureStreamBlock();
      block.content = event.content || block.content;
      block.reasoning = event.reasoning || block.reasoning;
      block.streaming = false;
      block.reasoningOpen = false;
      if (!block.content && event.hasToolCalls) {
        block.hidden = true;
        block.content = '';
        block.reasoning = '';
      }
      state.streamBlock = null;
      renderChat({ keepScroll: true });
      break;
    }
    case 'tool.start': {
      const running = state.blocks.find((item) => item.type === 'assistant' && item.streaming);
      if (running) {
        running.streaming = false;
        state.streamBlock = null;
      }
      state.blocks.push({
        id: event.callId || uid('t'),
        type: 'tool',
        callId: event.callId,
        name: event.name,
        args: event.args || {},
        status: 'running',
        durationMs: null,
        preview: '',
      });
      state.stats.tools += 1;
      renderChat({ keepScroll: true });
      renderMonitor('running');
      break;
    }
    case 'tool.result': {
      const block = state.blocks.find((item) => item.type === 'tool' && item.callId === event.callId);
      if (block) {
        block.status = event.ok ? 'ok' : 'fail';
        block.durationMs = event.durationMs;
        block.preview = event.preview || '';
        block.error = event.error || '';
      }
      if (event.name === 'plan_update' && event.ok && event.data?.items && state.session) {
        state.session.plan = event.data.items;
        renderPlan();
      }
      renderChat({ keepScroll: true });
      renderMonitor('running');
      break;
    }
    case 'approval.request': {
      let block = state.blocks.find((item) => item.type === 'approval' && item.approvalId === event.approvalId);
      if (!block) {
        block = {
          id: event.approvalId,
          type: 'approval',
          approvalId: event.approvalId,
          callId: event.callId,
          name: event.name,
          label: event.label,
          description: event.description,
          args: event.args || {},
          status: 'pending',
          error: '',
          expiresAt: event.expiresAt,
        };
        state.blocks.push(block);
      }
      renderChat({ keepScroll: true });
      if (!$('#approvalDialog').open) openApprovalDialog(block);
      break;
    }
    case 'approval.result': {
      const block = state.blocks.find((item) => item.type === 'approval' && item.approvalId === event.approvalId);
      if (block) {
        block.status = event.approved ? 'approved' : 'rejected';
        block.error = event.error || '';
        if (event.args) block.args = event.args;
      }
      renderChat({ keepScroll: true });
      closeApprovalDialog(event.approvalId);
      toast(event.approved ? '已批准，正在执行该写操作' : event.error || '已拒绝该写操作', event.approved ? 'ok' : '');
      break;
    }
    case 'usage':
      state.stats.prompt = event.usage?.prompt || state.stats.prompt;
      state.stats.completion = event.usage?.completion || state.stats.completion;
      renderMonitor('running');
      break;
    case 'run.error':
      state.blocks.push({ id: uid('e'), type: 'error', message: event.message });
      renderChat({ keepScroll: true });
      break;
    case 'run.end':
      state.running = false;
      state.streamBlock = null;
      updateRunningUI();
      renderMonitor(event.status);
      refreshAudit();
      refreshStats({ silent: true });
      refreshSessions();
      if (state.sessionId) {
        setTimeout(() => loadSession(state.sessionId, { silent: true }), 250);
      }
      break;
    default:
      break;
  }
}

async function openStream(runId, fromSeq = 0) {
  state.streamAbort?.abort();
  const controller = new AbortController();
  state.streamAbort = controller;
  try {
    const res = await fetch(`/api/runs/${runId}/events?from=${fromSeq}`, { signal: controller.signal, credentials: 'include' });
    if (!res.ok || !res.body) {
      const text = await res.text();
      throw new Error(text.slice(0, 160) || `事件流连接失败（${res.status}）`);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let ended = false;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let index;
      while ((index = buffer.indexOf('\n\n')) >= 0) {
        const chunk = buffer.slice(0, index);
        buffer = buffer.slice(index + 2);
        const dataLine = chunk.split('\n').find((line) => line.startsWith('data:'));
        if (!dataLine) continue;
        let event;
        try {
          event = JSON.parse(dataLine.slice(5).trim());
        } catch {
          continue;
        }
        handleEvent(event);
        if (event.type === 'run.end') ended = true;
      }
    }
    if (!ended && state.running) {
      // 断流重连：从最后一条事件之后继续
      if (state.streamErrors < 3) {
        state.streamErrors += 1;
        setTimeout(() => openStream(runId, state.lastSeq), 900);
      } else {
        state.running = false;
        updateRunningUI();
        toast('事件流已断开，请刷新页面查看任务结果', 'err');
      }
    }
  } catch (err) {
    if (err.name === 'AbortError') return;
    state.running = false;
    updateRunningUI();
    toast(`事件流异常：${err.message}`, 'err');
    renderMonitor('failed');
  }
}

function updateRunningUI() {
  $('#stopBtn').hidden = !state.running;
  $('#sendBtn').disabled = !canSend();
  $('#input').disabled = false;
}

/* ------------------------------------------------------------------ 写操作审批 */

function openApprovalDialog(block) {
  const dialog = $('#approvalDialog');
  if (!dialog || !block) return;
  dialog.dataset.approvalId = block.approvalId;
  $('#approvalDialogTitle').textContent = block.label || block.name || '待确认操作';
  $('#approvalDialogDesc').textContent = block.description || '该操作会修改 TMS 数据，请核对参数。';
  $('#approvalDialogArgs').value = JSON.stringify(block.args || {}, null, 2);
  $('#approvalDialogKey').value = '';
  $('#approvalDialogHint').classList.remove('err');
  $('#approvalDialogHint').textContent = '只有核对无误并输入正确密钥，写操作才会真正执行。';
  if (!dialog.open) dialog.showModal?.();
}

function closeApprovalDialog(approvalId = null) {
  const dialog = $('#approvalDialog');
  if (!dialog) return;
  if (approvalId && dialog.dataset.approvalId !== approvalId) return;
  if (dialog.open) dialog.close?.();
  delete dialog.dataset.approvalId;
}

async function decideApproval(approve) {
  const dialog = $('#approvalDialog');
  const id = dialog.dataset.approvalId;
  if (!id) return;
  let args;
  try {
    args = JSON.parse($('#approvalDialogArgs').value || '{}');
  } catch {
    $('#approvalDialogHint').textContent = '操作参数不是合法 JSON，请修改后再确认。';
    $('#approvalDialogHint').classList.add('err');
    return;
  }
  if (!args || typeof args !== 'object' || Array.isArray(args)) {
    $('#approvalDialogHint').textContent = '操作参数必须是一个 JSON 对象。';
    $('#approvalDialogHint').classList.add('err');
    return;
  }
  const key = $('#approvalDialogKey').value;
  if (approve && !key) {
    $('#approvalDialogHint').textContent = '请输入授权密钥后再批准。';
    $('#approvalDialogHint').classList.add('err');
    $('#approvalDialogKey').focus();
    return;
  }
  $('#approvalConfirm').disabled = true;
  $('#approvalReject').disabled = true;
  try {
    await api(`/api/approvals/${id}`, {
      method: 'POST',
      body: JSON.stringify(approve ? { approve: true, key, args } : { approve: false }),
    });
    dialog.close?.();
    delete dialog.dataset.approvalId;
  } catch (err) {
    $('#approvalDialogHint').textContent = err.message;
    $('#approvalDialogHint').classList.add('err');
  } finally {
    $('#approvalConfirm').disabled = false;
    $('#approvalReject').disabled = false;
  }
}

/* ------------------------------------------------------------------ 图片识别 */

function fileToDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error('图片读取失败'));
    reader.readAsDataURL(file);
  });
}

function renderAttachment() {
  const bar = $('#attachmentBar');
  const att = state.attachment;
  if (!att) {
    bar.hidden = true;
    return;
  }
  bar.hidden = false;
  $('#attachmentThumb').src = att.dataUrl || '';
  $('#attachmentName').textContent = att.name || '图片';
  if (att.status === 'recognizing') $('#attachmentInfo').textContent = '正在识别图片…';
  else if (att.status === 'error') $('#attachmentInfo').textContent = `识别失败：${att.error || '未知错误'}`;
  else if (att.ocr) $('#attachmentInfo').textContent = `识别成功 · ${Object.keys(att.ocr.fields || {}).length} 个字段 · 请核对后发送`;
  else $('#attachmentInfo').textContent = '已选择图片';
}

function clearAttachment() {
  state.attachment = null;
  $('#imageInput').value = '';
  renderAttachment();
  updateRunningUI();
}

async function runOcrForAttachment() {
  const att = state.attachment;
  if (!att) return;
  att.status = 'recognizing';
  att.error = '';
  renderAttachment();
  updateRunningUI();
  try {
    const out = await api('/api/ocr', {
      method: 'POST',
      body: JSON.stringify({
        fileName: att.name,
        mime: att.mime,
        dataBase64: att.dataUrl.split(',')[1] || '',
        formKey: $('#ocrForm').value,
      }),
    });
    att.status = 'done';
    att.ocr = out.result?.data || null;
  } catch (err) {
    att.status = 'error';
    att.error = err.message;
    toast(`图片识别失败：${err.message}`, 'err');
  }
  renderAttachment();
  updateRunningUI();
}

async function handleImageFile(file) {
  if (!file) return;
  if (!['image/png', 'image/jpeg', 'image/jpg'].includes(file.type)) {
    toast('只支持 JPG / PNG 图片', 'err');
    return;
  }
  if (file.size > 5 * 1024 * 1024) {
    toast('图片最多 5MB，请压缩后重试', 'err');
    return;
  }
  try {
    const dataUrl = await fileToDataUrl(file);
    state.attachment = { name: file.name, mime: file.type, dataUrl, status: 'recognizing', ocr: null, error: '' };
    renderAttachment();
    updateRunningUI();
    await runOcrForAttachment();
  } catch (err) {
    toast(err.message, 'err');
  }
}

function attachmentPrompt(att) {
  const data = att.ocr || {};
  const compact = {
    formKey: data.formKey || $('#ocrForm').value,
    formTitle: data.formTitle || '',
    fields: data.fields || {},
    needsConfirm: data.needsConfirm || [],
    rejected: data.rejected || [],
    missing: data.missing || [],
    message: data.message || '',
  };
  return `【图片识别结果 · ${compact.formTitle || compact.formKey} · ${att.name}】\n${JSON.stringify(compact, null, 2)}\n\n请根据以上识别结果，结合当前会话继续处理。`;
}

/* ------------------------------------------------------------------ 会话操作 */

async function refreshSessions() {
  try {
    const { rows } = await api('/api/sessions');
    state.sessions = rows;
    renderSessions();
  } catch {
    /* 列表刷新失败不阻塞 */
  }
}

async function loadSession(id, { silent = false } = {}) {
  try {
    const { session, running } = await api(`/api/sessions/${id}`);
    closeApprovalDialog();
    clearAttachment();
    state.session = session;
    state.sessionId = session.id;
    state.mode = session.mode === 'readonly' ? 'readonly' : 'auto';
    state.blocks = buildBlocks(session);
    state.running = Boolean(running);
    state.stats = {
      steps: session.runs?.[0]?.steps || 0,
      tools: state.blocks.filter((b) => b.type === 'tool').length,
      prompt: session.usage?.prompt || 0,
      completion: session.usage?.completion || 0,
    };
    $('#sessionTitle').textContent = session.title || '新任务';
    $('#sessionMeta').textContent = `${session.messages.length} 条消息 · ${session.runs.length} 次执行 · 更新于 ${timeText(session.updatedAt)}`;
    syncModeButtons();
    renderPlan();
    renderChat();
    renderMonitor(running ? 'running' : session.runs?.[0]?.status);
    renderSessions();
    updateRunningUI();
    const activeRun = (session.runs || []).find((run) => run.status === 'running');
    if (running && activeRun) {
      state.runId = activeRun.id;
      state.lastSeq = 0;
      state.streamErrors = 0;
      openStream(activeRun.id, 0);
    }
  } catch (err) {
    if (!silent) toast(err.message, 'err');
  }
}

function newTask() {
  closeApprovalDialog();
  clearAttachment();
  state.session = null;
  state.sessionId = null;
  state.blocks = [];
  state.running = false;
  state.runId = null;
  state.stats = { steps: 0, tools: 0, prompt: 0, completion: 0 };
  state.streamBlock = null;
  renderPlan();
  $('#sessionTitle').textContent = '新任务';
  $('#sessionMeta').textContent = '描述你的调度需求，Agent 会先查后写';
  renderChat();
  renderMonitor();
  renderSessions();
  updateRunningUI();
  $('#input').focus();
  $('#app').classList.remove('nav-open');
}

async function deleteSession(id) {
  if (!window.confirm('删除这个任务及其消息记录？')) return;
  try {
    await api(`/api/sessions/${id}`, { method: 'DELETE' });
    if (state.sessionId === id) newTask();
    await refreshSessions();
    toast('任务已删除');
  } catch (err) {
    toast(err.message, 'err');
  }
}

async function togglePin(id) {
  const target = state.sessions.find((item) => item.id === id);
  if (!target) return;
  try {
    await api(`/api/sessions/${id}`, { method: 'PATCH', body: JSON.stringify({ pinned: !target.pinned }) });
    await refreshSessions();
    toast(target.pinned ? '已取消置顶' : '已置顶');
  } catch (err) {
    toast(err.message, 'err');
  }
}

async function exportSession() {
  if (!state.sessionId) {
    toast('请先打开一个任务', 'err');
    return;
  }
  try {
    const { filename, content } = await api(`/api/sessions/${state.sessionId}/export`);
    const url = URL.createObjectURL(new Blob([content], { type: 'text/markdown;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast('已导出 Markdown');
  } catch (err) {
    toast(err.message, 'err');
  }
}

function syncModeButtons() {
  $$('#modeSwitch button').forEach((button) => {
    button.classList.toggle('on', button.dataset.mode === state.mode);
  });
  $('#modeHint').textContent =
    state.mode === 'auto' ? '全自动模式：写操作会弹出人工确认，需输入授权密钥' : '只读模式：只能查询与分析，写操作会被拦截';
  renderMonitor();
}

async function setMode(mode) {
  state.mode = mode === 'readonly' ? 'readonly' : 'auto';
  syncModeButtons();
  if (state.sessionId) {
    try {
      await api(`/api/sessions/${state.sessionId}`, { method: 'PATCH', body: JSON.stringify({ mode: state.mode }) });
    } catch {
      /* 保存失败下次发送会带上 mode */
    }
  }
}

/* ------------------------------------------------------------------ 发送 */

function autoGrow() {
  const input = $('#input');
  input.style.height = 'auto';
  input.style.height = `${Math.min(168, input.scrollHeight)}px`;
}

async function send() {
  const input = $('#input');
  const typed = input.value.trim();
  const att = state.attachment;
  if (!typed && !att?.ocr) return;
  if (state.running) {
    toast('当前任务还在执行，请等待完成或先停止', 'err');
    return;
  }
  if (att?.status === 'recognizing') {
    toast('图片还在识别中，请稍候', 'err');
    return;
  }
  const title = (typed || `图片识别·${att?.name || '图片'}`).slice(0, 26);
  const text = att?.ocr ? [typed, attachmentPrompt(att)].filter(Boolean).join('\n\n') : typed;
  input.value = '';
  autoGrow();
  $('#sendBtn').disabled = true;

  try {
    if (!state.sessionId) {
      const { session } = await api('/api/sessions', { method: 'POST', body: JSON.stringify({ title }) });
      state.session = session;
      state.sessionId = session.id;
      $('#sessionTitle').textContent = session.title;
      $('#sessionMeta').textContent = '刚刚创建 · 正在执行';
    }
    state.blocks.push({ id: uid('u'), type: 'user', text, ts: Date.now() });
    renderChat();
    renderSessions();

    const { run } = await api(`/api/sessions/${state.sessionId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ text, mode: state.mode }),
    });
    if (att) clearAttachment();
    state.running = true;
    state.runId = run.id;
    state.lastSeq = 0;
    state.streamErrors = 0;
    state.stats = { steps: 0, tools: 0, prompt: 0, completion: 0 };
    updateRunningUI();
    renderMonitor('running');
    openStream(run.id, 0);
    refreshSessions();
  } catch (err) {
    if (!$('#input').value.trim()) {
      $('#input').value = typed;
      autoGrow();
    }
    updateRunningUI();
    toast(err.message, 'err');
    renderMonitor('failed');
  }
}

async function stopRun() {
  if (!state.runId) return;
  try {
    const result = await api(`/api/runs/${state.runId}/cancel`, { method: 'POST' });
    toast(result.message || '已发送停止指令');
    state.running = false;
    updateRunningUI();
    renderMonitor('canceled');
  } catch (err) {
    toast(err.message, 'err');
  }
}

/* ------------------------------------------------------------------ 启动与事件绑定 */

function bind() {
  $('#newTask').addEventListener('click', newTask);
  $('#exportBtn').addEventListener('click', exportSession);
  $('#helpBtn').addEventListener('click', () => {
    const dialog = $('#helpDialog');
    if (typeof dialog.showModal === 'function') dialog.showModal();
    else dialog.setAttribute('open', '');
  });
  $('#helpClose').addEventListener('click', () => $('#helpDialog').close?.());
  $('#helpDialog').addEventListener('click', (event) => {
    if (event.target === event.currentTarget) event.currentTarget.close?.();
  });
  $('#sessionSearch').addEventListener('input', (event) => {
    state.searchQuery = event.target.value;
    renderSessions();
  });
  $('#sessionSearch').addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      event.target.value = '';
      state.searchQuery = '';
      renderSessions();
    }
  });
  window.addEventListener('keydown', (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      const input = $('#sessionSearch');
      input.focus();
      input.select();
    }
  });
  $('#menuBtn').addEventListener('click', () => $('#app').classList.toggle('nav-open'));
  $('#backdrop').addEventListener('click', () => $('#app').classList.remove('nav-open'));
  $('#sendBtn').addEventListener('click', send);
  $('#stopBtn').addEventListener('click', stopRun);
  $('#imageBtn').addEventListener('click', () => $('#imageInput').click());
  $('#imageInput').addEventListener('change', (event) => {
    handleImageFile(event.target.files?.[0]);
    event.target.value = '';
  });
  $('#attachmentRemove').addEventListener('click', clearAttachment);
  $('#ocrForm').addEventListener('change', () => {
    if (state.attachment) runOcrForAttachment();
  });
  $('#approvalConfirm').addEventListener('click', () => decideApproval(true));
  $('#approvalReject').addEventListener('click', () => decideApproval(false));
  $('#approvalDialog').addEventListener('close', () => delete $('#approvalDialog').dataset.approvalId);

  $('#backendStatus').addEventListener('click', () => refreshBackend());
  $('#backendStatus').addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      refreshBackend();
    }
  });
  $('#toBottom').addEventListener('click', () => {
    $('#chat').scrollTo({ top: $('#chat').scrollHeight, behavior: 'smooth' });
  });
  $('#chat').addEventListener('scroll', updateToBottom, { passive: true });
  $('#chat').addEventListener('click', (event) => {
    const open = event.target.closest('[data-approval-open]');
    if (!open) return;
    const block = state.blocks.find((item) => item.type === 'approval' && item.approvalId === open.dataset.approvalOpen);
    if (block) openApprovalDialog(block);
  });
  $('#chat').addEventListener('click', async (event) => {
    const button = event.target.closest('[data-copy]');
    if (!button) return;
    const block = state.blocks.find((item) => item.id === button.dataset.copy);
    if (!block?.content) return;
    const ok = await copyText(block.content);
    if (!ok) {
      toast('复制失败，请手动选择文本复制', 'err');
      return;
    }
    const label = button.querySelector('span');
    if (label) label.textContent = '已复制';
    button.classList.add('copied');
    toast('已复制到剪贴板', 'ok');
    setTimeout(() => {
      button.classList.remove('copied');
      if (label) label.textContent = '复制';
    }, 1500);
  });

  $('#input').addEventListener('input', () => {
    autoGrow();
    $('#sendBtn').disabled = !canSend();
  });
  $('#input').addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      send();
    }
  });

  $('#modeSwitch').addEventListener('click', (event) => {
    const button = event.target.closest('button[data-mode]');
    if (button) setMode(button.dataset.mode);
  });

  $('#chips').addEventListener('click', (event) => {
    const chip = event.target.closest('[data-prompt]');
    if (!chip) return;
    $('#input').value = chip.dataset.prompt;
    autoGrow();
    $('#input').focus();
    $('#sendBtn').disabled = !canSend();
  });

  $('#sessionList').addEventListener('click', (event) => {
    const pin = event.target.closest('[data-pin]');
    if (pin) {
      event.stopPropagation();
      togglePin(pin.dataset.pin);
      return;
    }
    const del = event.target.closest('[data-del]');
    if (del) {
      event.stopPropagation();
      deleteSession(del.dataset.del);
      return;
    }
    const item = event.target.closest('[data-session]');
    if (item) {
      loadSession(item.dataset.session);
      $('#app').classList.remove('nav-open');
    }
  });
}

function renderChips() {
  const chips = [
    ['看一下全局待处理', ['tms_overview']],
    ['把可配载订单配载给宁波顺达', ['batch_dispatch']],
    ['给待提货运单派车', ['shipment_assign']],
    ['审核待审核回单', ['pod_audit']],
    ['生成今日运营日报', ['ops_daily_report']],
    ['新增一个承运商和司机', ['carrier_create', 'driver_create']],
    ['修改待提货运单的备注', ['shipment_update']],
    ['查一下司机和车辆档案', ['driver_list', 'vehicle_list']],
    ['查看我的订单和运单', ['order_list', 'shipment_list']],
  ];
  const available = (names) => names.every((name) => state.tools.some((tool) => tool.name === name));
  const prompts = chips.filter(([, names]) => !state.tools.length || available(names)).map(([text]) => text);
  $('#chips').innerHTML = prompts
    .map((prompt) => `<button class="chip" type="button" data-prompt="${escapeAttr(prompt)}">${escapeHtml(prompt)}</button>`)
    .join('');
}

function hasPermission(permission) {
  const list = state.permissions || [];
  return list.includes('*:*:*') || list.includes(permission);
}

function applyPermissionUI() {
  const showOcr = hasPermission('tms:assistant:fill');
  for (const id of ['imageBtn', 'ocrForm']) {
    const el = document.getElementById(id);
    if (el) el.style.display = showOcr ? '' : 'none';
  }
}

async function boot() {
  if (new URLSearchParams(window.location.search).get('embed') === '1') document.body.classList.add('embed');
  bind();
  renderChips();
  renderMonitor();
  try {
    const boot = await api('/api/bootstrap');
    state.ui = boot.ui;
    state.tools = boot.tools || [];
    state.permissions = boot.user?.permissions || [];
    state.sessions = boot.sessions || [];
    state.models = [boot.model];
    state.mode = boot.policy?.defaultMode === 'readonly' ? 'readonly' : 'auto';
    document.title = boot.ui.title || document.title;
    $('#modelName').textContent = boot.model;
    $('#modeHint').textContent =
      state.mode === 'auto' ? '全自动模式：写操作会弹出人工确认，需输入授权密钥' : '只读模式：只能查询与分析，写操作会被拦截';
    renderTools();
    renderChips();
    applyPermissionUI();
    renderSessions();
    syncModeButtons();
    if (boot.sessions?.length) {
      await loadSession(boot.sessions[0].id, { silent: true });
    } else {
      renderChat();
    }
    refreshBackend();
    refreshAudit();
    refreshStats({ silent: true });
    setInterval(() => refreshBackend({ silent: true }), 30000);
    setInterval(() => refreshStats({ silent: true }), 60000);
  } catch (err) {
    toast(`工作台初始化失败：${err.message}`, 'err');
    $('#chat').innerHTML = `<div class="chat-inner"><div class="msg-error">${icon('alert')}<span>无法连接工作台服务：${escapeHtml(
      err.message
    )}</span></div></div>`;
  }
}

boot();
