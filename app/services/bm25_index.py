"""
BM25 侧车索引：与 Chroma 向量库并行，用于 Hybrid 检索（RRF 融合）。
持久化 JSON，入库/删除时与 rag_pipeline 同步。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.config import settings
from app.services.vector_store import RetrievedChunk


def _tokenize(text: str) -> list[str]:
    text = (text or "").strip().lower()
    if not text:
        return []
    try:
        import jieba

        return [t.strip() for t in jieba.cut(text, cut_all=False) if len(t.strip()) > 1]
    except Exception:
        parts = re.findall(r"[\w\u4e00-\u9fff]+", text, flags=re.UNICODE)
        return [p for p in parts if len(p) > 1]


def _json_safe_meta(meta: dict) -> dict:
    out: dict[str, Any] = {}
    for k, v in (meta or {}).items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[str(k)] = v
        else:
            out[str(k)] = str(v)
    return out


class Bm25SidecarIndex:
    """与 Chroma 同生命周期的 BM25 索引（按 chunk 粒度）。"""

    def __init__(self):
        self._path = Path(settings.chroma_dir) / settings.rag_bm25_persist_name
        self._entries: list[dict] = []
        self._model = None
        self._tokenized: list[list[str]] = []
        self._load()

    def _load(self) -> None:
        if self._path.exists():
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                self._entries = raw.get("entries", [])
            except Exception:
                self._entries = []
        self._rebuild_model()

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"entries": self._entries}
        self._path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def _rebuild_model(self) -> None:
        self._tokenized = [e.get("tokens") or [] for e in self._entries]
        if not self._tokenized or all(not t for t in self._tokenized):
            self._model = None
            return
        try:
            from rank_bm25 import BM25Okapi

            self._model = BM25Okapi(self._tokenized)
        except Exception:
            self._model = None

    def add_documents(self, ids: list[str], texts: list[str], metadatas: list[dict]) -> None:
        if not ids:
            return
        for cid, text, meta in zip(ids, texts, metadatas):
            tokens = _tokenize(text)
            self._entries.append(
                {
                    "id": cid,
                    "text": text,
                    "tokens": tokens,
                    "metadata": _json_safe_meta(meta),
                }
            )
        self._rebuild_model()
        self._save()

    def remove_by_source(self, kb_key: str) -> None:
        """kb_key 与 Chroma metadata.source 一致（多租户下含 tenant||logical）。"""
        before = len(self._entries)
        self._entries = [
            e for e in self._entries if (e.get("metadata") or {}).get("source") != kb_key
        ]
        if len(self._entries) != before:
            self._rebuild_model()
            self._save()

    def search(
        self,
        query: str,
        top_n: int,
        source_tag: str | None = None,
        tenant_id: str | None = None,
    ) -> list[RetrievedChunk]:
        if not self._model or not self._entries:
            return []
        q_tokens = _tokenize(query)
        if not q_tokens:
            return []
        scores = self._model.get_scores(q_tokens)
        ranked_idx = sorted(range(len(scores)), key=lambda i: float(scores[i]), reverse=True)
        out: list[RetrievedChunk] = []
        max_s = max(float(scores[i]) for i in ranked_idx) if ranked_idx else 1.0
        if max_s <= 0:
            max_s = 1.0
        for i in ranked_idx:
            if len(out) >= top_n:
                break
            e = self._entries[i]
            meta = e.get("metadata") or {}
            if settings.multi_tenant_enabled and tenant_id:
                if meta.get("tenant_id", settings.default_tenant_id) != tenant_id:
                    continue
            if source_tag and meta.get("source_tag") != source_tag:
                continue
            norm = min(1.0, max(0.0, float(scores[i]) / max_s))
            out.append(
                RetrievedChunk(
                    id=e["id"],
                    content=e.get("text") or "",
                    score=norm,
                    metadata=meta,
                )
            )
        return out

    def stats(self) -> dict[str, Any]:
        return {
            "entry_count": len(self._entries),
            "model_ready": self._model is not None,
            "persist_path": str(self._path),
            "persist_exists": self._path.exists(),
        }


bm25_index = Bm25SidecarIndex()
