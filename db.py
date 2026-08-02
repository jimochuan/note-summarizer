"""AI 文档笔记助手 — 持久化层（Supabase 云为主 + SQLite 本地兜底）"""
import sqlite3
import json
import os
from datetime import datetime
import supabase_store

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notes.db")


def _conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init():
    """建表（幂等）+ 迁移"""
    with _conn() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            title TEXT DEFAULT '未命名笔记',
            files TEXT DEFAULT '[]',
            content TEXT DEFAULT '',
            summary TEXT DEFAULT '',
            template TEXT DEFAULT '📋 标准摘要',
            provider TEXT DEFAULT 'DeepSeek',
            chat_history TEXT DEFAULT '[]',
            created_at TEXT DEFAULT '',
            updated_at TEXT DEFAULT ''
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            created_at TEXT DEFAULT ''
        )""")
        # 迁移：owner_user（归属用户）列，旧库补上
        try:
            db.execute("ALTER TABLE sessions ADD COLUMN owner_user TEXT DEFAULT ''")
        except Exception:
            pass  # 列已存在
        db.commit()


def _local_save(sid: str, **kwargs):
    kwargs["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if "created_at" not in kwargs or not kwargs["created_at"]:
        kwargs["created_at"] = kwargs["updated_at"]
    with _conn() as db:
        cur = db.execute("SELECT id FROM sessions WHERE id=?", (sid,))
        if cur.fetchone():
            sets = ", ".join(f"{k}=?" for k in kwargs)
            db.execute(f"UPDATE sessions SET {sets} WHERE id=?", (*kwargs.values(), sid))
        else:
            kwargs["id"] = sid
            cols = ", ".join(kwargs.keys())
            ph = ", ".join("?" * len(kwargs))
            db.execute(f"INSERT INTO sessions ({cols}) VALUES ({ph})", tuple(kwargs.values()))
        db.commit()


def save(sid: str, **kwargs):
    """保存/更新会话。云为主：Supabase 可用则写云，否则写本地 SQLite"""
    if supabase_store.is_configured():
        try:
            supabase_store.save_session(sid, **kwargs)
            return
        except Exception:
            pass  # 云不可用，退回本地
    _local_save(sid, **kwargs)


def get(sid: str) -> dict:
    """获取单条会话。云为主：云端有则用云端，否则读本地"""
    if supabase_store.is_configured():
        try:
            row = supabase_store.get_session(sid)
            if row:
                return row
        except Exception:
            pass
    with _conn() as db:
        row = db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        return dict(row) if row else None


def list_all(owner_user: str = None, limit: int = 50) -> list:
    """列出会话。owner_user 非空 → 只看该用户；None → 全部（管理员）。云为主，失败退回本地"""
    if supabase_store.is_configured():
        try:
            rows = supabase_store.list_sessions(owner_user, limit)
            if rows:
                return rows
        except Exception:
            pass
    with _conn() as db:
        if owner_user:
            rows = db.execute(
                "SELECT id, title, template, provider, created_at, updated_at FROM sessions "
                "WHERE owner_user=? ORDER BY updated_at DESC LIMIT ?",
                (owner_user, limit)
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT id, title, template, provider, created_at, updated_at FROM sessions "
                "ORDER BY updated_at DESC LIMIT ?",
                (limit,)
            ).fetchall()
        return [dict(r) for r in rows]


def delete(sid: str):
    """删除会话。云为主，失败退回本地"""
    if supabase_store.is_configured():
        try:
            supabase_store.delete_session(sid)
            return
        except Exception:
            pass
    with _conn() as db:
        db.execute("DELETE FROM sessions WHERE id=?", (sid,))
        db.commit()


def create_user(username: str, password_hash: str):
    """创建账号。云为主，失败退回本地"""
    if supabase_store.is_configured():
        try:
            supabase_store.create_user(username, password_hash)
            return
        except Exception:
            pass
    with _conn() as db:
        db.execute(
            "INSERT OR REPLACE INTO users (username, password_hash, created_at) VALUES (?,?,?)",
            (username, password_hash, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        )
        db.commit()


def get_user(username: str) -> dict or None:
    """按用户名查账号（含 password_hash）。云为主，失败退回本地"""
    if supabase_store.is_configured():
        try:
            row = supabase_store.get_user(username)
            if row:
                return row
        except Exception:
            pass
    with _conn() as db:
        row = db.execute(
            "SELECT username, password_hash FROM users WHERE username=?", (username,)
        ).fetchone()
        return dict(row) if row else None


def update_password(username: str, password_hash: str):
    """重置用户密码。云为主，失败退回本地"""
    if supabase_store.is_configured():
        try:
            supabase_store.update_password(username, password_hash)
            return
        except Exception:
            pass
    with _conn() as db:
        db.execute("UPDATE users SET password_hash=? WHERE username=?",
                   (password_hash, username))
        db.commit()


# 首次导入自动初始化
init()
