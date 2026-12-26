/**
 * OpenAI 兼容协议的流式客户端。
 *
 * 与 DSH 的 agent-loop 里“模型客户端”这一层对应：只负责建立请求、解析流、
 * 把增量（思考 / 正文 / 工具调用）翻译成统一事件，不关心工具怎么执行。
 */

export class LlmError extends Error {
  constructor(message, options = {}) {
    super(message);
    this.name = 'LlmError';
    this.status = options.status;
    this.body = options.body;
  }
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export function estimateTokens(text) {
  if (!text) return 0;
  // 中英混排的粗略估算：约 2 个字符 ≈ 1 token
  return Math.ceil(String(text).length / 2);
}

export class LlmClient {
  constructor(config, logger = console) {
    this.config = config;
    this.logger = logger;
  }

  get model() {
    return this.config.model;
  }

  /**
   * @param {object} params
   * @param {Array} params.messages OpenAI 格式消息
   * @param {Array} [params.tools] OpenAI function calling 工具定义
   * @param {AbortSignal} [params.signal]
   * @yields {{type: string, [key: string]: any}}
   */
  async *stream({ messages, tools, signal, model, temperature, maxTokens }) {
    const url = `${this.config.baseUrl}/chat/completions`;
    const body = {
      model: model || this.config.model,
      messages,
      stream: true,
      temperature: temperature ?? this.config.temperature,
      max_tokens: maxTokens ?? this.config.maxTokens,
    };
    if (tools && tools.length) {
      body.tools = tools;
      body.tool_choice = 'auto';
    }

    let attempt = 0;
    for (;;) {
      attempt += 1;
      let emitted = false;
      try {
        for await (const event of this.#request(url, body, signal)) {
          emitted = true;
          yield event;
        }
        return;
      } catch (err) {
        const retryable = err instanceof LlmError ? err.retryable : true;
        if (emitted || attempt >= 2 || !retryable) throw err;
        this.logger.warn?.(`[llm] 请求失败，重试一次：${err.message}`);
        await sleep(600);
      }
    }
  }

  async *#request(url, body, outerSignal) {
    const controller = new AbortController();
    const timer = setTimeout(
      () => controller.abort(new LlmError('模型请求超时', { retryable: true })),
      this.config.requestTimeoutMs
    );
    const onAbort = () => controller.abort(outerSignal?.reason);
    if (outerSignal) {
      if (outerSignal.aborted) controller.abort(outerSignal.reason);
      else outerSignal.addEventListener('abort', onAbort, { once: true });
    }

    let res;
    try {
      res = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${this.config.apiKey}`,
        },
        body: JSON.stringify(body),
        signal: controller.signal,
      });
    } catch (err) {
      clearTimeout(timer);
      outerSignal?.removeEventListener('abort', onAbort);
      if (outerSignal?.aborted) throw new LlmError('已取消', { retryable: false });
      if (err?.name === 'AbortError' && controller.signal.reason instanceof LlmError) throw controller.signal.reason;
      throw new LlmError(`连接模型服务失败：${err.message}`, { retryable: true });
    }

    if (!res.ok) {
      clearTimeout(timer);
      outerSignal?.removeEventListener('abort', onAbort);
      const text = await res.text().catch(() => '');
      throw new LlmError(`模型服务返回 ${res.status}：${text.slice(0, 300)}`, {
        status: res.status,
        body: text,
        retryable: res.status >= 500 || res.status === 429,
      });
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let content = '';
    let reasoning = '';
    let finishReason = null;
    let usage = null;
    const toolCalls = [];

    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buffer.indexOf('\n')) >= 0) {
          const line = buffer.slice(0, idx).trim();
          buffer = buffer.slice(idx + 1);
          if (!line || line.startsWith(':')) continue;
          if (!line.startsWith('data:')) continue;
          const payload = line.slice(5).trim();
          if (payload === '[DONE]') continue;
          let chunk;
          try {
            chunk = JSON.parse(payload);
          } catch {
            continue;
          }
          if (chunk.usage) usage = chunk.usage;
          const choice = chunk.choices?.[0];
          if (!choice) continue;
          const delta = choice.delta || {};
          if (delta.reasoning_content) {
            reasoning += delta.reasoning_content;
            yield { type: 'reasoning', text: delta.reasoning_content };
          }
          if (delta.content) {
            content += delta.content;
            yield { type: 'content', text: delta.content };
          }
          if (delta.tool_calls) {
            for (const call of delta.tool_calls) {
              const index = call.index ?? 0;
              const slot = (toolCalls[index] ||= { id: '', type: 'function', function: { name: '', arguments: '' } });
              if (call.id) slot.id = call.id;
              if (call.function?.name) slot.function.name += call.function.name;
              if (call.function?.arguments) slot.function.arguments += call.function.arguments;
            }
          }
          if (choice.finish_reason) finishReason = choice.finish_reason;
        }
      }
    } catch (err) {
      if (outerSignal?.aborted || controller.signal.aborted) {
        throw new LlmError('已取消', { retryable: false });
      }
      throw new LlmError(`读取模型流失败：${err.message}`, { retryable: true });
    } finally {
      clearTimeout(timer);
      outerSignal?.removeEventListener('abort', onAbort);
      reader.releaseLock?.();
    }

    yield {
      type: 'done',
      content,
      reasoning,
      finishReason,
      toolCalls: toolCalls.filter(Boolean),
      usage:
        usage ||
        {
          prompt_tokens: 0,
          completion_tokens: estimateTokens(content + reasoning + JSON.stringify(toolCalls)),
          estimated: true,
        },
    };
  }
}
