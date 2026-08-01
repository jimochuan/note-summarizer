from PyPDF2 import PdfReader


def parse_pdf(file_path: str) -> str:
    """解析 PDF，优先用 pymupdf（更好兼容性），fallback PyPDF2"""
    # 优先：pymupdf (fitz)
    try:
        import fitz
        doc = fitz.open(file_path)
        parts = []
        for i, page in enumerate(doc, 1):
            text = page.get_text("text")
            if text and text.strip():
                parts.append(f"## 第 {i} 页\n\n{text.strip()}")
        doc.close()
        if parts:
            return "\n\n".join(parts)
    except Exception:
        pass

    # Fallback: PyPDF2
    reader = PdfReader(file_path)
    parts = []
    for i, page in enumerate(reader.pages, 1):
        text = page.extract_text()
        if text and text.strip():
            parts.append(f"## 第 {i} 页\n\n{text.strip()}")
    return "\n\n".join(parts)
