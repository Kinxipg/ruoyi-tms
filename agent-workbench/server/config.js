import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));

/** agent-workbench 根目录 */
export const APP_ROOT = path.resolve(here, '..');
/** ruoyi-kaifa 项目根目录 */
export const PROJECT_ROOT = path.resolve(APP_ROOT, '..');

function readJson(file, fallback) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
  } catch (err) {
    if (fallback !== undefined) return fallback;
    throw new Error(`无法读取配置 ${file}: ${err.message}`);
  }
}

function num(value, fallback) {
  const n = Number(value);
  return Number.isFinite(n) ? n : fallback;
}

/**
 * 读取工作台配置：
 * - 业务配置在 agent-workbench/config.json（可提交，不含任何密钥）
 * - LLM 密钥复用项目根目录的 .llm-relay.json（与 assistant-service 共用，不进代码）
 * - TMS 管理端 token 复用 .admin_token（由 tools/admin_login.py 或本服务自动刷新）
 */
export function loadConfig() {
  const raw = readJson(path.join(APP_ROOT, 'config.json'), {});
  const llmSecretFile = path.resolve(APP_ROOT, raw.llm?.secretFile || '../.llm-relay.json');
  const relay = readJson(llmSecretFile, {});

  const cfg = {
    appRoot: APP_ROOT,
    projectRoot: PROJECT_ROOT,
    dataDir: path.resolve(APP_ROOT, process.env.AW_DATA_DIR || 'data'),
    server: {
      host: process.env.AW_HOST || raw.server?.host || '127.0.0.1',
      port: num(process.env.AW_PORT, raw.server?.port ?? 8100),
    },
    llm: {
      baseUrl: (process.env.AW_LLM_BASE_URL || relay.baseUrl || raw.llm?.baseUrl || '').replace(/\/+$/, ''),
      apiKey: process.env.AW_LLM_API_KEY || relay.apiKey || '',
      model: process.env.AW_LLM_MODEL || raw.llm?.model || 'cn:hy4flash',
      temperature: num(process.env.AW_LLM_TEMPERATURE, raw.llm?.temperature ?? 0.2),
      maxTokens: num(process.env.AW_LLM_MAX_TOKENS, raw.llm?.maxTokens ?? 4096),
      maxSteps: num(process.env.AW_MAX_STEPS, raw.llm?.maxSteps ?? 24),
      requestTimeoutMs: num(process.env.AW_LLM_TIMEOUT_MS, raw.llm?.requestTimeoutMs ?? 180000),
    },
    tms: {
      baseUrl: (process.env.AW_TMS_BASE_URL || raw.tms?.baseUrl || 'http://127.0.0.1:8082').replace(/\/+$/, ''),
      admin: {
        tokenFile: path.resolve(APP_ROOT, raw.tms?.admin?.tokenFile || '../.admin_token'),
        username: process.env.AW_TMS_ADMIN_USER || raw.tms?.admin?.username || 'admin',
        password: process.env.AW_TMS_ADMIN_PASSWORD || raw.tms?.admin?.password || 'admin123',
      },
      redis: {
        host: process.env.AW_REDIS_HOST || raw.tms?.redis?.host || '127.0.0.1',
        port: num(process.env.AW_REDIS_PORT, raw.tms?.redis?.port ?? 6379),
      },
      carriers: Array.isArray(raw.tms?.carriers) ? raw.tms.carriers : [],
    },
    policy: {
      defaultMode: process.env.AW_DEFAULT_MODE || raw.policy?.defaultMode || 'auto',
      maxBatch: num(process.env.AW_MAX_BATCH, raw.policy?.maxBatch ?? 50),
      toolTimeoutMs: num(process.env.AW_TOOL_TIMEOUT_MS, raw.policy?.toolTimeoutMs ?? 30000),
      maxToolResultChars: num(process.env.AW_MAX_TOOL_RESULT_CHARS, raw.policy?.maxToolResultChars ?? 12000),
      maxHistoryMessages: num(process.env.AW_MAX_HISTORY, raw.policy?.maxHistoryMessages ?? 32),
    },
    approval: {
      secret: process.env.AW_APPROVAL_SECRET || raw.approval?.secret || 'TMS-APPROVAL-2026',
      timeoutMs: num(process.env.AW_APPROVAL_TIMEOUT_MS, raw.approval?.timeoutMs ?? 300000),
    },
    assistant: {
      baseUrl: (process.env.AW_ASSISTANT_URL || raw.assistant?.baseUrl || 'http://127.0.0.1:8000').replace(/\/+$/, ''),
      key: process.env.AW_ASSISTANT_KEY || raw.assistant?.key || 'dev-internal-key',
      timeoutMs: num(process.env.AW_ASSISTANT_TIMEOUT_MS, raw.assistant?.timeoutMs ?? 90000),
    },
    ui: {
      title: process.env.AW_UI_TITLE || raw.ui?.title || 'TMS Agent 工作台',
      subtitle: process.env.AW_UI_SUBTITLE || raw.ui?.subtitle || '运输调度 · 自主执行',
    },
  };

  if (!cfg.llm.baseUrl || !cfg.llm.apiKey) {
    throw new Error(
      `缺少 LLM 配置：请在 ${llmSecretFile} 中提供 baseUrl 与 apiKey，或设置 AW_LLM_BASE_URL / AW_LLM_API_KEY`
    );
  }
  return cfg;
}
