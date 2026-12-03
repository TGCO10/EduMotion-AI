"""
Document extraction for the project knowledge base.

Supports PDF (PyMuPDF), PPTX (python-pptx), DOCX (standard library zip/XML),
plus plain text and Markdown.  Page/slide markers are preserved so retrieval
chunks can carry precise citations.
"""
import re
import zipfile
from pathlib import Path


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


def extract_docx(filepath: str) -> str:
    """Extract paragraphs/tables from a DOCX without an extra dependency."""
    with zipfile.ZipFile(filepath) as archive:
        names = set(archive.namelist())
        if "word/document.xml" not in names:
            raise RuntimeError("This DOCX file has no word/document.xml.")
        xml = archive.read("word/document.xml").decode("utf-8", "replace")

    # Turn paragraph/row boundaries into newlines before stripping tags.
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"</w:tr>", "\n", xml)
    xml = re.sub(r"</w:tc>", " | ", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    text = (
        text.replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&apos;", "'")
    )
    lines = [line.strip(" |\t") for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def extract_text_file(filepath: str) -> str:
    with open(filepath, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


def extract_document(filepath: str) -> str:
    """
    Detect file type and extract text.
    Returns extracted text or raises RuntimeError.
    """
    ext = Path(filepath).suffix.lower()
    if ext == ".pdf":
        return extract_pdf(filepath)
    if ext == ".pptx":
        return extract_pptx(filepath)
    if ext == ".docx":
        return extract_docx(filepath)
    if ext in (".txt", ".md", ".markdown"):
        return extract_text_file(filepath)
    raise RuntimeError(f"Unsupported document format: {ext}")
