import requests
from bs4 import BeautifulSoup


def parse_url(url: str) -> str:
    """抓取网页内容并提取正文文本"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding

    soup = BeautifulSoup(resp.text, "html.parser")

    # 移除无关标签
    for tag in soup(["script", "style", "nav", "header", "footer", "aside"]):
        tag.decompose()

    # 尝试找 article 或 main 标签
    article = soup.find("article") or soup.find("main")
    target = article if article else soup.body

    if not target:
        return soup.get_text(separator="\n", strip=True)

    parts = []
    for elem in target.find_all(["h1", "h2", "h3", "h4", "p", "li"]):
        text = elem.get_text(strip=True)
        if not text:
            continue
        if elem.name == "h1":
            parts.append(f"# {text}")
        elif elem.name == "h2":
            parts.append(f"## {text}")
        elif elem.name in ("h3", "h4"):
            parts.append(f"### {text}")
        elif elem.name == "li":
            parts.append(f"- {text}")
        else:
            parts.append(text)

    return "\n\n".join(parts)
