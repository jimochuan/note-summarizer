"""Supabase 云存储层 — 直接走 PostgREST REST API（零新依赖）

提供与 db.py 同名的会话函数 + 知识图谱函数。
云为主、本地兜底的调用方在 db.py / graphrag.py 中实现。
"""
import json
import httpx
import config

_TIMEOUT = 8.0


def is_configured() -> bool:
    """URL 和 anon key 都配置了才算可用"""
    return bool(config.SUPABASE_URL and config.SUPABASE_ANON_KEY)


def _base() -> str:
    return f"{config.SUPABASE_URL.rstrip('/')}/rest/v1"


def _req(method: str, path: str, json=None, prefer=None):
    """PostgREST 请求。返回 (status_code, json)。异常由调用方捕获兜底。

    注意：保持默认 trust_env=True，让 httpx 走系统代理访问外网 Supabase
    （与本地 Ollama 相反，那里必须禁用代理）。
    """
    headers = {
        "apikey": config.SUPABASE_ANON_KEY,
        "Authorization": f"Bearer {config.SUPABASE_ANON_KEY}",
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer
    resp = httpx.request(method, _base() + path, json=json,
                         headers=headers, timeout=_TIMEOUT)
    if resp.status_code >= 400:
        raise RuntimeError(f"Supabase {method} {path} -> {resp.status_code}: {resp.text[:200]}")
    try:
        return resp.status_code, resp.json()
    except Exception:
        return resp.status_code, None


# ====================================================================
# 会话
# ====================================================================
def save_session(sid: str, **kwargs):
    """upsert 会话：存在则更新，不存在则插入。created_at/updated_at 交给数据库管理"""
    payload = {"id": sid}
    for k, v in kwargs.items():
        if k in ("created_at", "updated_at"):
            continue  # Postgres 用 now() 管理，避免字符串与 timestamptz 冲突
        payload[k] = v
    _req("POST", "/sessions", json=payload,
         prefer="resolution=merge-duplicates,return=minimal")


def get_session(sid: str) -> dict or None:
    """按 id 取会话；jsonb 字段转回 JSON 字符串，与 SQLite 返回格式一致"""
    status, rows = _req("GET",
                        f"/sessions?id=eq.{sid}&select=*")
    if not rows:
        return None
    row = rows[0]
    # jsonb 字段在 REST 返回里已是 list/dict，统一转成字符串，兼容 app.py 的 json.loads
    for f in ("chat_history", "files"):
        if isinstance(row.get(f), (list, dict)):
            row[f] = json.dumps(row[f], ensure_ascii=False)
    return row


def list_sessions(owner_user: str = None, limit: int = 30) -> list:
    """列会话。owner_user 非空 → 只看该用户的笔记；None → 全部（管理员）"""
    filt = f"&owner_user=eq.{owner_user}" if owner_user else ""
    status, rows = _req(
        "GET", f"/sessions?select=*&order=updated_at.desc,created_at.desc&limit={limit}{filt}")
    return rows or []


# ====================================================================
# 账号
# ====================================================================
def create_user(username: str, password_hash: str):
    """创建账号。用户名已存在会抛异常（由调用方处理）"""
    _req("POST", "/users", json={"username": username, "password_hash": password_hash},
         prefer="resolution=merge-duplicates,return=minimal")


def get_user(username: str) -> dict or None:
    """按用户名查账号，不存在返回 None"""
    status, rows = _req("GET", f"/users?username=eq.{username}&select=username,password_hash")
    return rows[0] if rows else None


def update_password(username: str, password_hash: str):
    """重置用户密码"""
    _req("PATCH", f"/users?username=eq.{username}",
         json={"password_hash": password_hash}, prefer="return=minimal")


def delete_session(sid: str):
    _req("DELETE", f"/sessions?id=eq.{sid}")


# ====================================================================
# 知识图谱
# ====================================================================
def save_graph(session_id: str, entities: list, relations: list):
    """覆盖式写入图谱：先删该会话旧数据，再批量插入"""
    if entities:
        _req("DELETE", f"/entities?session_id=eq.{session_id}",
             prefer="return=minimal")
        rows = [{
            "session_id": session_id,
            "name": e.get("name", ""),
            "type": e.get("type", "概念"),
            "desc": e.get("desc", ""),
            "source_doc": e.get("source_doc", ""),
            "chunk_idx": e.get("chunk_idx", 0),
        } for e in entities]
        _req("POST", "/entities", json=rows, prefer="return=minimal")
    if relations:
        _req("DELETE", f"/relations?session_id=eq.{session_id}",
             prefer="return=minimal")
        rows = [{
            "session_id": session_id,
            "from_entity": r.get("from", r.get("from_entity", "")),
            "to_entity": r.get("to", r.get("to_entity", "")),
            "relation": r.get("relation", ""),
        } for r in relations]
        _req("POST", "/relations", json=rows, prefer="return=minimal")


def get_graph(session_id: str) -> dict:
    status, ents = _req(
        "GET", f"/entities?session_id=eq.{session_id}&select=name,type,desc&order=type")
    status2, rels = _req(
        "GET", f"/relations?session_id=eq.{session_id}&select=from_entity,to_entity,relation")
    return {"entities": ents or [], "relations": rels or []}
