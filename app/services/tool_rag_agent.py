"""
轻量「工具式多轮检索」：模型通过固定协议请求补充检索（对齐 Qwen-Agent / ReAct 思路的极简版）。
单独一行：__TOOL_RETRIEVE__<短检索句>
"""

from __future__ import annotations

from app.config import settings
from app.services.rag_pipeline import rag_pipeline

TOOL_PREFIX = "__TOOL_RETRIEVE__"


def run_tool_rag(
    query: str,
    tenant_id: str | None,
    top_k: int,
    score_threshold: float,
    source_tag_filter: str | None,
    max_rounds: int | None = None,
) -> dict:
    max_rounds = max_rounds or settings.tool_rag_max_rounds
    max_rounds = max(1, min(max_rounds, 8))
    evidence: list[str] = []
    tool_log: list[dict] = []
    history: list[dict] = []

    for r in range(max_rounds):
        guide = (
            "你是知识库问答助手。若当前证据不足，请**仅输出一行**：\n"
            f"{TOOL_PREFIX}<一句检索关键词或短问句>\n"
            "若证据已足够回答问题，则**不要**输出上述行，直接用中文写出完整最终答案（可含要点列表）。\n"
        )
        if evidence:
            guide += "\n已检索到的证据片段：\n" + "\n\n---\n\n".join(evidence)
        user_block = f"{guide}\n\n用户问题：\n{query}"
        out = (rag_pipeline.llm.generate(query=user_block, context="", history=history) or "").strip()

        tool_line = None
        for ln in out.splitlines():
            s = ln.strip()
            if s.startswith(TOOL_PREFIX):
                tool_line = s
                break
        if not tool_line:
            return {
                "answer": out,
                "tool_log": tool_log,
                "rounds_used": r + 1,
                "stopped": "answer",
            }

        subq = tool_line[len(TOOL_PREFIX) :].strip() or query
        chunks, meta = rag_pipeline._retrieve_chunks_and_meta(  # noqa: SLF001
            subq,
            top_k,
            score_threshold,
            source_tag_filter,
            True,
            tenant_id=tenant_id,
        )
        tool_log.append({"round": r + 1, "subquery": subq, "retrieval_meta": meta})
        block = "\n\n".join(c.content[:1200] for c in chunks)
        evidence.append(f"【第{r + 1}次补充检索】\n{block}" if block else f"【第{r + 1}次补充检索】（无命中）")

    ctx = "\n\n---\n\n".join(evidence)
    cite = settings.rag_answer_with_citations and bool(ctx.strip())
    final = (
        rag_pipeline.llm.generate(
            query=f"请仅依据下列证据回答用户问题，不要编造。\n用户问题：{query}",
            context=ctx,
            history=history,
            citations_mode=cite,
        )
        or ""
    ).strip()
    return {
        "answer": final,
        "tool_log": tool_log,
        "rounds_used": max_rounds,
        "stopped": "max_rounds",
    }
