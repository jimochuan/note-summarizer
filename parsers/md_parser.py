"""Markdown 文件解析器"""
import re

def parse_md(file_path: str) -> str:
    """读取 Markdown 文件，保留结构"""
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read()
