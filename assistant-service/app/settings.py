"""运行期配置：全部来自环境变量，代码与仓库内不含任何密钥。"""

import logging
import os

logger = logging.getLogger("assistant.security")

# P0-02：默认密钥只为本机演示保留。命中默认值（或空值）时启动只告警、不阻断，
# 但 /internal/detail 会把 internalKeyIsDefault 暴露给内部调用方，便于验收时核对。
DEFAULT_INTERNAL_KEY = "dev-internal-key"


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on", "y")


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def derive_dev_key() -> str:
    """未注入 ASSISTANT_SESSION_KEY 时的本地开发密钥。

    必须**跨进程稳定**（否则重启后旧会话全解不开，"杀进程恢复"直接废），
    所以从内网密钥派生，而不是每次随机。生产严禁依赖它：启动日志会告警。
    """
    import hashlib

    seed = "%s|%s" % (DEFAULT_INTERNAL_KEY, os.getenv("ASSISTANT_INTERNAL_KEY", "") or "")
    logger.warning(
        "ASSISTANT_SESSION_KEY 未注入，正在使用派生开发密钥（重启可恢复，但跨机器不可迁移）。"
        "生产必须显式注入固定密钥，否则会话加密形同虚设。"
    )
    return hashlib.sha256(("tms-assistant-dev|" + seed).encode("utf-8")).hexdigest()


