import asyncio
import json
import logging
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.deps import resolve_tenant_id
from app.schemas import (
    AgentSolveRequest,
    AgentSolveResponse,
    ToolRagRequest,
    ToolRagResponse,
    WorkflowRunRequest,
    WorkflowRunResponse,
    WorkflowSaveRequest,
)
from app.config import settings
from app.services.agent_orchestrator import _node_config_lines, agent_orchestrator
from app.services.rag_pipeline import rag_pipeline
from app.services.tool_rag_agent import run_tool_rag
from app.services.workflow_store import workflow_store
from app.sse import SSE_STREAM_HEADERS

router = APIRouter(prefix="/agents", tags=["agents"])
TEXT_EXTS = {".txt", ".md", ".csv", ".json"}


def _planning_query(req: AgentSolveRequest) -> str:
    if req.display_query and str(req.display_query).strip():
        return str(req.display_query).strip()
    full = req.query or ""
    for sep in ("用户问题：", "用户问题:"):
        if sep in full:
            part = full.split(sep, 1)[1].split("\n")[0].strip()
            if part:
                return part[:200]
    for raw in full.split("\n"):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("请严格依据") or line.startswith("若信息不足"):
            continue
        return (line[:200] + "…") if len(line) > 200 else line
    return ""


@router.post("/solve", response_model=AgentSolveResponse)
def solve(req: AgentSolveRequest, tenant_id: str = Depends(resolve_tenant_id)):
    tid = (req.tenant_id or "").strip() or tenant_id
    nodes = req.nodes
    edges = req.edges
    if (not nodes or not edges) and req.workflow_name:
        wf = workflow_store.load(req.workflow_name)
        if wf:
            nodes = wf.get("nodes") or []
            edges = wf.get("edges") or []
    result = agent_orchestrator.solve(
        session_id=req.session_id,
        query=req.query,
        nodes=nodes,
        edges=edges,
        display_query=_planning_query(req),
        tenant_id=tid,
    )
    return AgentSolveResponse(**result)


@router.post("/tool_rag", response_model=ToolRagResponse)
def tool_rag(req: ToolRagRequest, tenant_id: str = Depends(resolve_tenant_id)):
    tid = (req.tenant_id or "").strip() or tenant_id
    top_k = req.top_k or settings.top_k
    thr = req.score_threshold if req.score_threshold is not None else settings.score_threshold
    out = run_tool_rag(
        query=req.query,
        tenant_id=tid,
        top_k=top_k,
        score_threshold=thr,
        source_tag_filter=req.source_tag_filter,
        max_rounds=req.max_tool_rounds,
    )
    hist = rag_pipeline.session_store.get_messages(req.session_id)
    hist.append({"role": "user", "content": f"[工具式多轮检索] {req.query}"})
    hist.append({"role": "assistant", "content": out.get("answer") or ""})
    rag_pipeline.session_store.save_messages(req.session_id, hist[-12:])
    return ToolRagResponse(**out)


@router.post("/solve_with_file", response_model=AgentSolveResponse)
async def solve_with_file(
    session_id: str = Form(...),
    query: str = Form(...),
    workflow_name: str | None = Form(default=None),
    tenant_id: str | None = Form(default=None),
    file: UploadFile = File(...),
    header_tenant: str = Depends(resolve_tenant_id),
):
    filename = file.filename or "uploaded.txt"
    suffix = Path(filename).suffix.lower()
    if suffix not in TEXT_EXTS:
        raise HTTPException(status_code=400, detail="仅支持文本文件（txt/md/csv/json）")
    raw = await file.read()
    with tempfile.TemporaryDirectory(prefix="orion_agents_file_") as tmp_dir:
        tmp_path = Path(tmp_dir) / f"agents_file{suffix}"
        tmp_path.write_bytes(raw)
        from app.services.document_loader import read_single_file

        content = (read_single_file(tmp_path) or "").strip()
    if not content:
        raise HTTPException(status_code=400, detail="文件内容为空或无法解析为文本")
    content = content[:12000]
    merged_query = f"用户问题：{query}\n\n文件名：{filename}\n文件内容：\n{content}"

    nodes = None
    edges = None
    if workflow_name:
        wf = workflow_store.load(workflow_name)
        if wf:
            nodes = wf.get("nodes") or []
            edges = wf.get("edges") or []
    tid = (tenant_id or "").strip() or header_tenant
    disp = f"{query.strip()}\n[附件] {filename}" if query.strip() else f"[附件] {filename}"
    result = agent_orchestrator.solve(
        session_id=session_id,
        query=merged_query,
        nodes=nodes,
        edges=edges,
        display_query=disp,
        tenant_id=tid,
    )
    return AgentSolveResponse(**result)


