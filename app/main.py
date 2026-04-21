from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.services.agent_llm import resolve_workflow_llm_model
from app.routes.agents import router as agents_router
from app.routes.chat import router as chat_router
from app.routes.knowledge import router as knowledge_router
from app.routes.metrics import router as metrics_router
from app.routes.workflow import router as workflow_router
from app.services.rag_pipeline import rag_pipeline

app = FastAPI(title=settings.app_name, version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

app.include_router(chat_router)
app.include_router(knowledge_router)
app.include_router(agents_router)
app.include_router(metrics_router)
app.include_router(workflow_router)


@app.get("/health")
def health():
    llm = rag_pipeline.llm
    llm_ready = llm.client is not None or (
        llm.provider == "local_qwen" and llm.local_model is not None
    )
    return {
        "status": "ok",
        "env": settings.app_env,
        "collection_count": rag_pipeline.vector_store.count(),
        "embedding_model": settings.embedding_model,
        "llm_provider": settings.llm_provider,
        "llm_model_default": settings.llm_model,
        "workflow_llm_models": {
            "supervisor": resolve_workflow_llm_model("supervisor"),
            "executor": resolve_workflow_llm_model("executor"),
            "checker": resolve_workflow_llm_model("checker"),
            "planner": resolve_workflow_llm_model("planner"),
        },
        "workflow_supervisor_llm_summary": settings.workflow_supervisor_llm_summary,
        "agent_output_mode": settings.agent_output_mode,
        "agent_max_run_once": settings.agent_max_run_once,
        "agent_auto_retry": settings.agent_auto_retry,
        "orion_team_models": {
            "Harper": resolve_workflow_llm_model("supervisor"),
            "Benjamin": resolve_workflow_llm_model("executor"),
            "Lucas": resolve_workflow_llm_model("checker"),
        },
        "llm_remote_configured": bool(settings.openai_api_key and settings.openai_base_url),
        "llm_ready": llm_ready,
        "rag": {
            "hybrid": settings.rag_hybrid_enabled,
            "query_rewrite": settings.rag_query_rewrite,
            "citations": settings.rag_answer_with_citations,
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
            "pdf_pipeline": settings.pdf_pipeline,
            "multi_tenant_enabled": settings.multi_tenant_enabled,
        },
        "lora_defaults": {
            "r": settings.lora_r,
            "alpha": settings.lora_alpha,
            "dropout": settings.lora_dropout,
            "target_modules": settings.lora_target_modules,
        },
    }
