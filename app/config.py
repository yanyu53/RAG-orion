from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 无论从哪里启动 uvicorn，都从项目根目录加载 .env（避免 cwd 不对时仍走 mock）
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_ENV_PATH = _PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_PATH,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Orion Vertical RAG LoRA Lab"
    app_env: str = "dev"
    app_port: int = 8090

    llm_provider: str = "mock"
    llm_model: str = "qwen2.5-7b-instruct"
    openai_base_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("OPENAI_BASE_URL", "ANTHROPIC_BASE_URL"),
    )
    openai_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("OPENAI_API_KEY", "ANTHROPIC_AUTH_TOKEN"),
    )

    @field_validator("openai_api_key", "openai_base_url", mode="before")
    @classmethod
    def _strip_optional_str(cls, v):
        if v is None:
            return None
        s = str(v).strip()
        return s or None
    llm_max_tokens: int = 4096
    llm_temperature: float = 0.2
    llm_top_p: float = 0.9
    # 模型名（小写子串，逗号分隔）若命中：流式时走聚合（reasoning+content）；可与 stream_only 重叠
    llm_stream_aggregate_substrings: str = "glm-4.5,glm-4.6,glm-4.7,gui-plus"
    # 命中下列子串的模型：厂商仅允许 stream=true，force_non_stream 无效（如 DashScope glm-4.5-air）
    llm_stream_only_substrings: str = "glm-4.5,glm-4.6,glm-4.7"
    # DashScope 等对 glm/gui-plus 的 max_tokens 上限（流式与非流式均需遵守，避免 400）
    llm_stream_aggregate_max_tokens: int = 2048

    # --- 工作流多 Agent：按角色指定模型（OpenAI 兼容：仅覆盖请求里的 model 字段；空则沿用 LLM_MODEL）---
    llm_model_supervisor: str = ""
    llm_model_executor: str = ""
    llm_model_checker: str = ""
    llm_model_planner: str = ""
    # 监管节点是否再调一次大模型写「给执行方的交接说明」（写入多 Agent 交接上下文）
    workflow_supervisor_llm_summary: bool = True
    # DashScope 监管模型（如 glm-4.5-air）流式时是否开启思考链；false 可缩短「让我分析」类前缀、省 token
    workflow_supervisor_dashscope_enable_thinking: bool = False

    # --- Orion Agent Team：Harper / Benjamin / Lucas（模型名留空则回落 LLM_MODEL_* / LLM_MODEL）---
    agent_harper_model: str = ""
    agent_benjamin_model: str = ""
    agent_lucas_model: str = ""
    agent_harper_temp: float = 0.1
    agent_benjamin_temp: float = 0.5
    agent_lucas_temp: float = 0.0
    agent_harper_name: str = "监管Agent"
    agent_benjamin_name: str = "执行Agent"
    agent_lucas_name: str = "校验Agent"
    agent_harper_role_label: str = Field(
        default="监管任务",
        validation_alias=AliasChoices("AGENT_HARPER_ROLE_LABEL", "AGENT_HARPER_ROLE"),
    )
    agent_benjamin_role_label: str = Field(
        default="执行任务",
        validation_alias=AliasChoices("AGENT_BENJAMIN_ROLE_LABEL", "AGENT_BENJAMIN_ROLE"),
    )
    agent_lucas_role_label: str = Field(
        default="校验任务",
        validation_alias=AliasChoices("AGENT_LUCAS_ROLE_LABEL", "AGENT_LUCAS_ROLE"),
    )
    agent_harper_codename: str = "Harper"
    agent_benjamin_codename: str = "Benjamin"
    agent_lucas_codename: str = "Lucas"
    # 非空则作为该角色 LLM 调用的全局前缀（职责与输出格式由前端节点「执行任务 / 注入提示词」配置）
    agent_harper_system_prompt: str = ""
    agent_benjamin_system_prompt: str = ""
    agent_lucas_system_prompt: str = ""
    # 每节点最多执行一次；校验失败不回退执行节点（防死循环）
    agent_max_run_once: bool = True
    # True 时恢复「校验失败回退 executor」（与 agent_max_run_once 互斥时以 max_run_once 为准）
    agent_auto_retry: bool = False
    # orion-team：结构化接力 + 单遍链路；兼容旧值 grok-team；legacy：原多段 handoff + 可配置回退
    agent_output_mode: str = "orion-team"

    modelscope_enable_thinking: bool = True
    qwen_local_model_path: str | None = None
    qwen_device: str = "cpu"
    qwen_max_new_tokens: int = 512

    chroma_dir: str = "./data/chroma"
    chroma_collection: str = "vertical_kb"
    embedding_model: str = "d:/xiangmu/RAG/rag-lora-qwen-project/models/BAAI/bge-m3"
    embedding_device: str = "cpu"
    embedding_local_files_only: bool = True

    chunk_size: int = 750
    chunk_overlap: int = 150

    top_k: int = 4
    score_threshold: float = 0.35
    rerank_top_n: int = 3
    use_reranker: bool = True
    reranker_model: str = "d:/xiangmu/RAG/rag-lora-qwen-project/models/cross-encoder/ms-marco-MiniLM-L-6-v2"

    session_db_path: str = "./data/session/chat_history.db"
    db_backend: str = "sqlite"
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_user: str = "root"
    mysql_password: str = ""
    mysql_database: str = "orion_rag"

    lora_r: int = 64
    lora_alpha: int = 16
    lora_dropout: float = 0.05
    lora_target_modules: str = "c_attn,c_proj,w1,w2"

    # RAG 普通问答（/chat/ask、ask_stream）：DashScope 兼容 API 是否开启思考链。
    # false：流式主要走 content，避免 deepseek-r1 等把大段 reasoning 当「主回答」、挤占 max_tokens。
    rag_dashscope_enable_thinking: bool = False

    # 多 Agent 工作流（execute_workflow / solve / solve_stream 汇总）是否走向量检索；默认 false = 纯大模型链
    workflow_use_rag: bool = False
    # 执行节点是否检索知识库：默认 false。整段 DAG+附件作 query 检索易引入无关片段，叠加「优先依据 Context」会带偏执行输出
    workflow_executor_use_rag: bool = False
    # 执行节点系统提示（空则退回通用 RAG 助手提示）
    workflow_executor_system_prompt: str = (
        "你是工作流执行节点：严格按节点任务、注入说明与 Question 内材料（含附件）产出可交付正文（分条、表格或其它结构化结果），"
        "禁止仅用标题行、禁止只输出人名或几个词；若任务要求可汇总项，须给出可汇总的数据或与材料一致的条目。"
        "禁止监管式套话与流程分工凑字数；禁止以 result 起首；Markdown 表须闭合、汇总与表内数据一致，勿重复数据行或整套重表；"
        "同一次回复中勿用相同表头反复开新表，同类汇总保留一张即可。"
        "表格首列若为序号/编号，行数应与材料清单一致，勿仅改首列编号而重复相同内容行；涉及多对象须分别给出结论或分项。"
        "材料长时可从简；多对象须全覆盖。无有效检索 Context 时仅以 Question 材料为准，勿臆造。"
    )
    # 执行节点是否注入监管全文（易照抄；默认 false）
    workflow_executor_include_supervisor_context: bool = False
    # DashScope 兼容 API：true 时思考过程与正文共用 max_tokens，非流式下 content 常只剩几个字符；执行节点建议 false
    workflow_executor_dashscope_enable_thinking: bool = False
    # 执行节点内「前序监管」最大字符
    workflow_executor_max_supervisor_chars: int = 2000
    # 单次输出短于该字数时自动再请求一次（补钉提示），减轻「只出标题」
    workflow_executor_min_answer_chars: int = 80
    workflow_executor_retry_on_short: bool = True
    # 首轮输出疑似被 max_tokens 截断或表格明显重复/缺行时追加续写次数（0=关闭）
    workflow_executor_supplement_rounds: int = 2
    # 达到该字符数（约接近单次输出上限）时若开启 supplement 也会尝试续写
    workflow_executor_supplement_char_threshold: int = 1700

    # --- RAG 增强（P0/P1）---
    # 同源去重：同一 source 最多保留几条（0 表示不限制）
    rag_max_chunks_per_source: int = 2
    # Hybrid：BM25 与向量结果 RRF 融合
    rag_hybrid_enabled: bool = True
    rag_rrf_k: int = 60
    rag_bm25_candidates: int = 48
    # 检索前用 LLM 将长问句改写成短检索式（无 API 时自动跳过）
    rag_query_rewrite: bool = True
    # BM25 侧车索引文件（与 chroma 同目录旁）
    rag_bm25_persist_name: str = "bm25_sidecar.json"
    # 参考 RAGFlow/知识库产品：Context 按 [1][2] 编号，要求模型在回答中标注引用（可关）
    rag_answer_with_citations: bool = True

    # --- PDF 版面级解析（pypdf | pymupdf | mineru | auto）---
    # auto：mineru 成功则用之，否则 pymupdf，再否则 pypdf
    pdf_pipeline: str = "auto"
    mineru_command: str = ""
    mineru_timeout_sec: int = 180

    # --- 多租户（知识库 + 向量 + BM25 元数据隔离；会话仍由 session_id 区分）---
    multi_tenant_enabled: bool = False
    default_tenant_id: str = "default"

    # --- 工具式多轮检索 Agent ---
    tool_rag_max_rounds: int = 4


settings = Settings()
