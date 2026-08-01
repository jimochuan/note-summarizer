"""GraphRAG-lite：实体提取 + 知识图谱 + 图增强检索"""
import json
import sqlite3
import os
from collections import Counter

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "graph.db")

EXTRACT_PROMPT = """从以下文档内容中提取关键实体和关系。

输出 JSON（只输出 JSON，不要其他内容）：
{{
  "entities": [
    {{"name": "实体名", "type": "类型", "desc": "一句话描述"}}
  ],
  "relations": [
    {{"from": "实体A", "to": "实体B", "relation": "关系描述"}}
  ]
}}

类型从以下选择：人物/组织/技术/概念/事件/地点/时间/其他

文档内容：
{content}"""


def _conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _conn() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS entities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT, name TEXT, type TEXT, desc TEXT,
            source_doc TEXT, chunk_idx INTEGER
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS relations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT, from_entity TEXT, to_entity TEXT,
            relation TEXT
        )""")
        db.commit()


def extract(session_id: str, content: str, provider: str = "DeepSeek", api_key: str = ""):
    """用 LLM 从文档提取实体和关系，存入图数据库"""
    from openai import OpenAI
    import config as cfg
    key = api_key or cfg.API_KEY
    if not key:
        return [], []
    pc = cfg.PROVIDERS.get(provider, cfg.PROVIDERS["DeepSeek"])
    if "127.0.0.1" in pc["base_url"] or "localhost" in pc["base_url"]:
        # 本地 Ollama：禁用系统代理，避免 httpx 把本地请求路由到代理导致 404
        import httpx
        client = OpenAI(api_key=key, base_url=pc["base_url"],
                        http_client=httpx.Client(trust_env=False))
    else:
        client = OpenAI(api_key=key, base_url=pc["base_url"])

    # 分块提取
    chunks = [content[i:i+25000] for i in range(0, len(content), 25000)]
    all_entities, all_relations = [], []

    for ci, chunk in enumerate(chunks[:3]):  # 最多 3 块
        try:
            resp = client.chat.completions.create(
                model=pc["model"],
                messages=[{"role": "user", "content": EXTRACT_PROMPT.format(content=chunk)}],
                temperature=0.1, max_tokens=4096,
            )
            raw = resp.choices[0].message.content
            # 提取 JSON：移除 markdown 代码块标记
            if "```" in raw:
                raw = raw.split("```")[1]  # 取第一个代码块
                if raw.startswith("json"):
                    raw = raw[4:]
            raw = raw.strip()
            data = json.loads(raw)
            for e in data.get("entities", []):
                e["chunk_idx"] = ci
                all_entities.append(e)
            for r in data.get("relations", []):
                all_relations.append(r)
        except Exception:
            continue

    # 去重
    seen = set()
    unique_entities = []
    for e in all_entities:
        if e["name"] not in seen:
            seen.add(e["name"])
            unique_entities.append(e)

    # 存库（本地 graph.db 保证可用）
    with _conn() as db:
        db.execute("DELETE FROM entities WHERE session_id=?", (session_id,))
        for e in unique_entities:
            db.execute(
                "INSERT INTO entities (session_id,name,type,desc,source_doc,chunk_idx) VALUES (?,?,?,?,?,?)",
                (session_id, e["name"], e.get("type","概念"), e.get("desc",""), "", e.get("chunk_idx",0))
            )
        db.execute("DELETE FROM relations WHERE session_id=?", (session_id,))
        for r in all_relations:
            db.execute(
                "INSERT INTO relations (session_id,from_entity,to_entity,relation) VALUES (?,?,?,?)",
                (session_id, r["from"], r["to"], r["relation"])
            )
        db.commit()

    # 同步到 Supabase（best-effort，云不可用静默忽略）
    try:
        import supabase_store
        if supabase_store.is_configured():
            supabase_store.save_graph(session_id, unique_entities, all_relations)
    except Exception:
        pass

    return unique_entities, all_relations


def query(session_id: str) -> dict:
    """查询某会话的知识图谱（实体 + 关系）。云为主，云端没有则读本地"""
    try:
        import supabase_store
        if supabase_store.is_configured():
            g = supabase_store.get_graph(session_id)
            if g.get("entities"):
                return g
    except Exception:
        pass
    with _conn() as db:
        ents = [dict(r) for r in db.execute(
            "SELECT name, type, desc FROM entities WHERE session_id=? ORDER BY type", (session_id,)
        ).fetchall()]
        rels = [dict(r) for r in db.execute(
            "SELECT from_entity, to_entity, relation FROM relations WHERE session_id=?", (session_id,)
        ).fetchall()]
    return {"entities": ents, "relations": rels}


def list_sessions() -> list:
    with _conn() as db:
        rows = db.execute(
            "SELECT DISTINCT session_id, COUNT(*) as cnt FROM entities GROUP BY session_id ORDER BY cnt DESC LIMIT 20"
        ).fetchall()
        return [dict(r) for r in rows]


# 首次导入自动初始化
init()
