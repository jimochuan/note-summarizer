-- ============================================================
-- AI 文档笔记助手 · Supabase 建表脚本
-- 用法：Supabase 控制台 → SQL Editor → 粘贴本文件全部内容 → Run
-- ============================================================

-- 会话表（笔记标题/内容/总结/模板/聊天历史）
create table if not exists public.sessions (
  id text primary key,
  title text default '未命名笔记',
  files jsonb default '[]',
  content text default '',
  summary text default '',
  template text default '📋 标准摘要',
  provider text default 'DeepSeek',
  chat_history jsonb default '[]',
  created_at timestamptz default now(),
  updated_at timestamptz default now()
);

-- 知识图谱 · 实体表
create table if not exists public.entities (
  id bigint generated always as identity primary key,
  session_id text,
  name text,
  type text,
  "desc" text,
  source_doc text,
  chunk_idx int
);

-- 知识图谱 · 关系表
create table if not exists public.relations (
  id bigint generated always as identity primary key,
  session_id text,
  from_entity text,
  to_entity text,
  relation text
);

-- 账号表（一人一个账号）
create table if not exists public.users (
  username text primary key,
  password_hash text not null,
  created_at timestamptz default now()
);

-- 迁移：笔记归属用户列（未运行过时执行一次）
alter table public.sessions add column if not exists owner_user text;

-- 本地单用户 + anon key 场景：关闭行级安全（RLS），无需登录鉴权即可读写
alter table public.sessions disable row level security;
alter table public.entities disable row level security;
alter table public.relations disable row level security;
alter table public.users disable row level security;
