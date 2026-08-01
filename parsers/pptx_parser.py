from pptx import Presentation


def parse_pptx(file_path: str) -> str:
    """解析 PPT，提取每页幻灯片的文本内容"""
    prs = Presentation(file_path)
    parts = []

    for i, slide in enumerate(prs.slides, 1):
        slide_texts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    text = para.text.strip()
                    if text:
                        slide_texts.append(text)
            # 提取表格
            if shape.has_table:
                table = shape.table
                for row in table.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    slide_texts.append(" | ".join(cells))

        if slide_texts:
            parts.append(f"## 幻灯片 {i}\n\n" + "\n".join(slide_texts))

    return "\n\n".join(parts)
