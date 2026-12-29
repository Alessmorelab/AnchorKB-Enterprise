"""应用配置：从根目录 .env 读取环境变量并暴露 settings 单例。"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# 项目根目录（rag-knowledge-base-code/），与 docker-compose.yml 同级
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    disk_storage: bool = False
    benchmark_parallelism: int = Field(default=4, ge=1, le=12)
    eval_judge_model: str = ""
    eval_judge_base_url: str = ""
    eval_judge_api_key: str = ""
    input_cny_per_million: float | None = None
    output_cny_per_million: float | None = None
    # 可选视觉多模态模型（如 qwen-vl-plus），用于扫描页/复杂财务图表 PDF 的补充识图
    vision_model: str = ""
    local_mode: bool = False

    def model_post_init(self, __context) -> None:
        if self.local_mode:
            self.disk_storage = True
            self.query_route_enabled = self.agent_loop_enabled = False
            self.verify_answer_enabled = self.rerank_enabled = False
            self.langsmith_tracing = self.semantic_cache_enabled = False
            self.chat_api_key = self.embedding_api_key = self.rerank_api_key = ""
            self.cos_secret_id = self.cos_secret_key = self.cos_bucket = ""
            self.retrieval_top_k = 3
            self.embedding_dim = 1024

    app_name: str = "rag-knowledge-base"
    log_level: str = "INFO"
    # text 便于直接阅读，json 供日志平台采集
    log_format: Literal["text", "json"] = "text"

    # 逗号分隔的前端来源；通过 cors_origin_list 拿到拆分后的列表
    # 之所以用 str 而不是 list[str]：pydantic-settings 对 list 默认按 JSON 解析，
    # 在 .env 里用逗号分隔写 "http://a,http://b" 会报错
    cors_origins: str = "http://localhost:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    database_url: str = "postgresql+asyncpg://rag:rag@localhost:5432/rag_kb"

    # ===== Redis（语义缓存 / 限流 / Celery broker，第 12 章引入）=====
    # 应用直接客户端，不同 db 索引让 Celery broker / backend 互不干扰
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    cos_secret_id: str = ""
    cos_secret_key: str = ""
    cos_region: str = "ap-guangzhou"
    cos_bucket: str = ""

    @property
    def cos_configured(self) -> bool:
        return bool(self.cos_secret_id and self.cos_secret_key and self.cos_bucket)

    # ===== Embedding（DashScope OpenAI 兼容协议）=====
    embedding_api_key: str = ""
    embedding_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    embedding_model: str = "text-embedding-v3"
    # 维度需与 alembic 迁移中 Vector(N) 保持一致；改维度需要重建表
    embedding_dim: int = 1024
    embedding_batch_size: int = 10

    # ===== 文档上传与切分 =====
    upload_max_size_mb: int = 50
    chunk_size: int = 600
    chunk_overlap: int = 60

    # ===== 入库任务回收 =====
    # 运行中任务的心跳间隔，以及多久没有心跳视为 Worker 已中断
    ingestion_heartbeat_seconds: int = Field(default=20, ge=1)
    ingestion_stale_seconds: int = Field(default=300, ge=60)
    # 排队上限，批量导入时排队可能较久，所以放宽
    ingestion_queue_timeout_seconds: int = Field(default=7200, ge=60)
    ingestion_recovery_interval_seconds: int = Field(default=60, ge=5)

    # ===== Chat 模型（DashScope OpenAI 兼容协议）=====
    # 默认与 embedding 同 base_url，方便使用
    chat_api_key: str = ""
    chat_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    chat_model: str = "qwen-plus"
    # 可选，仅对规则未覆盖的简短助手咨询使用。复杂问题在 Agent 规划时判断。
    intent_model: str = ""
    intent_timeout_seconds: float = Field(default=1.5, ge=0, le=5)

    # ===== 检索与问答 =====
    # 检索 Top-K：交给 LLM 的候选 chunk 数量
    retrieval_top_k: int = 5
    # 拒答阈值：cosine similarity（= 1 - cosine_distance）的下限
    # Top-K 中最高分仍低于此值，直接拒答，不调 LLM
    retrieval_min_score: float = 0.6
    # 多轮窗口：load_context 节点取最近多少轮塞进 prompt
    chat_history_window: int = 5

    # ===== Query 优化（第 5 章）=====
    # 关掉后 route_query 节点强制走 original，方便对比有/无路由的效果
    query_route_enabled: bool = True
    # Multi-Query 策略生成的子查询数量，过大会增加 embedding 成本
    multi_query_count: int = 3

    # ===== 混合检索 =====
    # 每路（向量 / 关键词）召回数量；设计文档建议候选 20-50
    # 取 20 兼顾召回率与 RRF 融合开销
    retrieval_recall_top_k: int = 20
    # RRF 平滑常数，业界默认 60；越小越偏向高排名条目
    rrf_k: int = 60

    # ===== Agentic RAG =====
    # 关掉后图退化为单轮检索，作为单轮 vs agent 循环的对比开关
    agent_loop_enabled: bool = True
    # 最大检索轮次（含首轮）。LLM 决策最多触发 max_rounds-1 次再检索，避免循环调用
    agent_max_rounds: int = 3

    # ===== Reranker（DashScope qwen3-rerank，第 8 章）=====
    # 关掉后 rerank 节点直接透传，作为有/无精排的对比开关
    rerank_enabled: bool = True
    # DashScope rerank 端点，不是标准 OpenAI API
    rerank_base_url: str = "https://dashscope.aliyuncs.com/compatible-api/v1/reranks"
    rerank_model: str = "qwen3-rerank"
    # 留空时复用 chat_api_key（同一份 DashScope key，避免重复配置）
    rerank_api_key: str = ""
    # rerank Top1 相关度阈值；低于此值视为"上下文不足"由 judge_context 触发拒答
    # qwen3-rerank 输出 relevance_score ∈ [0, 1]，0.3 是经验值
    rerank_min_score: float = 0.3
    # 请求超时（秒），rerank 是同步调用主链路，超时要短一点避免拖慢回答
    rerank_timeout: float = 8.0
    # 仅对复合问题补充精排。设置为 0 可关闭，超时保留整题排序。
    agent_goal_rerank_timeout: float = Field(default=2.5, ge=0, le=10)

    # ===== 答案校验（第 8 章）=====
    # 关掉后跳过 verify_answer 调用，方便对比有/无引用支撑校验的效果
    verify_answer_enabled: bool = True
    # 核验完成前先向页面推送草稿（标注“核验中”）。关闭后仅显示通过核验的回答
    stream_draft_enabled: bool = True

    # ===== LangSmith 可观测性 =====
    # 关掉后 @traceable / LangChain 自动 trace 全部降级为 no-op，trace_id 返回 None
    # 未配置 LangSmith key 时默认关闭，不影响本地启动
    langsmith_tracing: bool = False
    langsmith_api_key: str = ""
    langsmith_project: str = "rag-knowledge-base"
    langsmith_endpoint: str = "https://api.smith.langchain.com"
    # LangSmith UI 私有 URL 前缀，形如 https://smith.langchain.com/o/{org}/projects/p/{project}
    # 包含 workspace/org 信息所以是私有的，配置后才下发跳转链接给前端
    langsmith_run_url_prefix: str = ""

    # ===== 认证 =====
    # JWT 签名密钥，启动时检查长度。
    # 生产部署务必改成足够长的随机串
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    # token 默认 24 小时过期
    jwt_expire_minutes: int = 1440

    # 首次启动种子管理员账号；库内已有用户时跳过
    default_admin_username: str = "admin"
    default_admin_password: str = ""
    default_admin_display_name: str = "管理员"

    # ===== 语义缓存（第 12 章）=====
    # 关掉后 chat 主链路完全跳过缓存查询/写入，方便对比有/无缓存的效果
    semantic_cache_enabled: bool = True
    # 单条缓存最大存活时间（秒），默认 1 小时；TTL 写入每条 Hash 后由 Redis 自行过期
    semantic_cache_ttl_seconds: int = 3600
    # 余弦相似度阈值：相似度 ≥ 此值且权限范围一致才视为命中。
    # RedisVL 内部用「余弦距离 = 1 - 余弦相似度」做 KNN 查询，转换在 service 层完成
    semantic_cache_min_similarity: float = 0.92

    # ===== 滑动窗口限流（第 12 章）=====
    # 关掉后 enforce_rate_limit dependency 直接放行
    rate_limit_enabled: bool = True
    # 单用户每分钟最大写请求数（chat / 上传 / 重新索引共用一个窗口）
    rate_limit_per_minute: int = 60
    # 同一来源对同一账号每分钟最多尝试登录的次数；同一来源的总次数为其 5 倍
    login_rate_limit_per_minute: int = Field(default=10, ge=1)
    # 每人每天最多提问次数，0 表示不限。按 business_timezone 的零点重新计算
    daily_question_limit: int = Field(default=0, ge=0)
    business_timezone: str = "Asia/Shanghai"

    # ===== 数据保留 =====
    # 超过天数的记录每天清理一次，0 表示永久保留
    trace_retention_days: int = Field(default=0, ge=0)
    audit_retention_days: int = Field(default=0, ge=0)
    conversation_retention_days: int = Field(default=0, ge=0)

    # ===== 数据库连接池（每个 API 或 Worker 进程）=====
    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)

    # ===== MCP =====
    # 允许访问 /mcp 的域名，逗号分隔。本机地址始终允许；经 Nginx 对外提供时必须填写，
    # 否则 MCP SDK 的 Host 校验会返回 421
    mcp_allowed_hosts: str = ""

    @property
    def mcp_allowed_host_list(self) -> list[str]:
        return [h.strip() for h in self.mcp_allowed_hosts.split(",") if h.strip()]

    @property
    def effective_rerank_api_key(self) -> str:
        """rerank_api_key 留空时回落到 chat_api_key，二者本来就是同一份 DashScope key。"""
        return self.rerank_api_key or self.chat_api_key

    @property
    def observability_enabled(self) -> bool:
        """LangSmith 实际生效条件：开关打开 + key 已配置。任一缺失都视为关闭。"""
        return bool(self.langsmith_tracing and self.langsmith_api_key)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
