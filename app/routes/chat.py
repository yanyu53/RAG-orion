import json
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.deps import resolve_tenant_id
from app.schemas import AskRequest, AskResponse
from app.services.document_loader import read_single_file
from app.services.rag_pipeline import rag_pipeline
from app.sse import SSE_STREAM_HEADERS

router = APIRouter(prefix="/chat", tags=["chat"])
TEXT_EXTS = {".txt", ".md", ".csv", ".json"}


@router.post("/ask", response_model=AskResponse)
def ask(req: AskRequest, tenant_id: str = Depends(resolve_tenant_id)):
    tid = (req.tenant_id or "").strip() or tenant_id
    result = rag_pipeline.ask(
        session_id=req.session_id,
        query=req.query,
        top_k=req.top_k,
        score_threshold=req.score_threshold,
        return_context_only=req.return_context_only,
        use_retrieval=req.use_retrieval,
        source_tag_filter=req.source_tag_filter,
        tenant_id=tid,
    )
    return AskResponse(**result)


@router.post("/ask_stream")
def ask_stream(req: AskRequest, tenant_id: str = Depends(resolve_tenant_id)):
    tid = (req.tenant_id or "").strip() or tenant_id

    def event_stream():
        for event in rag_pipeline.ask_stream(
            session_id=req.session_id,
            query=req.query,
            top_k=req.top_k,
            score_threshold=req.score_threshold,
            use_retrieval=req.use_retrieval,
            source_tag_filter=req.source_tag_filter,
            tenant_id=tid,
        ):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=dict(SSE_STREAM_HEADERS),
    )


@router.post("/ask_stream_with_file")
async def ask_stream_with_file(
    session_id: str = Form(...),
    query: str = Form(...),
    top_k: int = Form(default=4),
    score_threshold: float = Form(default=0.35),
    use_retrieval: bool = Form(default=True),
    source_tag_filter: str | None = Form(default=None),
    tenant_id: str | None = Form(default=None),
    file: UploadFile = File(...),
    header_tenant: str = Depends(resolve_tenant_id),
):
    filename = file.filename or "uploaded.txt"
    suffix = Path(filename).suffix.lower()
    if suffix not in TEXT_EXTS:
        raise HTTPException(status_code=400, detail="仅支持文本文件（txt/md/csv/json）")
    raw = await file.read()
    with tempfile.TemporaryDirectory(prefix="orion_stream_file_") as tmp_dir:
        tmp_path = Path(tmp_dir) / f"stream_file{suffix}"
        tmp_path.write_bytes(raw)
        content = (read_single_file(tmp_path) or "").strip()
    if not content:
        raise HTTPException(status_code=400, detail="文件内容为空或无法解析为文本")
    content = content[:12000]
    merged_query = f"用户问题：{query}\n\n文件名：{filename}\n文件内容：\n{content}"
    tid = (tenant_id or "").strip() or header_tenant
    qstrip = (query or "").strip()
    hist_user = f"{qstrip}\n[附件] {filename}" if qstrip else f"[附件] {filename}"

    def event_stream():
        for event in rag_pipeline.ask_stream(
            session_id=session_id,
            query=merged_query,
            top_k=top_k,
            score_threshold=score_threshold,
            use_retrieval=use_retrieval,
            source_tag_filter=source_tag_filter,
            tenant_id=tid,
            history_user_content=hist_user,
        ):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=dict(SSE_STREAM_HEADERS),
    )


@router.post("/ask_with_file")
async def ask_with_file(
    session_id: str = Form(...),
    query: str = Form(...),
    file: UploadFile = File(...),
):
    filename = file.filename or "uploaded.txt"
    suffix = Path(filename).suffix.lower()
    if suffix not in TEXT_EXTS:
        raise HTTPException(status_code=400, detail="仅支持文本文件（txt/md/csv/json）")

    raw = await file.read()
    with tempfile.TemporaryDirectory(prefix="orion_chat_file_") as tmp_dir:
        tmp_path = Path(tmp_dir) / f"chat_file{suffix}"
        tmp_path.write_bytes(raw)
        content = (read_single_file(tmp_path) or "").strip()

    if not content:
        raise HTTPException(status_code=400, detail="文件内容为空或无法解析为文本")

    # 控制上下文长度，避免单次输入过大导致模型超时。
    content = content[:12000]
    full_query = f"用户问题：{query}\n\n文件名：{filename}\n文件内容：\n{content}"
    history = rag_pipeline.session_store.get_messages(session_id)
    answer = rag_pipeline.llm.generate(query=full_query, context="", history=history)
    history.append({"role": "user", "content": f"[文件问答] {query} ({filename})"})
    history.append({"role": "assistant", "content": answer})
    rag_pipeline.session_store.save_messages(session_id, history[-12:])
    return {
        "answer": answer,
        "intent": "file_qa",
        "retrieved_chunks": [],
        "history_turns": len(history[-12:]) // 2,
    }


@router.get("/sessions")
def list_sessions():
    return {"sessions": rag_pipeline.list_sessions()}


@router.get("/sessions/{session_id}/messages")
def get_session_messages(session_id: str):
    messages = rag_pipeline.session_store.get_messages(session_id)
    return {"session_id": session_id, "messages": messages}


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str):
    rag_pipeline.delete_session(session_id)
    return {"ok": True}
