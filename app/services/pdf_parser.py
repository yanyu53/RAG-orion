"""
版面级 PDF 文本抽取（向 RAGFlow / MinerU 靠拢）：
- pymupdf：按块输出，结构优于纯 pypdf 流式拼接
- mineru：可选外部命令，将输出目录中的 md 合并为正文
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path


def read_pdf_pymupdf(path: Path) -> str | None:
    try:
        import fitz  # PyMuPDF
    except ImportError:
        return None
    doc = fitz.open(str(path))
    parts: list[str] = []
    try:
        for i in range(len(doc)):
            page = doc[i]
            blocks = page.get_text("blocks")
            lines: list[str] = []
            for b in blocks:
                if len(b) < 5:
                    continue
                t = (b[4] or "").strip()
                if t:
                    lines.append(t)
            if lines:
                parts.append(f"\n--- 第{i + 1}页 ---\n" + "\n\n".join(lines))
    finally:
        doc.close()
    return "\n".join(parts).strip() or None


def read_pdf_pypdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    out: list[str] = []
    for i, page in enumerate(reader.pages):
        t = (page.extract_text() or "").strip()
        if t:
            out.append(f"\n--- 第{i + 1}页 ---\n{t}")
    return "\n".join(out).strip()


def read_pdf_mineru(path: Path, command_template: str, timeout_sec: int) -> str | None:
    """
    command_template 需包含 {input}；可选 {output_dir}。
    例：magic-pdf -p {input} -o {output_dir}
    执行后在 output_dir 下递归查找 .md 合并。
    """
    cmd = (command_template or "").strip()
    if not cmd or "{input}" not in cmd:
        return None
    with tempfile.TemporaryDirectory(prefix="orion_mineru_") as tmp:
        out_dir = Path(tmp) / "out"
        out_dir.mkdir(parents=True, exist_ok=True)
        rendered = cmd.format(input=str(path.resolve()), output_dir=str(out_dir))
        try:
            subprocess.run(
                rendered,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return None
        md_files = sorted(out_dir.rglob("*.md"))
        if not md_files:
            return None
        texts: list[str] = []
        for mf in md_files:
            try:
                texts.append(mf.read_text(encoding="utf-8", errors="ignore").strip())
            except OSError:
                continue
        merged = "\n\n".join(t for t in texts if t)
        return merged.strip() or None


def read_pdf_for_pipeline(path: Path, pipeline: str, mineru_cmd: str, mineru_timeout: int) -> str:
    pipeline = (pipeline or "pypdf").lower().strip()
    if pipeline == "mineru":
        t = read_pdf_mineru(path, mineru_cmd, mineru_timeout)
        if t:
            return t
    if pipeline in ("pymupdf", "mineru", "auto"):
        t = read_pdf_pymupdf(path)
        if t:
            return t
    return read_pdf_pypdf(path)