class Settings:
    """侧车服务配置快照（进程启动时读取一次）。"""

    def __init__(self) -> None:
        # ---- 服务自身 ----
        self.service_name: str = "tms-assistant-service"
        self.version: str = "1.0.0"
        # 内部密钥：只有 Java 网关持有，前端永远拿不到
        self.internal_key: str = os.getenv("ASSISTANT_INTERNAL_KEY", DEFAULT_INTERNAL_KEY)
        # ---- Java 网关（FR13 数据源检索：红线 10，侧车不直连业务数据库）----
        self.gateway_base_url: str = os.getenv("ASSISTANT_GATEWAY_BASE_URL", "http://127.0.0.1:8082")
        self.gateway_lookup_timeout: float = _env_float("ASSISTANT_GATEWAY_LOOKUP_TIMEOUT", 3.0)
        if self.internal_key_is_default:
            # 不阻断启动（本机演示要能起服务），但必须足够醒目：
            # 生产环境漏配密钥 = 内部接口裸奔，这一条必须出现在日志第一屏。
            logger.error(
                "ASSISTANT_INTERNAL_KEY 使用默认值，仅限本地开发，生产必须通过环境变量注入！"
                "（当前 internalKeyIsDefault=%s）",
                True,
            )

        # ---- LLM（OpenAI 兼容协议）----
        # 例：https://api.deepseek.com/v1 、https://dashscope.aliyuncs.com/compatible-mode/v1
        self.llm_base_url: str = os.getenv("ASSISTANT_LLM_BASE_URL", "https://api.deepseek.com/v1")
        self.llm_api_key: str = os.getenv("ASSISTANT_LLM_API_KEY", "")
        self.llm_model: str = os.getenv("ASSISTANT_LLM_MODEL", "deepseek-chat")
        self.llm_timeout: float = _env_float("ASSISTANT_LLM_TIMEOUT", 6.0)
        self.llm_retry: int = _env_int("ASSISTANT_LLM_RETRY", 1)
        self.llm_temperature: float = _env_float("ASSISTANT_LLM_TEMPERATURE", 0.0)

        # ---- 拍照识别的视觉大模型（VLM，复用同一 OpenAI 兼容网关）----
        # auto（默认）：配了 LLM Key 就先用 VLM，失败自动回退本地 RapidOCR；
        # vlm：强制走 VLM（仍会回退，保证识别不中断）；rapidocr：只用本地 OCR。
        self.ocr_provider: str = (os.getenv("ASSISTANT_OCR_PROVIDER", "auto") or "auto").strip().lower()
        self.vlm_model: str = os.getenv("ASSISTANT_VLM_MODEL", "").strip() or self.llm_model
        self.vlm_timeout: float = _env_float("ASSISTANT_VLM_TIMEOUT", 60.0)
        self.vlm_max_tokens: int = _env_int("ASSISTANT_VLM_MAX_TOKENS", 2048)

        # 无 API Key（或显式 ASSISTANT_MOCK=1）时走本地规则抽取引擎：
        # 这是「降级/离线」档，不是把 LLM 换成 if-else，规则引擎同样只产出候选、仍走代码校验。
        self.force_offline: bool = _env_bool("ASSISTANT_MOCK", False)

        # ---- 业务约束 ----
        self.max_text_len: int = _env_int("ASSISTANT_MAX_TEXT", 500)
        self.confidence_threshold: float = _env_float("ASSISTANT_CONF_THRESHOLD", 0.7)
        self.schema_dir: str = os.getenv(
            "ASSISTANT_SCHEMA_DIR",
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "schemas_data"),
        )
        # ---- 表单 Schema 数据库来源（阶段二 v2 P0）----
        # 关闭后只读 schemas_data/*.yaml；库不可用时也会自动降级（不会 500）。
        self.db_enabled: bool = _env_bool("ASSISTANT_DB_ENABLED", True)
        self.db_host: str = os.getenv("ASSISTANT_DB_HOST", "127.0.0.1")
        self.db_port: int = _env_int("ASSISTANT_DB_PORT", 3307)
        self.db_user: str = os.getenv("ASSISTANT_DB_USER", "root")
        self.db_password: str = os.getenv("ASSISTANT_DB_PASSWORD", "123456")
        self.db_name: str = os.getenv("ASSISTANT_DB_NAME", "ry-vue")
        self.db_schema_table: str = os.getenv("ASSISTANT_DB_SCHEMA_TABLE", "tms_form_schema")
        self.db_connect_timeout: int = _env_int("ASSISTANT_DB_TIMEOUT", 3)
        # 缓存语义：db_poll_seconds 内命中缓存不发 SQL；指纹变化 / 超过 db_ttl_seconds 才整体重载。
        # 默认 30s 轮询 + 300s 兜底重载，等价于「发布后 1 分钟内生效，无需重启」。
        self.schema_db_poll_seconds: float = _env_float("ASSISTANT_DB_POLL_SECONDS", 30.0)
        self.schema_db_ttl_seconds: float = _env_float("ASSISTANT_SCHEMA_TTL", 300.0)

        # 调试日志是否允许输出打码后的值（默认关闭，只记字段名与结论）
        self.debug_values: bool = _env_bool("ASSISTANT_DEBUG_VALUES", False)

        # ---- 多轮会话 / LangGraph checkpointer（M1）----
        # backend: postgres（默认，答辩态）| sqlite（无 Docker 兜底）| memory（仅测试）
        # 为什么不把会话塞进 Redis/MySQL：checkpointer 需要「按 thread 原子追加 + 时间旅行回放」，
        # 这两件事正是 LangGraph 存 checkpoint 的地方，自研只会把幂等与恢复窗口做成隐患。
        self.state_backend: str = os.getenv("ASSISTANT_STATE_BACKEND", "postgres").strip().lower()
        self.state_dsn: str = os.getenv(
            "ASSISTANT_STATE_DSN",
            "postgresql://agent:agent_pg_pwd@127.0.0.1:5433/agent_state",
        )
        self.state_sqlite_path: str = os.getenv(
            "ASSISTANT_STATE_SQLITE_PATH",
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_state", "session.sqlite"),
        )
        self.state_pool_size: int = _env_int("ASSISTANT_STATE_POOL_SIZE", 4)
        # 需求判定：会话留存 30 分钟；后台每 5 分钟扫一次过期会话
        self.session_ttl_seconds: int = _env_int("ASSISTANT_SESSION_TTL", 1800)
        self.session_sweep_seconds: int = _env_int("ASSISTANT_SWEEP_INTERVAL", 300)
        # 单会话最长轮数（与 Java 侧限流同源的业务上限，防止前端死循环刷爆）
        self.session_max_turns: int = _env_int("ASSISTANT_SESSION_MAX_TURNS", 20)
        # 会话敏感值加密密钥（AES-GCM）。**默认值只为本地开发**：生产必须注入，
        # 且换 key 等于作废所有历史会话——这是安全语义，不是 bug。
        self.session_key: str = os.getenv("ASSISTANT_SESSION_KEY", "") or derive_dev_key()
        # 「需要人工确认」的置信度上界：>=conf_threshold 且 <confirm_below 视为可回填但提示确认
        self.confirm_below: float = _env_float("ASSISTANT_CONFIRM_BELOW", 0.85)
        # 多轮会话是否启用（关掉后 /chat 全部 503，只剩一次性 /fill，便于灰度回滚）
        self.chat_enabled: bool = _env_bool("ASSISTANT_CHAT_ENABLED", True)

        # ---- 观测（M4）----
        # 观测是旁路：关掉只影响看板，不影响填表；写盘失败只丢指标，不抛给用户。
        self.observe_enabled: bool = _env_bool("ASSISTANT_OBSERVE_ENABLED", True)
        # 默认落在侧车自己的目录里（JSONL），这样拔网线/没建库也能出图；
        # MySQL 那三张表由 docs/sql/tms_assistant_metrics.sql 建，看板读它更省事。
        self.spans_dir: str = os.getenv(
            "ASSISTANT_SPANS_DIR",
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_state", "spans"),
        )
        self.metrics_batch: int = _env_int("ASSISTANT_METRICS_BATCH", 50)
        self.metrics_flush_seconds: float = _env_float("ASSISTANT_METRICS_FLUSH", 5.0)

        # ---- OCR（M5）----
        # 照片默认识别完就丢：证件图是最敏感的一类数据，"没有这个文件"比"我保证加密了"更可靠。
        self.ocr_keep: bool = _env_bool("ASSISTANT_OCR_KEEP", False)
        self.ocr_dir: str = os.getenv(
            "ASSISTANT_OCR_DIR",
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_tmp", "ocr"),
        )
        self.ocr_keep_days: int = _env_int("ASSISTANT_OCR_KEEP_DAYS", 7)
        # FR14：每会话最多 10 张；识别副本 30 分钟 TTL（红线 9，不得过夜）
        self.ocr_max_per_session: int = _env_int("ASSISTANT_OCR_MAX_PER_SESSION", 10)
        self.ocr_keep_ttl_seconds: int = _env_int("ASSISTANT_OCR_KEEP_TTL", 1800)
        self.ocr_min_score: float = _env_float("ASSISTANT_OCR_MIN_SCORE", 0.85)
        self.ocr_max_mb: int = _env_int("ASSISTANT_OCR_MAX_MB", 5)

    @property
    def llm_enabled(self) -> bool:
        """是否具备真实调用 LLM 的条件。"""
        return (not self.force_offline) and bool(self.llm_api_key.strip())

    @property
    def internal_key_is_default(self) -> bool:
        """内部密钥是否仍为默认值/空值（True 表示生产环境不可上线）。"""
        return (not self.internal_key.strip()) or self.internal_key.strip() == DEFAULT_INTERNAL_KEY

    @property
    def engine(self) -> str:
        return "llm" if self.llm_enabled else "offline"

    @property
    def vlm_enabled(self) -> bool:
        """拍照识别是否优先走网关视觉模型（失败仍会回退本地 RapidOCR）。"""
        return (
            self.ocr_provider in ("auto", "vlm")
            and (not self.force_offline)
            and bool(self.llm_api_key.strip())
        )

    # ---- 便捷别名（业务代码里用短名，读起来更贴近需求文档）----
    @property
    def conf_threshold(self) -> float:
        return self.confidence_threshold

    @property
    def max_text(self) -> int:
        return self.max_text_len

    @property
    def mock(self) -> bool:
        return self.force_offline or not self.llm_api_key.strip()


settings = Settings()


def get_settings() -> Settings:
    """进程内单例配置（便于测试用 monkeypatch 替换）。"""
    return settings
