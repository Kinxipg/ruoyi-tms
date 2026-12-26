import crypto from 'node:crypto';
import { estimateTokens } from './llm.js';
import { buildSystemPrompt } from './prompt.js';
import { runWithUserToken } from '../tms/client.js';

const UI_PREVIEW_CHARS = 2600;

function shortId(prefix) {
  return `${prefix}_${Date.now().toString(36)}${crypto.randomBytes(2).toString('hex')}`;
}

function parseArgs(raw) {
  if (!raw || !String(raw).trim()) return {};
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : { value: parsed };
  } catch (err) {
    return { __parse_error: `参数不是合法 JSON：${err.message}`, __raw: String(raw).slice(0, 500) };
  }
}

/**
 * Agent 主循环：模型流式输出 → 收集工具调用 → 执行工具 → 回填 tool 消息 → 直到模型给出最终回答。
 *
 * 结构对应 DSH 的 `dsh-agent-loop`（默认 Agent 驱动）：一次 run 由若干 step 组成，
 * 每个 step 一次模型请求；工具执行结果作为下一 step 的上下文，直到没有新的工具调用。
 */
export class AgentRunner {
  constructor({ llm, tools, store, bus, config, logger = console, approvals = null }) {
    this.llm = llm;
    this.tools = tools;
    this.store = store;
    this.bus = bus;
    this.config = config;
    this.logger = logger;
    this.approvals = approvals;
    this.active = new Map();
  }

  get activeCount() {
    return this.active.size;
  }

  isRunning(sessionId) {
    return [...this.active.values()].some((item) => item.sessionId === sessionId);
  }