@router.post("/workflow/run", response_model=WorkflowRunResponse)
def run_workflow(req: WorkflowRunRequest, tenant_id: str = Depends(resolve_tenant_id)):
    tid = (req.tenant_id or "").strip() or tenant_id
    result = agent_orchestrator.run_workflow(
        session_id=req.session_id,
        query=req.query,
        nodes=[x.model_dump() for x in req.nodes],
        edges=[x.model_dump() for x in req.edges],
        tenant_id=tid,
    )
    return WorkflowRunResponse(**result)


@router.get("/workflow/stats")
def workflow_stats():
    return agent_orchestrator.get_stats()


@router.post("/workflow/stream")
def stream_workflow(req: WorkflowRunRequest, tenant_id: str = Depends(resolve_tenant_id)):
    run_id = str(uuid.uuid4())
    tid = (req.tenant_id or "").strip() or tenant_id

    def event_stream():
        for evt in agent_orchestrator.execute_workflow(
            run_id=run_id,
            session_id=req.session_id,
            query=req.query,
            nodes=[x.model_dump() for x in req.nodes],
            edges=[x.model_dump() for x in req.edges],
            tenant_id=tid,
        ):
            yield f"data: {json.dumps({'type': 'trace', 'run_id': run_id, **evt}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'type': 'done', 'run_id': run_id}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=dict(SSE_STREAM_HEADERS),
    )


