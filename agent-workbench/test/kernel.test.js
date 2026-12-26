import { test, describe, before, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

import { ToolRegistry, shrink } from '../server/kernel/tools.js';
import { SessionStore } from '../server/kernel/session.js';
import { RunBus } from '../server/kernel/bus.js';
import { ApprovalManager } from '../server/kernel/approval.js';
import { buildSystemPrompt } from '../server/kernel/prompt.js';
import { registerPlanTools } from '../server/kernel/plan-tools.js';
import { estimateTokens } from '../server/kernel/llm.js';
import { registerTmsTools } from '../server/tms/tools.js';
import { TMS_TOOL_PERMISSIONS, hasRequiredPermissions } from '../server/tms/permissions.js';
import { UserAuth } from '../server/user-auth.js';

const echoSchema = { type: 'object', properties: { text: { type: 'string' } } };

function makeRegistry(options = {}) {
  const audits = [];
  const registry = new ToolRegistry({ onAudit: (record) => audits.push(record), ...options });
  registry.register({
    name: 'demo_read',
    label: '演示查询',
    description: '回显参数',
    parameters: echoSchema,
    handler: async (args) => ({ echo: args.text || '' }),
  });
  registry.register({
    name: 'demo_write',
    label: '演示写入',
    description: '写操作',
    permission: 'write',
    parameters: echoSchema,
    handler: async () => ({ written: true }),
  });
  registry.register({
    name: 'demo_slow',
    label: '慢工具',
    description: '用于超时测试',
    parameters: { type: 'object', properties: {} },
    timeoutMs: 40,
    handler: () => new Promise((resolve) => setTimeout(() => resolve({ done: true }), 250)),
  });
  return { registry, audits };
}

describe('ToolRegistry', () => {
  test('注册与清单：包含名称、权限、分类', () => {
    const { registry } = makeRegistry();
    const names = registry.list().map((tool) => tool.name);
    assert.deepEqual(names, ['demo_read', 'demo_write', 'demo_slow']);
    assert.equal(registry.list().find((tool) => tool.name === 'demo_write').permission, 'write');
    assert.equal(registry.openaiTools()[0].type, 'function');
  });

  test('非法工具名 / 重复注册 / 缺字段会被拒绝', () => {
    const registry = new ToolRegistry();
    assert.throws(() => registry.register({ name: 'Bad Name', description: 'x', parameters: echoSchema, handler: () => 1 }));
    assert.throws(() => registry.register({ name: 'ok_name', description: '', parameters: echoSchema, handler: () => 1 }));
    assert.throws(() => registry.register({ name: 'ok_name', description: 'x', parameters: { type: 'array' }, handler: () => 1 }));
    registry.register({ name: 'ok_name', description: 'x', parameters: echoSchema, handler: () => 1 });
    assert.throws(() => registry.register({ name: 'ok_name', description: 'x', parameters: echoSchema, handler: () => 1 }));
  });

  test('只读模式下写工具被拦截，读工具正常', async () => {
    const { registry, audits } = makeRegistry();
    const blocked = await registry.execute('demo_write', {}, { mode: 'readonly', sessionId: 's1' });
    assert.equal(blocked.ok, false);
    assert.match(blocked.error, /只读模式/);
    assert.equal(audits.length, 1, '被拦截的写操作要记审计');
    assert.equal(audits[0].tool, 'demo_write');

    const read = await registry.execute('demo_read', { text: '你好' }, { mode: 'readonly' });
    assert.equal(read.ok, true);
    assert.equal(read.data.echo, '你好');
  });

  test('全自动模式写工具放行并记审计', async () => {
    const { registry, audits } = makeRegistry();
    const result = await registry.execute('demo_write', {}, { mode: 'auto', sessionId: 's1' });
    assert.equal(result.ok, true);
    assert.equal(result.data.written, true);
    assert.equal(audits.at(-1).tool, 'demo_write');
  });

  test('未知工具、非法参数、超时都返回结构化错误', async () => {
    const { registry } = makeRegistry();
    const unknown = await registry.execute('nope', {}, { mode: 'auto' });
    assert.equal(unknown.ok, false);
    assert.match(unknown.error, /未知工具/);

    const badArgs = await registry.execute('demo_read', [], { mode: 'auto' });
    assert.equal(badArgs.ok, false);
    assert.match(badArgs.error, /JSON 对象/);

    const slow = await registry.execute('demo_slow', {}, { mode: 'auto' });
    assert.equal(slow.ok, false);
    assert.match(slow.error, /超时/);
  });

  test('结果裁剪：数组标记截断，小结果原样返回', () => {
    const small = shrink({ a: 1 }, 100);
    assert.equal(small.truncated, false);
    assert.deepEqual(small.value, { a: 1 });

    const big = shrink(Array.from({ length: 100 }, (_, i) => ({ i, text: 'x'.repeat(50) })), 500);
    assert.equal(big.truncated, true);
    assert.equal(big.value._truncated, true);
    assert.ok(big.value.items.length > 0);
  });
});

describe('SessionStore', () => {
  let dir;
  let store;

  before(async () => {
    dir = await fs.mkdtemp(path.join(os.tmpdir(), 'tms-agent-test-'));
    store = new SessionStore(dir);
    await store.init();
  });

  after(async () => {
    await fs.rm(dir, { recursive: true, force: true });
  });

  test('创建、保存、读取、列表、删除', async () => {
    const session = await store.create({ title: '测试任务', mode: 'readonly' });
    assert.match(session.id, /^s_/);
    assert.equal(session.messages.length, 0);

    session.messages.push({ id: 'm1', role: 'user', content: '看一下订单', ts: new Date().toISOString() });
    session.runs.push({ id: 'r1', status: 'succeeded', steps: 2 });
    await store.save(session);

    const loaded = await store.get(session.id);
    assert.equal(loaded.title, '测试任务');
    assert.equal(loaded.mode, 'readonly');
    assert.equal(loaded.messages.length, 1);

    const list = await store.list();
    assert.equal(list.length, 1);
    assert.equal(list[0].messageCount, 1);
    assert.equal(list[0].running, false);
    assert.match(list[0].lastText, /看一下订单/);

    await store.delete(session.id);
    assert.equal(await store.get(session.id), null);
  });

  test('非法会话 ID 被拒绝', async () => {
    await assert.rejects(() => store.get('../etc/passwd'), /非法的会话 ID/);
  });

  test('running 标记来自未结束的运行', async () => {
    const session = await store.create({ title: '运行中' });
    session.runs.push({ id: 'r9', status: 'running' });
    await store.save(session);
    const list = await store.list();
    assert.equal(list.find((item) => item.id === session.id).running, true);
  });
});

describe('RunBus', () => {
  test('事件递增 seq，支持从指定位置回放并继续订阅', () => {
    const bus = new RunBus();
    bus.emit('run1', { type: 'run.start' });
    bus.emit('run1', { type: 'assistant.delta', text: '你' });
    bus.emit('run1', { type: 'assistant.delta', text: '好' });

    const seen = [];
    const unsubscribe = bus.subscribe('run1', 1, (event) => seen.push(event));
    assert.deepEqual(seen.map((event) => event.seq), [2, 3]);

    bus.emit('run1', { type: 'run.end', status: 'succeeded' });
    assert.deepEqual(seen.map((event) => event.type), ['assistant.delta', 'assistant.delta', 'run.end']);

    unsubscribe();
    bus.emit('run1', { type: 'ignored' });
    assert.equal(seen.length, 3);
    assert.equal(bus.events('run1').length, 5);
  });

  test('finish/isClosed 标记运行结束', () => {
    const bus = new RunBus();
    bus.emit('x', { type: 'run.start' });
    assert.equal(bus.isClosed('x'), false);
    bus.finish('x');
    assert.equal(bus.isClosed('x'), true);
    assert.equal(bus.isClosed('never-seen'), false);
  });
});

describe('会话计划与新增工具', () => {
  test('SessionStore 持久化 pinned 与 plan，置顶排在最前', async () => {
    const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'tms-agent-plan-test-'));
    const store = new SessionStore(dir);
    await store.init();
    const session = await store.create({ title: '置顶测试' });
    assert.equal(session.pinned, false);
    assert.deepEqual(session.plan, []);
    session.pinned = true;
    session.plan = [{ id: 'p1', title: '查订单', status: 'doing', note: '' }];
    await store.save(session);
    const list = await store.list();
    assert.equal(list[0].id, session.id);
    assert.equal(list[0].pinned, true);
    assert.equal(list[0].planCount, 1);
    const loaded = await store.get(session.id);
    assert.equal(loaded.plan[0].title, '查订单');
    await fs.rm(dir, { recursive: true, force: true });
  });

  test('plan_update 校验并写入会话 plan', async () => {
    const registry = new ToolRegistry();
    registerPlanTools(registry);
    const session = { plan: [] };
    const result = await registry.execute(
      'plan_update',
      {
        items: [
          { title: '查订单', status: 'doing' },
          { title: '配载建单', status: 'pending', note: '等待司机' },
        ],
      },
      { mode: 'readonly', session }
    );
    assert.equal(result.ok, true);
    assert.equal(session.plan.length, 2);
    assert.equal(session.plan[0].id, 'p1');
    assert.match(result.data.summary, /2 项/);
    const bad = await registry.execute('plan_update', { items: [{ title: '', status: 'done' }] }, { mode: 'auto', session });
    assert.equal(bad.ok, false);
  });

  test('TMS 工具注册表覆盖全流程，共 41 个', () => {
    const registry = new ToolRegistry();
    registerTmsTools(registry, {
      client: { baseUrl: 'http://127.0.0.1:8082' },
      config: { tms: { carriers: [] }, policy: { maxBatch: 50 } },
    });
    const names = registry.list().map((tool) => tool.name);
    assert.equal(names.length, 41);
    for (const name of [
      'order_update', 'shipment_timeline', 'pod_batch_audit', 'ops_daily_report',
      'order_update_details', 'order_delete', 'order_parse_address', 'order_calculate_distance',
      'shipment_update', 'shipment_delete', 'shipment_accept', 'pod_submit',
      'carrier_get', 'carrier_create', 'carrier_update', 'carrier_delete',
      'driver_get', 'driver_create', 'driver_update', 'driver_delete',
      'vehicle_get', 'vehicle_create', 'vehicle_update', 'vehicle_delete',
    ]) {
      assert.ok(names.includes(name), `缺少工具 ${name}`);
    }
  });
});

