import os
import uuid
from dataclasses import dataclass

import chromadb
from chromadb.utils import embedding_functions

from app.config import settings
from app.services.chroma_where import merge_where


@dataclass
class RetrievedChunk:
    id: str
    content: str
    score: float
    metadata: dict


class ChromaVectorStore:
    """
    参考 Langchain-Chatchat 的 ChromaKBService：
    - PersistentClient 持久化
    - collection 维度组织知识库
    - embedding_function 统一配置
    """

    def __init__(self):
        os.makedirs(settings.chroma_dir, exist_ok=True)
        self.client = chromadb.PersistentClient(path=settings.chroma_dir)
        self.embedding_fn = self._build_embedding_function()
        self.collection = self.client.get_or_create_collection(
            name=settings.chroma_collection,
            embedding_function=self.embedding_fn,
            metadata={"hnsw:space": "cosine"},
        )

    def _build_embedding_function(self):
        """
        优先使用配置的 SentenceTransformerEmbeddingFunction。
        若环境中出现 transformers/tf_keras 兼容问题，自动回退到 Chroma 内置默认 embedding，
        这样服务至少可以稳定启动并支持检索链路调试。
        """
        try:
            return embedding_functions.SentenceTransformerEmbeddingFunction(
                model_name=settings.embedding_model,
                device=settings.embedding_device,
                normalize_embeddings=True,
                local_files_only=settings.embedding_local_files_only,
            )
        except Exception:
            return embedding_functions.DefaultEmbeddingFunction()

    def add_chunks(self, chunks: list[str], metadata_list: list[dict]) -> list[str]:
        if not chunks:
            return []
        ids = [str(uuid.uuid4()) for _ in chunks]
        self.collection.add(
            ids=ids,
            documents=chunks,
            metadatas=metadata_list,
        )
        return ids

    def query(
        self,
        query: str,
        top_k: int,
        score_threshold: float,
        where: dict | None = None,
        tenant_id: str | None = None,
    ) -> list[RetrievedChunk]:
        q_kw: dict = {"query_texts": [query], "n_results": top_k}
        merged = merge_where(tenant_id or settings.default_tenant_id, where)
        if merged:
            q_kw["where"] = merged
        result = self.collection.query(**q_kw)
        docs = result.get("documents", [[]])[0]
        ids = result.get("ids", [[]])[0]
        metas = result.get("metadatas", [[]])[0]
        distances = result.get("distances", [[]])[0]

        chunks: list[RetrievedChunk] = []
        for i, doc in enumerate(docs):
            distance = float(distances[i]) if i < len(distances) else 1.0
            score = 1.0 - distance
            if score >= score_threshold:
                chunks.append(
                    RetrievedChunk(
                        id=ids[i] if i < len(ids) else "",
                        content=doc,
                        score=score,
                        metadata=metas[i] if i < len(metas) else {},
                    )
                )
        return chunks

    def count(self) -> int:
        return self.collection.count()

    def delete_by_source(self, kb_key: str) -> None:
        """kb_key 与入库时 metadata.source 一致。"""
        self.collection.delete(where={"source": kb_key})
