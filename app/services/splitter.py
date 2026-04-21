import re


class ChineseRecursiveSplitter:
    """
    参考 Langchain-Chatchat 的中文递归切分思路：
    优先按段落、换行、句号、分号、逗号逐级切分。
    """

    def __init__(self, chunk_size: int, chunk_overlap: int):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.separators = [r"\n\n", r"\n", r"。|！|？", r"；|;", r"，|,"]

    def split_text(self, text: str, prefer_section_split: bool = False) -> list[str]:
        text = re.sub(r"\n{2,}", "\n", text).strip()
        if not text:
            return []
        if prefer_section_split and "\n## " in text:
            sections = re.split(r"(?=\n## )", text)
            sections = [s.strip() for s in sections if s.strip()]
            if len(sections) > 1:
                out: list[str] = []
                for sec in sections:
                    out.extend(self._split_recursive(sec, self.separators))
                return self._merge_with_overlap(out)
        chunks = self._split_recursive(text, self.separators)
        return self._merge_with_overlap(chunks)

    def _split_recursive(self, text: str, separators: list[str]) -> list[str]:
        if len(text) <= self.chunk_size:
            return [text]
        if not separators:
            return [text[i:i + self.chunk_size] for i in range(0, len(text), self.chunk_size)]

        sep = separators[0]
        parts = [x.strip() for x in re.split(sep, text) if x.strip()]
        if len(parts) <= 1:
            return self._split_recursive(text, separators[1:])

        out: list[str] = []
        for part in parts:
            if len(part) <= self.chunk_size:
                out.append(part)
            else:
                out.extend(self._split_recursive(part, separators[1:]))
        return out

    def _merge_with_overlap(self, units: list[str]) -> list[str]:
        merged: list[str] = []
        current = ""
        for u in units:
            if not current:
                current = u
                continue
            if len(current) + len(u) + 1 <= self.chunk_size:
                current = f"{current}\n{u}"
            else:
                merged.append(current)
                overlap = current[-self.chunk_overlap:] if self.chunk_overlap > 0 else ""
                current = f"{overlap}{u}"
        if current:
            merged.append(current)
        return [x.strip() for x in merged if x.strip()]