  /**
   * 启动一轮对话（不等待执行完成，通过事件流推送进度）
   * @returns {Promise<{run: object, session: object}>}
   */
  async start({ sessionId, text, mode, actor = null }) {
    const session = await this.store.get(sessionId);
    if (!session) throw new Error('会话不存在');
    if (this.isRunning(sessionId)) throw new Error('该会话已有任务正在执行，请等待完成或先停止');
    const content = String(text || '').trim();
    if (!content) throw new Error('消息不能为空');
    if (content.length > 4000) throw new Error('单条消息过长（上限 4000 字）');

    const effectiveMode = mode === 'readonly' ? 'readonly' : this.config.policy.defaultMode === 'readonly' && mode !== 'auto' ? 'readonly' : 'auto';

    const userMessage = { id: shortId('m'), role: 'user', content, ts: new Date().toISOString() };
    session.messages.push(userMessage);
    if (session.title === '新任务') session.title = content.replace(/\s+/g, ' ').slice(0, 26);
    session.mode = effectiveMode;

    const run = {
      id: shortId('run'),
      status: 'running',
      mode: effectiveMode,
      model: this.llm.model,
      startedAt: new Date().toISOString(),
      endedAt: null,
      steps: 0,
      usage: { prompt: 0, completion: 0, total: 0 },
    };
    session.runs.unshift(run);
    await this.store.save(session);

    this.bus.emit(run.id, {
      type: 'run.start',
      runId: run.id,
      sessionId,
      mode: effectiveMode,
      model: this.llm.model,
      title: session.title,
    });

    this.#run(session, run, actor).catch((err) => {
      this.logger.error?.(`[agent] run ${run.id} 未捕获异常：${err.stack || err.message}`);
      this.bus.emit(run.id, { type: 'run.error', message: err.message });
    });

    return { run, session };
  }

  cancel(runId, reason = '用户停止') {
    const entry = this.active.get(runId);
    if (!entry) return false;
    entry.cancelRequested = true;
    entry.reason = reason;
    this.approvals?.cancelRun(runId, reason);
    entry.controller.abort(reason);
    return true;
  }

  async #run(session, run, actor = null) {
    const controller = new AbortController();
    this.active.set(run.id, { controller, sessionId: session.id, cancelRequested: false });
    const startedAt = Date.now();
    let status = 'succeeded';
    const permissions = Array.isArray(actor?.permissions) ? actor.permissions : [];

    try {
      const apiMessages = this.#apiMessages(session, run.mode, permissions);
      const tools = this.tools.openaiTools(permissions);

      for (let step = 1; step <= this.config.llm.maxSteps; step += 1) {
        if (controller.signal.aborted) {
          status = 'canceled';
          break;
        }
        run.steps = step;
        this.bus.emit(run.id, { type: 'step.start', step });

        let content = '';
        let reasoning = '';
        let toolCalls = [];
        let usage = null;

        for await (const event of this.llm.stream({ messages: apiMessages, tools, signal: controller.signal })) {
          if (event.type === 'reasoning') {
            reasoning += event.text;
            this.bus.emit(run.id, { type: 'reasoning.delta', text: event.text });
          } else if (event.type === 'content') {
            content += event.text;
            this.bus.emit(run.id, { type: 'assistant.delta', text: event.text });
          } else if (event.type === 'done') {
            content = event.content ?? content;
            reasoning = event.reasoning ?? reasoning;
            toolCalls = event.toolCalls || [];
            usage = event.usage;
          }
        }

        if (controller.signal.aborted) {
          status = 'canceled';
          break;
        }

        const assistantMessage = {
          id: shortId('m'),
          role: 'assistant',
          content,
          ts: new Date().toISOString(),
        };
        if (reasoning) assistantMessage.reasoning = reasoning;
        if (toolCalls.length) {
          assistantMessage.tool_calls = toolCalls.map((call) => ({
            id: call.id || shortId('call'),
            type: 'function',
            function: { name: call.function?.name || '', arguments: call.function?.arguments || '{}' },
          }));
        }
        session.messages.push(assistantMessage);
        apiMessages.push({
          role: 'assistant',
          content,
          ...(assistantMessage.tool_calls ? { tool_calls: assistantMessage.tool_calls } : {}),
        });

        this.bus.emit(run.id, {
          type: 'assistant.message',
          messageId: assistantMessage.id,
          content,
          reasoning,
          hasToolCalls: Boolean(toolCalls.length),
        });

        if (usage) this.#recordUsage(session, run, usage, apiMessages);

        if (!toolCalls.length) {
          status = 'succeeded';
          await this.store.save(session);
          break;
        }

        for (const [index, call] of toolCalls.entries()) {
          if (controller.signal.aborted) break;
          const callId = call.id || shortId('call');
          const name = call.function?.name || '';
          let args = parseArgs(call.function?.arguments);
          const toolDef = this.tools.get(name);
          const needsApproval = toolDef?.permission === 'write' && run.mode === 'auto';
          this.bus.emit(run.id, {
            type: 'tool.start',
            callId,
            name,
            label: toolDef?.label || name,
            permission: toolDef?.permission || 'read',
            description: toolDef?.description || '',
            requiresApproval: needsApproval,
            args,
            step,
            index,
          });

          let result;
          if (needsApproval) {
            if (!this.approvals) {
              result = { ok: false, error: '审批服务未初始化，写操作已拦截', durationMs: 0 };
            } else {
              const request = this.approvals.create({
                runId: run.id,
                sessionId: session.id,
                callId,
                actorId: actor?.userId,
                userName: actor?.nickName || actor?.userName,
                name,
                label: toolDef?.label || name,
                description: toolDef?.description || '',
                args,
                step,
              });
              this.bus.emit(run.id, {
                type: 'approval.request',
                approvalId: request.id,
                callId,
                name,
                label: toolDef?.label || name,
                description: toolDef?.description || '',
                args,
                step,
                expiresAt: request.expiresAt,
              });
              const decision = await request.promise;
              this.bus.emit(run.id, {
                type: 'approval.result',
                approvalId: request.id,
                callId,
                approved: decision.approved,
                error: decision.error || null,
                args: decision.args || args,
              });
              if (decision.approved) args = decision.args || args;
              else result = { ok: false, error: decision.error || '未获得人工授权，操作未执行', durationMs: 0 };
            }
          }

          if (!result) {
            result = await runWithUserToken(actor?.token, () =>
              this.tools.execute(name, args, {
                mode: run.mode,
                sessionId: session.id,
                runId: run.id,
                callId,
                session,
                permissions,
                userId: actor?.userId,
                userName: actor?.nickName || actor?.userName,
              })
            );
          }

          const toolContent = JSON.stringify({ ok: result.ok, error: result.error || undefined, data: result.data });
          const toolMessage = {
            id: shortId('m'),
            role: 'tool',
            tool_call_id: callId,
            name,
            content: toolContent,
            ts: new Date().toISOString(),
          };
          session.messages.push(toolMessage);
          apiMessages.push({ role: 'tool', tool_call_id: callId, name, content: toolContent });

          this.bus.emit(run.id, {
            type: 'tool.result',
            callId,
            name,
            label: toolDef?.label || name,
            ok: result.ok,
            error: result.error || null,
            durationMs: result.durationMs,
            truncated: Boolean(result.truncated),
            preview: previewOf(result),
            data: name === 'plan_update' && result.ok ? result.data : undefined,
          });
        }

        await this.store.save(session);
        if (controller.signal.aborted) {
          status = 'canceled';
          break;
        }
        if (step === this.config.llm.maxSteps) {
          status = 'limit';
          this.bus.emit(run.id, {
            type: 'run.error',
            message: `已达到单轮最大步数（${this.config.llm.maxSteps} 步），任务暂停。可以继续对话让 Agent 接着做。`,
          });
        }
      }
    } catch (err) {
      if (controller.signal.aborted || err?.name === 'AbortError') {
        status = 'canceled';
      } else {
        status = 'failed';
        this.logger.error?.(`[agent] run ${run.id} 失败：${err.stack || err.message}`);
        this.bus.emit(run.id, { type: 'run.error', message: err.message });
      }
    } finally {
      const entry = this.active.get(run.id);
      if (entry?.cancelRequested) status = 'canceled';
      this.active.delete(run.id);
      run.status = status;
      run.endedAt = new Date().toISOString();
      run.durationMs = Date.now() - startedAt;
      await this.store.save(session).catch((err) => this.logger.error?.(`[agent] 保存会话失败：${err.message}`));
      this.bus.emit(run.id, {
        type: 'run.end',
        status,
        durationMs: run.durationMs,
        steps: run.steps,
        usage: run.usage,
      });
      this.bus.finish(run.id);
    }
  }

  #apiMessages(session, mode, permissions = null) {
    const history = session.messages.slice(-this.config.policy.maxHistoryMessages);
    const messages = [
      {
        role: 'system',
        content: buildSystemPrompt({ mode, model: this.llm.model, permissions }),
      },
    ];
    for (const message of history) {
      if (message.role === 'assistant') {
        const item = { role: 'assistant', content: message.content || '' };
        if (message.tool_calls?.length) item.tool_calls = message.tool_calls;
        messages.push(item);
      } else if (message.role === 'tool') {
        messages.push({
          role: 'tool',
          tool_call_id: message.tool_call_id,
          name: message.name,
          content: truncate(message.content, 4000),
        });
      } else if (message.role === 'user') {
        messages.push({ role: 'user', content: message.content });
      }
    }
    return messages;
  }

  #recordUsage(session, run, usage, apiMessages) {
    const promptTokens =
      usage.prompt_tokens || estimateTokens(apiMessages.map((m) => m.content || '').join('\n'));
    const completionTokens = usage.completion_tokens || 0;
    const total = usage.total_tokens || promptTokens + completionTokens;
    run.usage.prompt += promptTokens;
    run.usage.completion += completionTokens;
    run.usage.total += total;
    session.usage.prompt += promptTokens;
    session.usage.completion += completionTokens;
    session.usage.total += total;
    this.bus.emit(run.id, { type: 'usage', usage: run.usage, estimated: Boolean(usage.estimated) });
  }
}

function truncate(text, max) {
  const value = String(text ?? '');
  return value.length > max ? `${value.slice(0, max)}…(已截断)` : value;
}

function previewOf(result) {
  const payload = result.ok ? result.data : { error: result.error };
  let text;
  try {
    text = JSON.stringify(payload);
  } catch {
    text = String(payload);
  }
  return truncate(text, UI_PREVIEW_CHARS);
}
