from pathlib import Path
import pymupdf
from docx import Document


def load_txt(file_path: Path) -> list[dict]:
    """Extract text from a TXT file."""
    text = file_path.read_text(encoding="utf-8")
    return [{
        "text": text,
        "source": file_path.name,
        "page": None,
        "file_type": "txt"
    }]


def load_pdf(file_path: Path) -> list[dict]:
    """Extract text from every page of a PDF."""
    documents = []
    pdf = pymupdf.open(file_path)
    try:
        for page_number, page in enumerate(pdf, start=1):
            text = page.get_text("text").strip()
            if not text:
                continue
            documents.append({
                "text": text,
                "source": file_path.name,
                "page": page_number,
                "file_type": "pdf"
            })
    finally:
        pdf.close()
    return documents


def load_docx(file_path: Path) -> list[dict]:
    """Extract paragraphs and tables from a DOCX file."""
    document = Document(file_path)
    extracted_text = []

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            extracted_text.append(text)

    for table in document.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells)
            if row_text.strip():
                extracted_text.append(row_text)

    full_text = "\n".join(extracted_text)
    if not full_text.strip():
        return []

    return [{
        "text": full_text,
        "source": file_path.name,
        "page": None,
        "file_type": "docx"
    }]


def load_document(file_path: str) -> list[dict]:
    """Identify the document type and extract its content."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Document not found: {path}")

    if not path.is_file():
        raise ValueError("The provided path is not a file")

    extension = path.suffix.lower()
    if extension == ".txt":
        documents = load_txt(path)
    elif extension == ".pdf":
        documents = load_pdf(path)
    elif extension == ".docx":
        documents = load_docx(path)
    else:
        raise ValueError(f"Unsupported document format: {extension}")

    if not documents:
        raise ValueError(f"No readable text found in {path.name}")

    return documents

