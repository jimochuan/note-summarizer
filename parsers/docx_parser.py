from docx import Document


def parse_docx(file_path: str) -> str:
    """解析 Word 文档，提取所有文本内容"""
    doc = Document(file_path)
    parts = []

    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        # 保留标题层级
        if para.style.name.startswith("Heading"):
            level = para.style.name.replace("Heading ", "")
            prefix = "#" * int(level) if level.isdigit() else "##"
            parts.append(f"{prefix} {text}")
        else:
            parts.append(text)

    # 提取表格内容
    for i, table in enumerate(doc.tables, 1):
        parts.append(f"\n**表格 {i}:**")
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            parts.append(" | ".join(cells))

    return "\n\n".join(parts)
