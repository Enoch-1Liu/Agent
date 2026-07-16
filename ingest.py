from pathlib import Path
import json
import re

from pypdf import PdfReader
from pptx import Presentation
from docx import Document
import pandas as pd


DOCS_DIR = Path("docs")
INDEX_DIR = Path("index")
INDEX_DIR.mkdir(exist_ok=True)

SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".pptx",
    ".docx",
    ".txt",
    ".md",
    ".xlsx",
}


def clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def read_pdf(path: Path) -> str:
    reader = PdfReader(str(path))
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        pages.append(f"\n[Page {i}]\n{text}")
    return clean_text("\n".join(pages))


def read_pptx(path: Path) -> str:
    prs = Presentation(str(path))
    slides = []
    for i, slide in enumerate(prs.slides, start=1):
        parts = []
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text:
                parts.append(shape.text)
        slides.append(f"\n[Slide {i}]\n" + "\n".join(parts))
    return clean_text("\n".join(slides))


def read_docx(path: Path) -> str:
    doc = Document(str(path))
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    return clean_text("\n".join(paragraphs))


def read_xlsx(path: Path) -> str:
    workbook_text = []
    xls = pd.ExcelFile(path, engine="openpyxl")
    for sheet in xls.sheet_names:
        df = pd.read_excel(path, sheet_name=sheet, engine="openpyxl", dtype=str)
        df = df.fillna("")
        sample = df.head(200).to_csv(index=False)
        workbook_text.append(f"\n[Sheet: {sheet}]\n{sample}")
    return clean_text("\n".join(workbook_text))


def read_text(path: Path) -> str:
    return clean_text(path.read_text(encoding="utf-8", errors="ignore"))


def read_file(path: Path) -> str:
    ext = path.suffix.lower()

    if ext == ".pdf":
        return read_pdf(path)
    if ext == ".pptx":
        return read_pptx(path)
    if ext == ".docx":
        return read_docx(path)
    if ext == ".xlsx":
        return read_xlsx(path)
    if ext in {".txt", ".md"}:
        return read_text(path)

    raise ValueError(f"Unsupported file type: {path}")


def chunk_text(text: str, chunk_size: int = 1200, overlap: int = 200) -> list[str]:
    words = text.split()
    chunks = []

    start = 0
    while start < len(words):
        end = start + chunk_size
        chunk = " ".join(words[start:end])
        chunks.append(chunk)
        start = max(end - overlap, end)

    return chunks


def build_corpus() -> list[dict]:
    records = []

    for path in DOCS_DIR.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue

        print(f"Reading {path}")
        text = read_file(path)
        chunks = chunk_text(text)

        for idx, chunk in enumerate(chunks):
            records.append({
                "chunk_id": f"{path.name}::chunk_{idx:04d}",
                "source_file": path.name,
                "chunk_index": idx,
                "text": chunk,
            })

    return records


if __name__ == "__main__":
    corpus = build_corpus()

    output_path = INDEX_DIR / "corpus.jsonl"
    with output_path.open("w", encoding="utf-8") as f:
        for record in corpus:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    print(f"Wrote {len(corpus)} chunks to {output_path}")