"""
Document extraction: PDF (via PyMuPDF) and PPTX (via python-pptx).
Returns combined text suitable for AI context injection.
"""
import os
from pathlib import Path
from typing import Optional


def extract_pdf(filepath: str) -> str:
    """Extract text from a PDF file using PyMuPDF (fitz)."""
    try:
        import fitz  # PyMuPDF
    except ImportError:
        raise RuntimeError("PyMuPDF not installed. Run: pip install pymupdf")

    doc = fitz.open(filepath)
    pages = []
    for i, page in enumerate(doc):
        text = page.get_text("text")
        if text.strip():
            pages.append(f"[Page {i+1}]\n{text.strip()}")
    doc.close()
    return "\n\n".join(pages)


def extract_pptx(filepath: str) -> str:
    """Extract text from a PPTX file using python-pptx."""
    try:
        from pptx import Presentation
    except ImportError:
        raise RuntimeError("python-pptx not installed. Run: pip install python-pptx")

    prs = Presentation(filepath)
    slides = []
    for i, slide in enumerate(prs.slides):
        texts = []
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                texts.append(shape.text.strip())
        if texts:
            slides.append(f"[Slide {i+1}]\n" + "\n".join(texts))
    return "\n\n".join(slides)


def extract_document(filepath: str) -> str:
    """
    Detect file type and extract text.
    Returns extracted text or raises RuntimeError.
    """
    ext = Path(filepath).suffix.lower()
    if ext == ".pdf":
        return extract_pdf(filepath)
    elif ext == ".pptx":
        return extract_pptx(filepath)
    else:
        raise RuntimeError(f"Unsupported document format: {ext}")