describe('系统提示词与 token 估算', () => {
  test('全自动与只读模式的提示词强调不同边界', () => {
    const auto = buildSystemPrompt({ mode: 'auto', model: 'cn:hy4flash', today: new Date('2026-12-14T00:00:00+08:00') });
    assert.match(auto, /全自动执行/);
    assert.match(auto, /先查后写/);
    assert.match(auto, /2026/);

    const readonly = buildSystemPrompt({ mode: 'readonly', today: new Date('2026-12-14T00:00:00+08:00') });
    assert.match(readonly, /只读分析/);
    assert.match(readonly, /写操作都会被拦截/);
  });

  test('estimateTokens 随文本长度增长', () => {
    assert.equal(estimateTokens(''), 0);
    assert.ok(estimateTokens('你好，世界') > 0);
    assert.ok(estimateTokens('a'.repeat(1000)) > estimateTokens('a'.repeat(10)));
  });
});

describe('用户权限过滤', () => {
  test('41 个 TMS 工具都有权限映射，受限权限不能越权', () => {
    assert.equal(Object.keys(TMS_TOOL_PERMISSIONS).length, 41);
    assert.equal(hasRequiredPermissions(['*:*:*'], ['tms:driver:remove']), true);
    assert.equal(hasRequiredPermissions(['tms:order:list'], ['tms:order:list']), true);
    assert.equal(hasRequiredPermissions(['tms:order:list'], ['tms:driver:remove']), false);
    assert.equal(hasRequiredPermissions(['tms:shipment:add', 'tms:order:list'], ['tms:shipment:add', 'tms:order:list']), true);
  });

  test('ToolRegistry 按 permissions 过滤并保留无参全量兼容', () => {
    const registry = new ToolRegistry();
    registry.register({
      name: 'perm_read',
      label: '权限读',
      description: '测试权限',
      parameters: { type: 'object', properties: {} },
      requiredPermissions: ['tms:order:list'],
      handler: async () => ({}),
    });
    assert.equal(registry.list().length, 1);
    assert.equal(registry.list(['tms:order:list'])[0].name, 'perm_read');
    assert.equal(registry.list(['tms:driver:remove']).length, 0);
  });

  test('未登录请求被 UserAuth 拒绝', async () => {
    const auth = new UserAuth({ config: { tms: { baseUrl: 'http://127.0.0.1:1' } }, fetchImpl: async () => { throw new Error('不应发起网络请求'); } });
    await assert.rejects(() => auth.authenticate({ headers: {} }), /未登录/);
  });
});

