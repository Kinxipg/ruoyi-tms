import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';

/**
 * 会话存储：一个会话一个 JSON 文件，写入采用 tmp + rename 的原子替换。
 *
 * 对应 DSH 的 `dsh-session` 层：会话是“消息 + 运行记录 + 用量”的持久化容器，
 * Agent 每完成一步都会保存，刷新页面或重启服务后可以接着聊。
 */
export class SessionStore {
  constructor(dir) {
    this.dir = dir;
  }

  async init() {
    await fs.mkdir(this.dir, { recursive: true });
  }

  #file(id) {
    if (!/^[a-z0-9_-]{6,64}$/i.test(id)) throw new Error('非法的会话 ID');
    return path.join(this.dir, `${id}.json`);
  }

  async create({ title = '新任务', mode = 'auto', ownerId = null, ownerName = '' } = {}) {
    const now = new Date().toISOString();
    const session = {
      id: `s_${Date.now().toString(36)}${crypto.randomBytes(3).toString('hex')}`,
      title,
      mode,
      ownerId: ownerId === null || ownerId === undefined ? null : String(ownerId),
      ownerName,
      pinned: false,
      plan: [],
      createdAt: now,
      updatedAt: now,
      messages: [],
      runs: [],
      usage: { prompt: 0, completion: 0, total: 0 },
    };
    await this.save(session);
    return session;
  }

  async get(id) {
    try {
      const raw = await fs.readFile(this.#file(id), 'utf8');
      const session = JSON.parse(raw);
      session.messages ||= [];
      session.runs ||= [];
      session.usage ||= { prompt: 0, completion: 0, total: 0 };
      session.pinned = Boolean(session.pinned);
      session.plan ||= [];
      session.ownerId = session.ownerId === undefined ? null : session.ownerId;
      session.ownerName ||= '';
      return session;
    } catch (err) {
      if (err.code === 'ENOENT') return null;
      throw err;
    }
  }

  async save(session) {
    session.updatedAt = new Date().toISOString();
    const file = this.#file(session.id);
    const tmp = `${file}.${process.pid}.tmp`;
    await fs.writeFile(tmp, JSON.stringify(session, null, 2), 'utf8');
    await fs.rename(tmp, file);
    return session;
  }

  async delete(id) {
    await fs.rm(this.#file(id), { force: true });
  }

  async list() {
    let names = [];
    try {
      names = await fs.readdir(this.dir);
    } catch {
      return [];
    }
    const items = [];
    for (const name of names) {
      if (!name.endsWith('.json')) continue;
      try {
        const session = await this.get(name.slice(0, -5));
        if (!session) continue;
        const last = [...session.messages].reverse().find((m) => m.role === 'assistant' || m.role === 'user');
        items.push({
          id: session.id,
          title: session.title,
          mode: session.mode,
          ownerId: session.ownerId,
          ownerName: session.ownerName,
          pinned: Boolean(session.pinned),
          planCount: (session.plan || []).length,
          createdAt: session.createdAt,
          updatedAt: session.updatedAt,
          messageCount: session.messages.length,
          runCount: session.runs.length,
          running: session.runs.some((r) => r.status === 'running'),
          lastText: last ? String(last.content || '').replace(/\s+/g, ' ').slice(0, 80) : '',
          usage: session.usage,
        });
      } catch {
        /* 单个坏文件跳过，不影响列表 */
      }
    }
    return items.sort(
      (a, b) => Number(b.pinned) - Number(a.pinned) || String(b.updatedAt).localeCompare(String(a.updatedAt))
    );
  }
}