@router.post("/solve_stream")
async def solve_stream(req: AgentSolveRequest, tenant_id: str = Depends(resolve_tenant_id)):
    tid = (req.tenant_id or "").strip() or tenant_id
    nodes = req.nodes
    edges = req.edges
    if (not nodes or not edges) and req.workflow_name:
        wf = workflow_store.load(req.workflow_name)
        if wf:
            nodes = wf.get("nodes") or []
            edges = wf.get("edges") or []

    run_id = str(uuid.uuid4())

    def role_title(role: str) -> str:
        return {
            "supervisor": "监管Agent",
            "executor": "执行Agent",
            "checker": "校验Agent",
            "start": "开始节点",
            "end": "结束节点",
        }.get((role or "").lower(), "执行Agent")

    async def event_stream():
        pq = _planning_query(req)
        query = req.query
        # 与 SSE thinking 同步累积，供写入会话历史的 assistant.reasoning
        think_parts: list[str] = []
        # 与 SSE agent_bubble 同步，供写入 assistant.orion_bubbles（刷新后恢复分角色气泡）
        orion_bubbles_acc: list[dict] = []
        node_map = {str(n.get("id")): n for n in (nodes or []) if isinstance(n, dict)}
        plan = agent_orchestrator._planner(pq)  # noqa: SLF001
        orion_team = (settings.agent_output_mode or "").strip().lower() in (
            "orion-team",
            "grok-team",
        )
        if orion_team:
            orion_intro = "【Orion Agent Team】单遍 · 无回退 · 接力\n"
            think_parts.append(orion_intro)
            yield f"data: {json.dumps({'type': 'thinking', 'token': orion_intro}, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0)
        else:
            planning_title = "【协同规划】\n"
            think_parts.append(planning_title)
            yield f"data: {json.dumps({'type': 'thinking', 'token': planning_title}, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0)
            for idx, step in enumerate(plan, 1):
                token = f"{idx}. {step}\n"
                think_parts.append(token)
                yield f"data: {json.dumps({'type': 'thinking', 'token': token}, ensure_ascii=False)}\n\n"
                await asyncio.sleep(0)

        trace = []
        if nodes and edges:
            if orion_team:
                intro = "\n── 团队执行（分角色气泡 + 最终回答）──\n"
            else:
                intro = (
                    "\n工作流执行轨迹：\n"
                    + (
                        "（WORKFLOW_USE_RAG=true：执行/监管可带检索；校验或含检索。）\n"
                        if settings.workflow_use_rag
                        else "（WORKFLOW_USE_RAG=false：纯模型链，执行不查库；监管跳过检索。）\n"
                    )
                    + "下方为各步产出摘要。\n"
                )
            think_parts.append(intro)
            yield f"data: {json.dumps({'type': 'thinking', 'token': intro}, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0)
            try:
                for evt in agent_orchestrator.execute_workflow(
                    run_id, req.session_id, query, nodes, edges, tenant_id=tid
                ):
                    trace.append(evt)
                    node_id = evt.get("node_id")
                    node = node_map.get(str(node_id), {})
                    label = node.get("label") or node_id
                    role = node.get("role") or "executor"
                    title = role_title(role)
                    status = evt.get("status")
                    om = evt.get("orion") if isinstance(evt.get("orion"), dict) else None
                    if not om and isinstance(evt.get("grok"), dict):
                        om = evt.get("grok")
                    if orion_team and om and status == "completed":
                        bubble_payload = {
                            "type": "agent_bubble",
                            "run_id": run_id,
                            "node_id": node_id,
                            "codename": om.get("codename", ""),
                            "display_name": om.get("display_name", ""),
                            "role_label": om.get("role_label", ""),
                            "model": om.get("model", ""),
                            "body": (om.get("body") or "")[:12000],
                        }
                        orion_bubbles_acc.append(
                            {
                                "codename": bubble_payload["codename"] or "",
                                "display_name": bubble_payload["display_name"] or "",
                                "role_label": bubble_payload["role_label"] or "",
                                "model": bubble_payload["model"] or "",
                                "body": bubble_payload["body"] or "",
                            }
                        )
                        yield f"data: {json.dumps(bubble_payload, ensure_ascii=False)}\n\n"
                        await asyncio.sleep(0)
                    if status == "running":
                        if orion_team:
                            thought = f"⋯ {title}（{label}）执行中…\n"
                        else:
                            cfg = _node_config_lines(node)
                            thought = f"{title}（{label}）：开始执行。\n"
                            rlow = (role or "").lower()
                            if rlow == "executor":
                                thought += (
                                    "— 检索 + 生成 —\n"
                                    if settings.workflow_use_rag
                                    else "— 不检索，直接生成 —\n"
                                )
                            elif rlow == "supervisor":
                                thought += (
                                    "— 监管 + 检索上下文 —\n"
                                    if settings.workflow_use_rag
                                    else "— 监管调度（未检索）—\n"
                                )
                            elif rlow == "checker":
                                thought += "— 规则/证据校验或 LLM 判 PASS/FAIL —\n"
                            elif rlow in ("start", "end"):
                                thought += "— 流程节点（无 LLM）—\n"
                            if cfg:
                                thought += f"{cfg}\n"
                    elif status == "completed":
                        msg = (evt.get("message") or "这一环节已完成").strip()
                        om_done = evt.get("orion") if isinstance(evt.get("orion"), dict) else None
                        if not om_done and isinstance(evt.get("grok"), dict):
                            om_done = evt.get("grok")
                        if orion_team and om_done:
                            thought = f"✓ {om_done.get('codename', title)} · {msg}\n"
                        else:
                            thought = f"{title}（{label}）：{msg}\n"
                            ullm = evt.get("used_llm_generation")
                            if ullm is True:
                                thought += "— 含 LLM 生成 —\n"
                            elif ullm is False:
                                thought += "— 无完整 LLM 生成（规则/检索为主）—\n"
                            rh = evt.get("retrieval_hits")
                            if rh is not None:
                                thought += f"— 检索命中：{rh} —\n"
                            dp = (evt.get("draft_preview") or "").strip()
                            if dp:
                                thought += "— 产出摘要 —\n" + dp + "\n"
                    elif status == "failed":
                        msg = (evt.get("message") or "").strip()
                        if orion_team:
                            thought = f"✗ {title}（{label}）：{msg}\n"
                        elif "已达最大回退次数" in msg or "执行 Agent LLM" in msg or "LLM 调用失败" in msg:
                            thought = f"{title}（{label}）：{msg}\n"
                        else:
                            thought = f"{title}（{label}）：校验未通过，已触发回退或重试。\n"
                    else:
                        thought = f"{title}（{label}）：状态更新为 {status}。\n"
                    yield f"data: {json.dumps({'type': 'trace', 'run_id': run_id, **evt}, ensure_ascii=False)}\n\n"
                    think_parts.append(thought)
                    yield f"data: {json.dumps({'type': 'thinking', 'token': thought}, ensure_ascii=False)}\n\n"
                    await asyncio.sleep(0)
            except Exception as loop_exc:
                logging.exception("solve_stream 工作流执行异常")
                err_evt = {
                    "node_id": "",
                    "status": "failed",
                    "message": f"工作流执行中断：{loop_exc!s}"[:500],
                    "duration_ms": 0,
                }
                trace.append(err_evt)
                yield f"data: {json.dumps({'type': 'trace', 'run_id': run_id, **err_evt}, ensure_ascii=False)}\n\n"
                fail_tok = f"\n▶ 工作流异常：{err_evt['message']}\n"
                think_parts.append(fail_tok)
                yield f"data: {json.dumps({'type': 'thinking', 'token': fail_tok}, ensure_ascii=False)}\n\n"
                await asyncio.sleep(0)
        else:
            hint = "\n无工作流 DAG，已走默认多 Agent 链路。\n"
            think_parts.append(hint)
            yield f"data: {json.dumps({'type': 'thinking', 'token': hint}, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0)

        tail = (
            "\n▶ 工作流结束：检索 + 生成最终回答…\n"
            if settings.workflow_use_rag
            else "\n▶ 工作流结束：汇总最终回答（未检索）…\n"
        )
        think_parts.append(tail)
        yield f"data: {json.dumps({'type': 'thinking', 'token': tail}, ensure_ascii=False)}\n\n"
        await asyncio.sleep(0)

        trace_out = trace[-120:] if len(trace) > 120 else trace
        reasoning_persist = "".join(think_parts)
        if len(reasoning_persist) > 480_000:
            reasoning_persist = reasoning_persist[:480_000] + "\n…（思考过程过长已截断）"
        hist_user = pq.strip() if pq.strip() else None
        ustore = hist_user if hist_user else query
        try:
            retrieval = rag_pipeline.ask(
                session_id=req.session_id,
                query=query,
                return_context_only=False,
                use_retrieval=settings.workflow_use_rag,
                tenant_id=tid,
                history_user_content=hist_user,
                assistant_reasoning=reasoning_persist.strip() or None,
                assistant_orion_bubbles=orion_bubbles_acc if orion_bubbles_acc else None,
            )
            answer = agent_orchestrator._responder(  # noqa: SLF001
                query,
                plan,
                retrieval["retrieved_chunks"],
                retrieval["answer"],
            )
            refs = retrieval["retrieved_chunks"]
            final_retrieval_meta = retrieval.get("retrieval_meta")
        except Exception as exc:
            logging.exception("solve_stream 最终汇总 rag_pipeline.ask 失败")
            hint = str(exc).strip()[:600]
            answer = (
                "最终回答生成失败。常见原因：上游 LLM 返回 429（当日额度用尽）、超时或网络中断。\n"
                "若为额度问题，请明日再试、在配置中更换其它模型，或减少工作流内节点次数。\n"
                f"详情：{hint}"
            )
            refs = []
            final_retrieval_meta = None
            hist = rag_pipeline.session_store.get_messages(req.session_id)
            am_fail: dict = {"role": "assistant", "content": answer}
            if reasoning_persist.strip():
                am_fail["reasoning"] = reasoning_persist.strip()
            gb_fail = rag_pipeline.sanitize_orion_bubbles(orion_bubbles_acc)
            if gb_fail:
                am_fail["orion_bubbles"] = gb_fail
            hist.append({"role": "user", "content": ustore})
            hist.append(am_fail)
            rag_pipeline.session_store.save_messages(req.session_id, hist[-12:])
        payload = {
            "type": "done",
            "answer": answer,
            "references": refs,
            "retrieval_meta": final_retrieval_meta,
            "trace": trace_out,
            "trace_truncated": len(trace) > len(trace_out),
            "workflow_name": req.workflow_name or "",
            "workflow_used": bool(nodes and edges),
        }
        yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=dict(SSE_STREAM_HEADERS),
    )


@router.post("/workflow/save")
def save_workflow(req: WorkflowSaveRequest):
    workflow_store.save(
        req.name,
        {
            "name": req.name,
            "nodes": [x.model_dump() for x in req.nodes],
            "edges": [x.model_dump() for x in req.edges],
        },
    )
    return {"ok": True}


@router.get("/workflow/list")
def list_workflows():
    return {"names": workflow_store.list_names()}


@router.get("/workflow/load/{name}")
def load_workflow(name: str):
    data = workflow_store.load(name)
    if not data:
        return {"ok": False, "reason": "not found"}
    return {"ok": True, "workflow": data}
