from fastapi import APIRouter

from app.config import settings
from app.services.bm25_index import bm25_index
from app.services.rag_pipeline import rag_pipeline

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("/overview")
def overview():
    sessions = rag_pipeline.list_sessions()
    total_turns = sum(s.get("turns", 0) for s in sessions)
    return {
        "session_count": len(sessions),
        "total_turns": total_turns,
        "kb_chunk_count": rag_pipeline.vector_store.count(),
        "avg_turns_per_session": round(total_turns / len(sessions), 2) if sessions else 0.0,
        "bm25": bm25_index.stats(),
        "rag_config": {
            "hybrid_enabled": settings.rag_hybrid_enabled,
            "query_rewrite": settings.rag_query_rewrite,
            "answer_citations": settings.rag_answer_with_citations,
            "workflow_use_rag": settings.workflow_use_rag,
        },
    }
