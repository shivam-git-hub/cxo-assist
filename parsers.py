from pathlib import Path


def parse_file(filepath: str) -> str:
    """Parse a document file to plain text. Supports PDF, DOCX, PPTX."""
    path = Path(filepath)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _parse_pdf(filepath)
    elif suffix in (".docx", ".doc"):
        return _parse_docx(filepath)
    elif suffix in (".pptx", ".ppt"):
        return _parse_pptx(filepath)
    else:
        raise ValueError(f"Unsupported file type: {suffix}")


def _parse_pdf(filepath: str) -> str:
    import fitz  # PyMuPDF
    doc = fitz.open(filepath)
    return "\n".join(page.get_text() for page in doc)


def _parse_docx(filepath: str) -> str:
    from docx import Document
    doc = Document(filepath)
    return "\n".join(p.text for p in doc.paragraphs if p.text.strip())


def _parse_pptx(filepath: str) -> str:
    from pptx import Presentation
    prs = Presentation(filepath)
    texts = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                texts.append(shape.text)
    return "\n".join(texts)
