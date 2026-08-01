"""文档解析器 — v4 增强版：pymupdf PDF + Markdown + .doc（Win32COM）"""
from .docx_parser import parse_docx
from .doc_parser import parse_doc
from .pptx_parser import parse_pptx
from .pdf_parser import parse_pdf
from .url_parser import parse_url
from .md_parser import parse_md

__all__ = ["parse_docx", "parse_doc", "parse_pptx", "parse_pdf", "parse_url", "parse_md"]
