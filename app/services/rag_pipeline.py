from collections import defaultdict
from datetime import datetime
from pathlib import Path
import time

from app.config import settings
from app.services.bm25_index import bm25_index
from app.services.document_loader import discover_files, read_single_file
from app.services.llm import LLMService
from app.services.reranker import LocalCrossEncoderReranker
from app.services.session_store import SessionStore
from app.services.splitter import ChineseRecursiveSplitter
from app.services.vector_store import ChromaVectorStore, RetrievedChunk

# 返回给前端的引用片段长度（正文预览）
REF_SNIPPET_CHARS = 1200


def _norm_tenant(tenant_id: str | None) -> str:
    return (tenant_id or settings.default_tenant_id or "default").strip() or "default"


def _kb_key(tenant_id: str, logical_source: str) -> str:
    return f"{_norm_tenant(tenant_id)}||{logical_source}"


class RAGPipeline:
    def __init__(self):
        self.splitter = ChineseRecursiveSplitter(
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )
        self.vector_store = ChromaVectorStore()
        self.llm = LLMService()
        self.reranker = LocalCrossEncoderReranker()
        self.session_store = SessionStore()

    def ingest_path(self, path: str, source_tag: str, tenant_id: str | None = None) -> dict:
        tid = _norm_tenant(tenant_id)
        files = discover_files(path)
        total_chunks = 0
        loaded_files = 0
        loaded_documents = []
        for file_path in files:
            fp = Path(file_path)
            content = read_single_file(fp)
            if not content.strip():
                continue
            doc_kind = fp.suffix.lower().lstrip(".") or "txt"
            prefer = doc_kind in ("pdf", "docx", "md", "markdown")
            chunks = self.splitter.split_text(content, prefer_section_split=prefer)
            sk = _kb_key(tid, str(fp))
            metadata_list = [
                {
                    "source": sk,
                    "tenant_id": tid,
                    "source_tag": source_tag,
                    "chunk_index": i,
                    "doc_kind": doc_kind,
                }
                for i, _ in enumerate(chunks)
            ]
            ids = self.vector_store.add_chunks(chunks, metadata_list)
            bm25_index.add_documents(ids, chunks, metadata_list)
            total_chunks += len(ids)
            loaded_files += 1
            src = str(file_path)
            loaded_documents.append(
                {
                    "source": sk,
                    "name": Path(src).name,
                    "tenant_id": tid,
                    "source_tag": source_tag,
                    "size_bytes": Path(src).stat().st_size if Path(src).exists() else len(content),
                    "status": "parsed",
                    "imported_at": datetime.now().isoformat(timespec="seconds"),
                    "preview": content[:220],
                }
            )

        return {
            "loaded_files": loaded_files,
            "total_chunks": total_chunks,
            "collection_count": self.vector_store.count(),
            "documents": loaded_documents,
        }

    def ingest_raw_documents(
        self, docs: list[dict], source_tag: str, tenant_id: str | None = None
    ) -> dict:
        """
        docs: [{"name": "...", "content": "..."}]
        """
        tid = _norm_tenant(tenant_id)
        total_chunks = 0
        loaded_files = 0
        loaded_documents = []
        for doc in docs:
            content = (doc.get("content") or "").strip()
            if not content:
                continue
            name = doc.get("name") or "uploaded.txt"
            doc_kind = Path(name).suffix.lower().lstrip(".") or "txt"
            prefer = doc_kind in ("pdf", "docx", "md", "markdown")
            chunks = self.splitter.split_text(content, prefer_section_split=prefer)
            sk = _kb_key(tid, name)
            metadata_list = [
                {
                    "source": sk,
                    "tenant_id": tid,
                    "source_tag": source_tag,
                    "chunk_index": i,
                    "doc_kind": doc_kind,
                }
                for i, _ in enumerate(chunks)
            ]
            ids = self.vector_store.add_chunks(chunks, metadata_list)
            bm25_index.add_documents(ids, chunks, metadata_list)
            total_chunks += len(ids)
            loaded_files += 1
            loaded_documents.append(
                {
                    "source": sk,
                    "name": name,
                    "tenant_id": tid,
                    "source_tag": source_tag,
                    "size_bytes": len(content.encode("utf-8")),
                    "status": "parsed",
                    "imported_at": datetime.now().isoformat(timespec="seconds"),
                    "preview": content[:220],
                }
            )
        return {
            "loaded_files": loaded_files,
            "total_chunks": total_chunks,
            "collection_count": self.vector_store.count(),
            "documents": loaded_documents,
        }

    def delete_source(self, kb_key: str):
        self.vector_store.delete_by_source(kb_key)
        bm25_index.remove_by_source(kb_key)

    def detect_intent(self, query: str) -> str:
        q = query.lower()
        if any(x in q for x in ["帮我做", "流程", "计划", "执行", "自动"]):
            return "task_agent"
        if any(x in q for x in ["政策", "规定", "依据", "条款", "文档"]):
            return "knowledge_qa"
        return "general_chat"

    @staticmethod
    def _chroma_where(source_tag_filter: str | None) -> dict | None:
        s = (source_tag_filter or "").strip()
        if not s:
            return None
        return {"source_tag": s}

    def _rewrite_for_retrieval(self, query: str) -> str:
        if not settings.rag_query_rewrite:
            return query
        q = (query or "").strip()
        if len(q) < 60:
            return q
        self.llm.ensure_openai_client()
        if self.llm.client is None and not (
            self.llm.provider == "local_qwen" and self.llm.local_model is not None
        ):
            return q
        try:
            prompt = (
                "将下列内容改写成适合知识库检索的短查询（关键实体+任务意图，不超过45字）。"
                "只输出一行检索式，不要解释。\n\n"
                + q[:4000]
            )
            out = (self.llm.generate(query=prompt, context="", history=[]) or "").strip()
            line = out.split("\n")[0].strip()
            return line[:220] if line else q
        except Exception:
            return q

    @staticmethod
    def _rrf_merge(vec_chunks: list[RetrievedChunk], bm25_chunks: list[RetrievedChunk], k: int) -> list[RetrievedChunk]:
        rrf: dict[str, float] = defaultdict(float)
        by_id: dict[str, RetrievedChunk] = {}
        for rank, c in enumerate(vec_chunks):
            rrf[c.id] += 1.0 / (k + rank + 1)
            by_id[c.id] = c
        for rank, c in enumerate(bm25_chunks):
            rrf[c.id] += 1.0 / (k + rank + 1)
            if c.id not in by_id:
                by_id[c.id] = c
        ordered = sorted(by_id.keys(), key=lambda i: rrf[i], reverse=True)
        return [by_id[i] for i in ordered]

    def _dedupe_by_source(self, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
        max_per = settings.rag_max_chunks_per_source
        if max_per <= 0:
            return chunks
        cnt: dict[str, int] = defaultdict(int)
        out: list[RetrievedChunk] = []
        for c in chunks:
            src = str((c.metadata or {}).get("source") or (c.metadata or {}).get("name") or "")
            if cnt[src] >= max_per:
                continue
            cnt[src] += 1
            out.append(c)
        return out

    def preview_chunks(
        self,
        text: str,
        chunk_size: int,
        chunk_overlap: int,
        prefer_section_split: bool,
    ) -> list[dict]:
        """切块实验室：不落库，仅返回切块预览。"""
        sp = ChineseRecursiveSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        parts = sp.split_text(text, prefer_section_split=prefer_section_split)
        return [
            {"index": i, "char_len": len(p), "preview": p[:420] + ("…" if len(p) > 420 else "")}
            for i, p in enumerate(parts)
        ]

    def _retrieve_chunks_and_meta(
        self,
        original_query: str,
        top_k: int,
        score_threshold: float,
        source_tag_filter: str | None,
        use_retrieval: bool,
        tenant_id: str | None = None,
    ) -> tuple[list[RetrievedChunk], dict]:
        """检索 + 可观测元数据（对齐 Dify/RAGFlow 类「检索追踪」）。"""
        t0 = time.perf_counter()
        tid = _norm_tenant(tenant_id)
        meta: dict = {
            "use_retrieval": use_retrieval,
            "tenant_id": tid,
            "source_tag_filter": (source_tag_filter or "").strip() or None,
            "retrieval_query": "",
            "query_rewritten": False,
            "hybrid_configured": settings.rag_hybrid_enabled,
            "hybrid_used": False,
            "vec_hits_above_threshold": 0,
            "bm25_hits": 0,
            "after_rrf": 0,
            "after_source_dedupe": 0,
            "after_rerank": 0,
            "retrieve_rerank_ms": 0.0,
            "reranker_enabled": settings.use_reranker,
            "citations_numbered_context": settings.rag_answer_with_citations,
        }
        if not use_retrieval:
            meta["retrieve_rerank_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            return [], meta

        rq = self._rewrite_for_retrieval(original_query)
        meta["retrieval_query"] = rq
        meta["query_rewritten"] = rq.strip() != (original_query or "").strip()

        where = self._chroma_where(source_tag_filter)
        vec_n = max(top_k, settings.rerank_top_n) * 2
        vec_chunks = self.vector_store.query(
            rq, vec_n, score_threshold, where=where, tenant_id=tid
        )
        meta["vec_hits_above_threshold"] = len(vec_chunks)

        merged = vec_chunks
        if settings.rag_hybrid_enabled:
            try:
                st = (source_tag_filter or "").strip() or None
                bm25_chunks = bm25_index.search(
                    rq,
                    top_n=settings.rag_bm25_candidates,
                    source_tag=st,
                    tenant_id=tid if settings.multi_tenant_enabled else None,
                )
                meta["bm25_hits"] = len(bm25_chunks)
                merged = self._rrf_merge(vec_chunks, bm25_chunks, settings.rag_rrf_k)
                meta["hybrid_used"] = True
            except Exception:
                merged = vec_chunks
                meta["hybrid_used"] = False
        meta["after_rrf"] = len(merged)

        merged = self._dedupe_by_source(merged)
        meta["after_source_dedupe"] = len(merged)

        final = self.reranker.rerank(original_query, merged, top_n=top_k)
        meta["after_rerank"] = len(final)
        meta["retrieve_rerank_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        return final, meta

    def _refs_and_context(self, chunks: list[RetrievedChunk]) -> tuple[list[dict], str]:
        if settings.rag_answer_with_citations and chunks:
            context = "\n\n".join(f"[{i + 1}] {c.content}" for i, c in enumerate(chunks))
        else:
            context = "\n\n".join(c.content for c in chunks)
        references = [
            {
                "citation_index": i + 1,
                "id": c.id,
                "score": round(c.score, 4),
                "content": c.content[:REF_SNIPPET_CHARS],
                "metadata": c.metadata,
            }
            for i, c in enumerate(chunks)
        ]
        return references, context

    @staticmethod
    def sanitize_orion_bubbles(items: list | None) -> list[dict]:
        """与前端 orionBubbles 同结构，写入 messages_json 时用 snake_case 键 orion_bubbles。"""
        if not items:
            return []
        out: list[dict] = []
        for b in items:
            if not isinstance(b, dict):
                continue
            body = str(b.get("body", ""))
            if len(body) > 15000:
                body = body[:15000] + "…"
            out.append(
                {
                    "codename": str(b.get("codename", ""))[:160],
                    "display_name": str(b.get("display_name", ""))[:240],
                    "role_label": str(b.get("role_label", ""))[:240],
                    "model": str(b.get("model", ""))[:160],
                    "body": body,
                }
            )
        return out

    def ask(
        self,
        session_id: str,
        query: str,
        top_k: int | None = None,
        score_threshold: float | None = None,
        return_context_only: bool = False,
        persist_history: bool = True,
        use_retrieval: bool = True,
        source_tag_filter: str | None = None,
        tenant_id: str | None = None,
        llm_model: str | None = None,
        llm_temperature: float | None = None,
        history_user_content: str | None = None,
        assistant_reasoning: str | None = None,
        assistant_orion_bubbles: list | None = None,
        include_session_history: bool = True,
        llm_force_non_stream: bool = False,
        llm_system_prompt_override: str | None = None,
        llm_dashscope_enable_thinking: bool | None = None,
    ) -> dict:
        top_k = top_k or settings.top_k
        score_threshold = (
            score_threshold if score_threshold is not None else settings.score_threshold
        )
        intent = self.detect_intent(query)

        if use_retrieval:
            chunks, retrieval_meta = self._retrieve_chunks_and_meta(
                query,
                top_k,
                score_threshold,
                source_tag_filter,
                use_retrieval=True,
                tenant_id=tenant_id,
            )
            references, context = self._refs_and_context(chunks)
        else:
            chunks = []
            context = ""
            references = []
            retrieval_meta = {
                "use_retrieval": False,
                "after_rerank": 0,
                "retrieve_rerank_ms": 0.0,
            }

        if return_context_only:
            answer = ""
        else:
            history = (
                self.session_store.get_messages(session_id) if include_session_history else []
            )
            cite = settings.rag_answer_with_citations and bool(chunks)
            answer = self.llm.generate(
                query=query,
                context=context,
                history=history,
                citations_mode=cite,
                model=llm_model,
                temperature=llm_temperature,
                force_non_stream=llm_force_non_stream,
                system_prompt_override=llm_system_prompt_override,
                dashscope_enable_thinking=llm_dashscope_enable_thinking,
            )
            if persist_history:
                huc = (history_user_content or "").strip() if history_user_content is not None else ""
                ustore = huc if huc else query
                history.append({"role": "user", "content": ustore})
                amsg: dict = {"role": "assistant", "content": answer}
                rs = (assistant_reasoning or "").strip()
                if rs:
                    amsg["reasoning"] = rs
                gb = self.sanitize_orion_bubbles(assistant_orion_bubbles)
                if gb:
                    amsg["orion_bubbles"] = gb
                history.append(amsg)
                history = history[-12:]
                self.session_store.save_messages(session_id, history)

        return {
            "answer": answer,
            "intent": intent,
            "retrieved_chunks": references,
            "history_turns": len(self.session_store.get_messages(session_id)) // 2,
            "retrieval_meta": retrieval_meta,
        }

    def ask_stream(
        self,
        session_id: str,
        query: str,
        top_k: int | None = None,
        score_threshold: float | None = None,
        use_retrieval: bool = True,
        source_tag_filter: str | None = None,
        tenant_id: str | None = None,
        history_user_content: str | None = None,
    ):
        top_k = top_k or settings.top_k
        score_threshold = (
            score_threshold if score_threshold is not None else settings.score_threshold
        )
        intent = self.detect_intent(query)
        if use_retrieval:
            chunks, retrieval_meta = self._retrieve_chunks_and_meta(
                query,
                top_k,
                score_threshold,
                source_tag_filter,
                use_retrieval=True,
                tenant_id=tenant_id,
            )
        else:
            chunks = []
            retrieval_meta = {
                "use_retrieval": False,
                "after_rerank": 0,
                "retrieve_rerank_ms": 0.0,
            }
        references, context = self._refs_and_context(chunks)
        history = self.session_store.get_messages(session_id)
        full_answer = ""
        full_reasoning = ""
        cite = settings.rag_answer_with_citations and bool(chunks)
        for event in self.llm.generate_stream(
            query=query, context=context, history=history, citations_mode=cite
        ):
            if isinstance(event, str):
                full_answer += event
                yield {"type": "token", "token": event, "intent": intent}
                continue
            evt_type = event.get("type", "token")
            token = event.get("token", "")
            if not token:
                continue
            if evt_type == "reasoning":
                full_reasoning += token
                yield {"type": "reasoning", "token": token, "intent": intent}
            else:
                full_answer += token
                yield {"type": "token", "token": token, "intent": intent}
        huc = (history_user_content or "").strip() if history_user_content is not None else ""
        ustore = huc if huc else query
        history.append({"role": "user", "content": ustore})
        amsg2: dict = {"role": "assistant", "content": full_answer}
        rs2 = (full_reasoning or "").strip()
        if rs2:
            amsg2["reasoning"] = rs2
        history.append(amsg2)
        history = history[-12:]
        self.session_store.save_messages(session_id, history)
        yield {
            "type": "done",
            "answer": full_answer,
            "reasoning": full_reasoning,
            "intent": intent,
            "retrieved_chunks": references,
            "history_turns": len(history) // 2,
            "retrieval_meta": retrieval_meta,
        }

    def list_sessions(self) -> list[dict]:
        return self.session_store.list_sessions()

    def delete_session(self, session_id: str):
        self.session_store.delete_session(session_id)


rag_pipeline = RAGPipeline()
