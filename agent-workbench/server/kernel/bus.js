/**
 * 运行事件总线：每个 run 一条事件流，先写缓冲再推给 SSE 订阅者。
 *
 * 浏览器可能在 run 已经开始之后才连上 SSE，所以事件必须先落缓冲、支持从 seq 回放，
 * 这和 DSH Web 端“会话事件流”的做法一致。
 */
export class RunBus {
  constructor({ maxEventsPerRun = 4000 } = {}) {
    this.maxEventsPerRun = maxEventsPerRun;
    this.runs = new Map();
  }

  #entry(runId) {
    let entry = this.runs.get(runId);
    if (!entry) {
      entry = { events: [], subs: new Set(), closed: false, seq: 0 };
      this.runs.set(runId, entry);
    }
    return entry;
  }

  emit(runId, event) {
    const entry = this.#entry(runId);
    const payload = { ...event, seq: ++entry.seq, ts: event.ts || Date.now() };
    entry.events.push(payload);
    if (entry.events.length > this.maxEventsPerRun) entry.events.splice(0, entry.events.length - this.maxEventsPerRun);
    for (const sub of entry.subs) {
      try {
        sub(payload);
      } catch {
        /* 订阅者异常不能影响 agent 主循环 */
      }
    }
    return payload;
  }

  /** 从 fromSeq（含）回放并订阅后续事件 */
  subscribe(runId, fromSeq, listener) {
    const entry = this.#entry(runId);
    const from = Math.max(0, Number(fromSeq) || 0);
    for (const event of entry.events) {
      if (event.seq > from) listener(event);
    }
    entry.subs.add(listener);
    return () => entry.subs.delete(listener);
  }

  events(runId) {
    return this.runs.get(runId)?.events || [];
  }

  finish(runId) {
    const entry = this.runs.get(runId);
    if (entry) entry.closed = true;
  }

  isClosed(runId) {
    return this.runs.get(runId)?.closed || false;
  }
}
