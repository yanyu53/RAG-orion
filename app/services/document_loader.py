import csv
import json
from pathlib import Path

from docx import Document as DocxDocument
from pptx import Presentation

from app.config import settings
from app.services.pdf_parser import read_pdf_for_pipeline

SUPPORTED_EXTS = {".txt", ".md", ".pdf", ".docx", ".pptx", ".csv", ".json"}


def read_single_file(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTS:
        return ""

    if suffix in {".txt", ".md"}:
        return path.read_text(encoding="utf-8", errors="ignore")

    if suffix == ".pdf":
        return read_pdf_for_pipeline(
            path,
            settings.pdf_pipeline,
            settings.mineru_command,
            settings.mineru_timeout_sec,
        )

    if suffix == ".docx":
        doc = DocxDocument(str(path))
        parts = []
        for p in doc.paragraphs:
            text = (p.text or "").strip()
            if not text:
                continue
            style = (p.style.name or "").lower() if p.style else ""
            if "heading" in style:
                parts.append(f"\n## {text}\n")
            else:
                parts.append(text)
        for table in doc.tables:
            rows_txt: list[str] = []
            for row in table.rows:
                cells = [((c.text or "").strip()) for c in row.cells]
                rows_txt.append("| " + " | ".join(cells) + " |")
            if rows_txt:
                parts.append("\n[表格]\n" + "\n".join(rows_txt))
        return "\n".join(parts).strip()

    if suffix == ".pptx":
        prs = Presentation(str(path))
        lines: list[str] = []
        for slide in prs.slides:
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text:
                    lines.append(shape.text)
        return "\n".join(lines)

    if suffix == ".csv":
        lines: list[str] = []
        with path.open("r", encoding="utf-8", errors="ignore") as f:
            reader = csv.reader(f)
            for row in reader:
                lines.append(", ".join(row))
        return "\n".join(lines)

    if suffix == ".json":
        with path.open("r", encoding="utf-8", errors="ignore") as f:
            data = json.load(f)
        return json.dumps(data, ensure_ascii=False, indent=2)

    return ""


def discover_files(path_str: str) -> list[Path]:
    path = Path(path_str)
    if path.is_file():
        return [path]
    files: list[Path] = []
    for p in path.rglob("*"):
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS:
            files.append(p)
    return files
