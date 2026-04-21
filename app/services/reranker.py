from app.config import settings


class LocalCrossEncoderReranker:
    def __init__(self):
        self.enabled = settings.use_reranker
        self.model = None
        if self.enabled:
            try:
                from sentence_transformers import CrossEncoder

                self.model = CrossEncoder(
                    settings.reranker_model,
                    device="cpu",
                    trust_remote_code=False,
                    local_files_only=True,
                )
            except Exception:
                self.enabled = False
                self.model = None

    def rerank(self, query: str, chunks: list, top_n: int) -> list:
        if not chunks:
            return chunks
        if not self.enabled or self.model is None:
            return chunks[:top_n]

        pairs = [[query, c.content] for c in chunks]
        scores = self.model.predict(pairs)
        enriched = list(zip(chunks, scores))
        enriched.sort(key=lambda x: float(x[1]), reverse=True)
        out = []
        for chunk, s in enriched[:top_n]:
            chunk.score = float(s)
            out.append(chunk)
        return out
