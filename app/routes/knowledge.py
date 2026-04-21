from collections import Counter
from pathlib import Path
import tempfile

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.config import settings
from app.deps import resolve_tenant_id
from app.schemas import IngestPathRequest
from app.services.bm25_index import bm25_index
from app.services.document_loader import SUPPORTED_EXTS, read_single_file
from app.services.knowledge_store import KnowledgeStore
from app.services.rag_pipeline import rag_pipeline

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
knowledge_store = KnowledgeStore()


@router.post("/ingest_path")
def ingest_path(req: IngestPathRequest, tenant_id: str = Depends(resolve_tenant_id)):
    tid = (req.tenant_id or "").strip() or tenant_id
    result = rag_pipeline.ingest_path(path=req.path, source_tag=req.source_tag, tenant_id=tid)
    if result["loaded_files"] == 0:
        raise HTTPException(status_code=400, detail="未发现可解析文件或文件内容为空")
    knowledge_store.upsert_documents(result.get("documents", []))
    return result


@router.post("/upload_files")
async def upload_files(
    files: list[UploadFile] = File(...),
    source_tag: str = Form("upload"),
    tenant_id: str = Depends(resolve_tenant_id),
    body_tenant: str | None = Form(default=None),
):
    tid = (body_tenant or "").strip() or tenant_id
    docs = []
    with tempfile.TemporaryDirectory(prefix="orion_upload_") as tmp_dir:
        tmp_root = Path(tmp_dir)
        for idx, f in enumerate(files):
            filename = f.filename or f"upload_{idx}.txt"
            suffix = Path(filename).suffix.lower()
            if suffix not in SUPPORTED_EXTS:
                continue
            tmp_path = tmp_root / f"{idx}{suffix}"
            raw = await f.read()
            tmp_path.write_bytes(raw)
            text = read_single_file(tmp_path)
            docs.append({"name": filename, "content": text})
    result = rag_pipeline.ingest_raw_documents(docs, source_tag=source_tag, tenant_id=tid)
    if result["loaded_files"] == 0:
        raise HTTPException(status_code=400, detail="上传内容为空或无法解析")
    knowledge_store.upsert_documents(result.get("documents", []))
    return result


@router.get("/documents")
def list_documents(tenant_id: str = Depends(resolve_tenant_id)):
    docs = knowledge_store.list_documents(tenant_id)
    return {"documents": docs, "total": len(docs)}


@router.get("/stats")
def knowledge_stats(tenant_id: str = Depends(resolve_tenant_id)):
    docs = knowledge_store.list_documents(tenant_id)
    tag_hist = dict(Counter((d.get("source_tag") or "") for d in docs))
    return {
        "tenant_id": tenant_id,
        "multi_tenant_enabled": settings.multi_tenant_enabled,
        "registered_documents": len(docs),
        "vector_chunks": rag_pipeline.vector_store.count(),
        "bm25": bm25_index.stats(),
        "pdf_pipeline": settings.pdf_pipeline,
        "chunking": {
            "chunk_size": settings.chunk_size,
            "chunk_overlap": settings.chunk_overlap,
        },
        "retrieval_defaults": {
            "top_k": settings.top_k,
            "score_threshold": settings.score_threshold,
            "hybrid_enabled": settings.rag_hybrid_enabled,
            "query_rewrite": settings.rag_query_rewrite,
            "answer_citations": settings.rag_answer_with_citations,
        },
        "embedding_model": settings.embedding_model,
        "source_tag_histogram": tag_hist,
    }


@router.post("/chunk_preview")
async def chunk_preview(
    file: UploadFile = File(...),
    chunk_size: int = Form(default=750),
    chunk_overlap: int = Form(default=150),
    prefer_section_split: bool = Form(default=True),
):
    """切块实验室：不落库。"""
    filename = file.filename or "sample.txt"
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTS:
        raise HTTPException(status_code=400, detail=f"不支持的扩展名：{suffix}")
    raw = await file.read()
    with tempfile.TemporaryDirectory(prefix="orion_chunk_lab_") as tmp_dir:
        tmp_path = Path(tmp_dir) / f"lab{suffix}"
        tmp_path.write_bytes(raw)
        text = read_single_file(tmp_path)
    if not (text or "").strip():
        raise HTTPException(status_code=400, detail="文件无文本内容")
    chunks = rag_pipeline.preview_chunks(
        text.strip(),
        chunk_size=max(120, min(chunk_size, 4000)),
        chunk_overlap=max(0, min(chunk_overlap, chunk_size // 2)),
        prefer_section_split=prefer_section_split,
    )
    return {
        "filename": filename,
        "parser": settings.pdf_pipeline if suffix == ".pdf" else "text",
        "chunk_size": chunk_size,
        "chunk_overlap": chunk_overlap,
        "prefer_section_split": prefer_section_split,
        "chunk_count": len(chunks),
        "chunks": chunks,
    }


@router.get("/documents/preview")
def preview_document(source: str, tenant_id: str = Depends(resolve_tenant_id)):
    doc = knowledge_store.get_document(source, tenant_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    return {"document": doc}


@router.delete("/documents")
def delete_document(source: str, tenant_id: str = Depends(resolve_tenant_id)):
    rag_pipeline.delete_source(source)
    ok = knowledge_store.delete_document(source, tenant_id)
    return {"ok": ok}