describe('写操作人工审批', () => {
  test('错误密钥不放行，正确密钥可修改参数并放行', async () => {
    const approvals = new ApprovalManager({ secret: 'test-secret', timeoutMs: 5000 });
    const request = approvals.create({
      runId: 'r1', sessionId: 's1', callId: 'c1', actorId: 7, userName: 'admin',
      name: 'order_create', label: '新建订单', args: { customerName: 'A' },
    });
    assert.equal(approvals.pendingCount, 1);
    assert.equal(approvals.decide(request.id, { userId: 8 }, { approve: true, key: 'test-secret' }).statusCode, 403);
    assert.equal(approvals.decide(request.id, { userId: 7 }, { approve: true, key: 'wrong' }).statusCode, 400);
    assert.equal(approvals.pendingCount, 1);
    const decided = approvals.decide(request.id, { userId: 7 }, { approve: true, key: 'test-secret', args: { customerName: 'B' } });
    assert.equal(decided.ok, true);
    const outcome = await request.promise;
    assert.equal(outcome.approved, true);
    assert.deepEqual(outcome.args, { customerName: 'B' });
    assert.equal(approvals.pendingCount, 0);
  });

  test('拒绝与取消都会结束待审批', async () => {
    const approvals = new ApprovalManager({ secret: 'k', timeoutMs: 5000 });
    const a = approvals.create({ runId: 'r1', sessionId: 's1', callId: 'c1', actorId: 1, name: 'x', args: {} });
    approvals.decide(a.id, { userId: 1 }, { approve: false });
    assert.equal((await a.promise).approved, false);
    const b = approvals.create({ runId: 'r2', sessionId: 's1', callId: 'c2', actorId: 1, name: 'x', args: {} });
    approvals.cancelRun('r2');
    assert.equal((await b.promise).approved, false);
    assert.equal(approvals.pendingCount, 0);
  });
});
