from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class IngestPathRequest(BaseModel):
    path: str = Field(..., description="文件或目录路径")
    source_tag: str = Field(default="general", description="数据源标签")
    tenant_id: str | None = Field(
        default=None,
        description="覆盖请求头 X-Tenant-Id（多租户开启时有效）",
    )


class AskRequest(BaseModel):
    session_id: str = Field(..., description="会话ID")
    query: str = Field(..., description="用户问题")
    top_k: int | None = Field(default=None, description="召回数量")
    score_threshold: float | None = Field(default=None, description="相似度阈值")
    return_context_only: bool = Field(default=False, description="只返回检索片段")
    use_retrieval: bool = Field(default=True, description="是否启用知识库检索")
    source_tag_filter: str | None = Field(
        default=None,
        description="仅检索该 source_tag 的片段（Chroma metadata，与入库时 source_tag 一致）",
    )
    tenant_id: str | None = Field(
        default=None,
        description="覆盖请求头 X-Tenant-Id（多租户开启时有效）",
    )


class ToolRagRequest(BaseModel):
    query: str
    session_id: str = Field(default="tool-rag-session")
    top_k: int | None = None
    score_threshold: float | None = None
    source_tag_filter: str | None = None
    max_tool_rounds: int | None = Field(default=None, description="最大工具检索轮次，默认取配置 tool_rag_max_rounds")
    tenant_id: str | None = Field(default=None, description="覆盖 X-Tenant-Id")


class ToolRagResponse(BaseModel):
    answer: str
    tool_log: list[dict] = Field(default_factory=list)
    rounds_used: int = 0
    stopped: str = ""


class AskResponse(BaseModel):
    answer: str
    intent: str
    retrieved_chunks: list[dict]
    history_turns: int
    retrieval_meta: dict | None = Field(
        default=None,
        description="检索链路追踪（耗时、是否 hybrid、改写检索式等），便于对齐 Dify/RAGFlow 类可观测性",
    )


class AgentSolveRequest(BaseModel):
    session_id: str
    query: str
    display_query: str | None = Field(
        default=None,
        description="原始短问题（不含附件全文），用于协同规划文案；不传则从 query 截取",
    )
    workflow_name: str | None = None
    nodes: list[dict] | None = None
    edges: list[dict] | None = None
    tenant_id: str | None = Field(default=None, description="覆盖 X-Tenant-Id，检索知识库时生效")


class AgentSolveResponse(BaseModel):
    plan: list[str]
    references: list[dict]
    answer: str
    trace: list[dict] = Field(default_factory=list)
    thinking: str = ""


class WorkflowNode(BaseModel):
    id: str
    role: str
    label: str
    task: str = ""
    trigger: str = "always"
    io_rule: str = ""
    inject_prompt: str = ""
    boundary_prompt: str = ""
    orion_output_contract: str = Field(
        default="",
        validation_alias=AliasChoices(
            "orion_output_contract",
            "orionOutputContract",
            "grok_output_contract",
            "grokOutputContract",
        ),
    )
    position_x: float | None = None
    position_y: float | None = None


class WorkflowEdge(BaseModel):
    source: str
    target: str


class WorkflowRunRequest(BaseModel):
    session_id: str
    query: str
    nodes: list[WorkflowNode]
    edges: list[WorkflowEdge]
    tenant_id: str | None = Field(default=None, description="覆盖 X-Tenant-Id，工作流内检索时生效")


class WorkflowTraceEvent(BaseModel):
    model_config = ConfigDict(extra="allow")

    node_id: str
    status: str
    message: str
    duration_ms: int = 0


class WorkflowRunResponse(BaseModel):
    run_id: str
    trace: list[WorkflowTraceEvent]
    summary: dict


class WorkflowSaveRequest(BaseModel):
    name: str
    nodes: list[WorkflowNode]
    edges: list[WorkflowEdge]
