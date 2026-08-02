"""AI 文档笔记助手 v3 — 多文件 · 流式 · 模板 · 对话 · 持久化 · 引用 · 知识图谱"""
import os
# 绕过系统代理访问本地服务：Gradio 内部的 httpx/SSE（生成器进度流）若走代理会挂起
os.environ.setdefault("NO_PROXY", "127.0.0.1,localhost,localhost.*")
os.environ.setdefault("no_proxy", "127.0.0.1,localhost,localhost.*")
import json
import uuid
import time
import tempfile
import threading
import gradio as gr
from datetime import datetime
from parsers import parse_docx, parse_doc, parse_pptx, parse_pdf, parse_url, parse_md
from summarizer import TEMPLATES, summarize, _split_chunks, chat_answer, suggest_questions
import db
import graphrag
import config
import auth

# ====================================================================
# 移动端优化 CSS（≤768px 时生效）
# ====================================================================
_MOBILE_CSS = """
@media (max-width: 768px) {
  .gradio-container { max-width: 100% !important; padding: 4px 8px !important; }
  /* 历史侧边栏：手机屏上变为顶部通栏、可滚动 */
  .sidebar-parent { position: static !important; width: 100% !important; }
  .sidebar { position: static !important; width: 100% !important; max-height: 38vh !important; overflow-y: auto !important; transform: none !important; }
  /* 输入区两列改纵向堆叠 */
  #input_row { flex-direction: column !important; }
  /* 设置行三个控件整行铺开 */
  #settings_row > * { flex: 1 1 100% !important; }
  /* 大点击区，方便手指操作 */
  button { min-height: 44px !important; }
  /* 输入字号 16px，防止 iOS 聚焦自动缩放 */
  input, textarea { font-size: 16px !important; }
}
/* 登录/注册弹窗（全屏遮罩 + 居中卡片） */
#auth-backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.55); z-index: 9000; }
#auth-panel { position: fixed; left: 50%; top: 50%; transform: translate(-50%, -50%); width: min(92vw, 430px); max-height: 85vh; overflow-y: auto; background: var(--body-background-fill, #fff); border-radius: 12px; padding: 18px; z-index: 9001; box-shadow: 0 12px 40px rgba(0,0,0,.35); }
"""

# ====================================================================
# 文档解析
# ====================================================================
_EXTS = {".doc": parse_doc, ".docx": parse_docx, ".pptx": parse_pptx, ".pdf": parse_pdf, ".txt": lambda p: open(p, encoding="utf-8").read(), ".md": parse_md}

def _parse_one(fp) -> str:
    ext = os.path.splitext(fp.name if hasattr(fp, "name") else fp)[1].lower()
    parser = _EXTS.get(ext)
    if not parser:
        return f"❌ 不支持: {ext}"
    try:
        return parser(fp.name if hasattr(fp, "name") else fp)
    except Exception as e:
        return f"❌ 解析失败: {e}"

def extract_files(files) -> tuple[str, list]:
    """解析多文件，返回 (合并内容, 文件信息列表)"""
    if not files:
        return "", []
    items, metas = [], []
    for f in (files if isinstance(files, list) else [files]):
        txt = _parse_one(f)
        fname = f.name if hasattr(f, "name") else str(f)
        if txt and not txt.startswith("❌"):
            items.append(f"### 📄 {os.path.basename(fname)}\n\n{txt}")
            metas.append({"name": os.path.basename(fname), "chars": len(txt)})
    return "\n\n---\n\n".join(items), metas

def fetch_url(url: str) -> str:
    if not url or not url.strip():
        return ""
    try:
        return parse_url(url.strip())
    except Exception as e:
        return f"❌ 网页抓取失败: {e}"

# ====================================================================
# 主处理流程（流式生成器）
# ====================================================================
def _summarize_chunk(i, chunk, provider, api_key, template):
    """单块总结（供并行线程池调用），返回 (i, 结果, 错误)"""
    try:
        return i, summarize(chunk, provider, api_key, template), None
    except Exception as e:
        return i, None, str(e)


def process_stream(files, url, text, provider, api_key, template, sid_state, current_user):
    """解析 → 分块总结（并行 + 进度）→ 知识图谱（后台）。游客可直用但不保存。生成器逐步返回进度"""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    current_user = (current_user or "").strip()
    logged_in = bool(current_user)
    sid = sid_state if sid_state else datetime.now().strftime("%Y%m%d_%H%M%S")
    provider = provider or "智谱 GLM"
    template = template or "📋 标准摘要"

    # --- 解析 ---
    file_content, metas = extract_files(files)
    parts = []
    if file_content:
        parts.append(f"📄 文件 ({len(metas)} 个):\n{file_content}")
    if url and url.strip():
        uc = fetch_url(url)
        if uc and not uc.startswith("❌"):
            parts.append(f"🌐 网页:\n{uc}")
            metas.append({"name": f"URL: {url[:60]}", "chars": len(uc)})
    if text and text.strip():
        parts.append(f"📝 文本:\n{text.strip()}")
        metas.append({"name": "粘贴文本", "chars": len(text.strip())})
    if not parts:
        yield "⚠️ 请提供输入", "", "", "", sid
        return
    raw = "\n\n---\n\n".join(parts)
    title = metas[0]["name"][:50] if metas else "未命名笔记"
    total_chars = len(raw)
    chunks = _split_chunks(raw, 8000)
    total = len(chunks)

    # --- 总结：单块直接总结；多块并行并在生成器内逐个上报进度 ---
    yield f"⏳ 开始总结…（共 {total} 块）", raw, "⏳ 生成中…", "", sid

    summary = None
    if total == 1:
        try:
            summary = summarize(chunks[0], provider, api_key, template)
        except Exception as e:
            yield f"❌ 总结失败: {e}", raw, "", "", sid
            return
    else:
        partials, errors = {}, []
        done = 0
        with ThreadPoolExecutor(max_workers=min(3, total)) as ex:
            futures = [ex.submit(_summarize_chunk, i, c, provider, api_key, template)
                       for i, c in enumerate(chunks, 1)]
            for f in as_completed(futures):
                i, s, err = f.result()
                if err:
                    errors.append(f"第{i}块: {err}")
                else:
                    partials[i] = s
                done += 1
                yield f"⏳ 正在总结 第 {done}/{total} 块…", raw, "⏳ 生成中…", "", sid

        if not partials:
            yield f"❌ 总结失败: {'; '.join(errors)}", raw, "", "", sid
            return

        parts_out = [f"## 第 {i} 部分\n{partials[i]}" for i in sorted(partials)]
        if errors:
            parts_out.append(
                "\n\n## ⚠️ 失败的分块\n" + "\n".join(errors)
                + "\n（以上分块未能完成总结，合并时请忽略缺失内容并保持整体结构完整。）"
            )
        yield f"⏳ 正在合并总结…（{len(partials)}/{total} 块成功）", raw, "⏳ 生成中…", "", sid
        try:
            summary = summarize("\n\n---\n\n".join(parts_out), provider, api_key, template)
        except Exception as e:
            yield f"❌ 合并总结失败: {e}", raw, "", "", sid
            return

    # --- 持久化（游客不保存；登录后存到本人账号） ---
    if logged_in:
        try:
            db.save(sid, title=title, files=json.dumps(metas, ensure_ascii=False),
                    content=raw[:50000], summary=summary, template=template,
                    provider=provider, chat_history="[]", owner_user=current_user)
        except Exception:
            pass
        # 后台异步跑知识图谱（不阻塞返回）
        t = threading.Thread(target=lambda: graphrag.extract(sid, raw, provider, api_key))
        t.daemon = True; t.start()

    # 同步生成建议问题（LLM 调用，约 2-3s），失败回退提示不阻断总结
    try:
        qs = suggest_questions(raw, provider, api_key)
        suggested = "".join(f"\n💡 {q}" for q in qs) if qs else ""
    except Exception as e:
        suggested = f"\n⚠️ 建议问题生成失败：{e}"
    if not suggested:
        suggested = "\n⚠️ 建议问题生成失败：未返回有效问题"

    graph_msg = "_🧠 知识图谱后台生成中…_" if logged_in else "_🧠 游客模式下不生成知识图谱_"
    save_hint = "" if logged_in else "\n\n_🔒 游客模式：笔记不会保存，刷新后消失。点上方「登录/注册」登录后可保存到你的账号。_"
    yield (f"✅ 完成！({total_chars} 字符 → 总结)", raw, summary,
           f"📌 你可以接着问这些问题：{suggested}\n\n{graph_msg}{save_hint}", sid)


def regen_summary(raw, provider, api_key, template, sid, current_user):
    """换模板重新生成：基于已加载原文 + 当前模板重跑总结与建议问题，覆盖落库"""
    if not raw or not raw.strip():
        return "⚠️ 请先上传文档并生成总结，才能换模板重新生成。", "等待输入...", "", sid
    try:
        summary = summarize(raw, provider or "智谱 GLM", api_key, template or "📋 标准摘要")
    except Exception as e:
        return f"❌ 重新生成失败: {e}", "", "", sid
    # 同步生成建议问题，失败回退提示
    try:
        qs = suggest_questions(raw, provider or "智谱 GLM", api_key)
        suggested = "".join(f"\n💡 {q}" for q in qs) if qs else ""
    except Exception as e:
        suggested = f"\n⚠️ 建议问题生成失败：{e}"
    if not suggested:
        suggested = "\n⚠️ 建议问题生成失败：未返回有效问题"
    suggested_out_txt = f"📌 你可以接着问这些问题：{suggested}\n\n_🧠 知识图谱后台生成中…_"
    # 覆盖落库 template + summary（仅登录用户；不新建会话）
    if sid and (current_user or "").strip():
        try:
            db.save(sid, template=template or "📋 标准摘要", summary=summary)
        except Exception:
            pass
    return f"✅ 已按「{template or '📋 标准摘要'}」重新生成！", summary, suggested_out_txt, sid


# ====================================================================
# 对话
# ====================================================================
def chat_fn(message, chat_hist, ctx, sid, current_user):
    if not ctx:
        return "", chat_hist + [{"role": "assistant", "content": "请先在「输入」区上传文档并生成总结。"}]
    if not message.strip():
        return "", chat_hist
    provider = getattr(chat_fn, "_provider", "智谱 GLM")
    api_key = getattr(chat_fn, "_api_key", "")
    answer = chat_answer(message, ctx, provider, api_key)
    chat_hist.append({"role": "user", "content": message})
    chat_hist.append({"role": "assistant", "content": answer})
    # 对话历史落库（仅登录用户；游客不保存）
    if sid and (current_user or "").strip():
        try:
            db.save(sid, chat_history=json.dumps(chat_hist, ensure_ascii=False))
        except Exception:
            pass
    return "", chat_hist

def set_chat_ctx(provider, api_key):
    chat_fn._provider = provider
    chat_fn._api_key = api_key

# ====================================================================
# 导出
# ====================================================================
def can_access(sess, current_user, is_admin):
    """数据访问校验：管理员或笔记归属当前用户"""
    if is_admin:
        return True
    return bool(sess and current_user and sess.get("owner_user") == current_user)


def show_graph(sid, current_user="", is_admin=False):
    """展示知识图谱（实体表格 + 关系列表）"""
    if not sid:
        return "### 🧠 知识图谱\n\n*请先生成文档总结*"
    if not can_access(db.get(sid), current_user, is_admin):
        return "### 🔒 无权访问该知识图谱"
    g = graphrag.query(sid)
    ents = g.get("entities", [])
    rels = g.get("relations", [])
    if not ents:
        return "### 🧠 知识图谱\n\n*暂无实体数据，生成总结后自动提取*"

    md = f"### 🧠 知识图谱 — 共 {len(ents)} 个实体，{len(rels)} 条关系\n\n"
    # 按类型分组
    by_type = {}
    for e in ents:
        t = e.get("type", "概念")
        by_type.setdefault(t, []).append(e)
    for t, items in sorted(by_type.items()):
        md += f"**{t}** ({len(items)}): "
        md += ", ".join(f"`{e['name']}`" for e in items[:12])
        if len(items) > 12:
            md += f" ...等 {len(items)} 个"
        md += "\n\n"
    if rels:
        md += "**实体关系:**\n"
        for r in rels[:15]:
            md += f"- `{r['from_entity']}` → `{r['to_entity']}`: {r['relation']}\n"
    return md

def export_md(summary):
    if not summary:
        return None
    tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False, encoding="utf-8")
    tmp.write(summary)
    tmp.close()
    return tmp.name

# ====================================================================
# 会话历史（侧边栏）
# ====================================================================
def _fmt_time(ts: str) -> str:
    """时间展示：兼容 ISO(T) 与本地(空格)两种格式，输出 MM-DD HH:MM"""
    if not ts:
        return ""
    t = ts.replace("T", " ")
    return t[:16] if len(t) >= 16 else t

def load_sessions(current_user="", is_admin=False):
    """返回纯标题列表样本：[[标题+时间, sid(隐藏)], ...]。未登录→空；admin→全部；否则只看自己的"""
    if not (current_user or "").strip() and not is_admin:
        return []
    rows = db.list_all(None if is_admin else current_user.strip(), 30)
    samples = []
    for r in rows:
        ts = _fmt_time(r.get("created_at") or "")
        label = r.get("title") or "未命名笔记"
        if ts:
            label = f"{label} · {ts[5:]}"  # 去掉年份前缀：MM-DD HH:MM
        samples.append([label, r["id"]])
    return samples

def load_session(sid):
    s = db.get(sid)
    if not s:
        return "", "", "", "", ""
    chat_hist = []
    try:
        raw_history = json.loads(s.get("chat_history", "[]"))
        for item in raw_history:
            chat_hist.append({"role": item.get("role", "user"), "content": item.get("content", "")})
    except Exception:
        pass
    return (s.get("content", ""), s.get("summary", ""), s.get("template", "📋 标准摘要"),
            s.get("provider", "智谱 GLM"), chat_hist, s["id"])

def delete_session(sid, current_user="", is_admin=False):
    try:
        db.delete(sid)
    except Exception:
        pass
    return load_sessions(current_user, is_admin)

# ====================================================================
# UI
# ====================================================================
_GRADIO_MAJOR = int(getattr(gr, "__version__", "5").split(".")[0])

# 删除 Gradio 自带页脚与设置齿轮的 JS
_FOOTER_JS = """
<script>
  (function(){
    function clean(){
      var f = document.querySelector('footer'); if (f) f.remove();
      var s = document.querySelector('button.settings'); if (s) s.remove();
    }
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', clean);
    } else {
      clean();
    }
    var mo = new MutationObserver(clean);
    mo.observe(document.documentElement, { childList: true, subtree: true });
  })();
</script>
"""

# 兼容 Gradio 5 / 6：theme/css/head 在 5.x 放 Blocks、6.x 放 launch
_BLOCKS_KWARGS = dict(title="AI 文档笔记助手")
_LAUNCH_KWARGS = dict(
    server_name=os.getenv("SERVER_NAME", "127.0.0.1"),
    server_port=int(os.getenv("PORT", "7860")),
    inbrowser=False, share=False,
    show_api=False,
)
if _GRADIO_MAJOR < 6:
    _BLOCKS_KWARGS.update(theme=gr.themes.Soft(), css=_MOBILE_CSS, head=_FOOTER_JS)
else:
    _LAUNCH_KWARGS.update(theme=gr.themes.Soft(), css=_MOBILE_CSS, head=_FOOTER_JS)

with gr.Blocks(**_BLOCKS_KWARGS) as demo:
    # ---- State ----
    sid_state = gr.State("")
    content_state = gr.State("")
    chat_state = gr.State([])
    current_user_state = gr.State("")
    is_admin_state = gr.State(False)

    # ---- Sidebar ----
    with gr.Sidebar():
        gr.Markdown("## 📓 笔记历史")
        # 纯标题列表：点击标题直接加载该笔记；第二列 sid 隐藏用于回调
        history_list = gr.Dataset(
            components=[gr.Textbox(visible=True), gr.Textbox(visible=False)],
            headers=["笔记", "sid"],
            samples=[],
            label="点击标题打开笔记",
        )
        history_status = gr.Markdown("", visible=False)
        with gr.Row():
            del_btn = gr.Button("🗑 删除当前笔记", size="sm", variant="stop")
            refresh_btn = gr.Button("🔄 刷新列表", size="sm")
        rename_btn = gr.Button("✏️ 修改标题", size="sm")
        new_title_input = gr.Textbox(label="新标题", placeholder="输入新标题后点「确认修改」", visible=False)
        confirm_rename_btn = gr.Button("✅ 确认修改", size="sm", visible=False)

    # ---- Main ----
    gr.Markdown("# 📚 AI 文档笔记助手")
    gr.Markdown("多文件上传 + 流式总结 + 多模板 + 对话问答")

    # ---- 登录/注册（可选：游客直接用，登录才保存笔记） ----
    auth_toggle_btn = gr.Button("🔑 登录/注册", size="sm")
    with gr.Row(visible=False) as user_bar:
        user_info = gr.Markdown("")
        logout_btn = gr.Button("🚪 退出", size="sm")

    # ---- 登录/注册弹窗 ----
    auth_backdrop = gr.HTML('<div id="auth-backdrop"></div>', visible=False)
    with gr.Column(visible=False, elem_id="auth-panel") as auth_panel:
        gr.Markdown("### 🔑 账号")
        with gr.Tabs():
            with gr.Tab("登录"):
                login_user = gr.Textbox(label="用户名", placeholder="输入用户名")
                login_pw = gr.Textbox(label="密码", type="password", placeholder="输入密码")
                login_btn = gr.Button("🔑 登录", variant="primary")
            with gr.Tab("注册"):
                reg_user = gr.Textbox(label="用户名", placeholder="2 个字符以上")
                reg_pw = gr.Textbox(label="密码", type="password", placeholder="至少 4 位")
                register_btn = gr.Button("📝 注册")
            with gr.Tab("修改密码"):
                chg_old = gr.Textbox(label="旧密码", type="password")
                chg_new = gr.Textbox(label="新密码", type="password")
                chg_btn = gr.Button("✅ 确认修改")
            with gr.Tab("管理员重置"):
                res_user = gr.Textbox(label="目标用户名")
                res_new = gr.Textbox(label="新密码", type="password")
                res_btn = gr.Button("🛡 重置该用户密码")
        auth_status = gr.Markdown("")
        close_btn = gr.Button("✖ 关闭")

    # 设置行
    with gr.Row(elem_id="settings_row"):
        provider = gr.Dropdown(list(config.PROVIDERS.keys()), value="智谱 GLM", label="AI 模型")
        api_key = gr.Textbox(label="API Key", placeholder="自动读取 .env", type="password")
        template = gr.Dropdown(list(TEMPLATES.keys()), value="📋 标准摘要", label="输出模板")

    # 输入区
    with gr.Row(elem_id="input_row"):
        with gr.Column(scale=1):
            file_input = gr.File(label="📎 上传文档（可多选）",
                                file_types=[".doc", ".docx", ".pptx", ".pdf", ".txt", ".md"],
                                file_count="multiple")
            url_input = gr.Textbox(label="🌐 输入网址", placeholder="https://...")
            text_input = gr.Textbox(label="📝 粘贴文本", lines=6, placeholder="直接粘贴...")
            submit_btn = gr.Button("🚀 开始总结", variant="primary", size="lg")
            regen_btn = gr.Button("🔁 换模板重新生成", size="sm")

        with gr.Column(scale=2):
            with gr.Tab("📝 总结"):
                summary_out = gr.Markdown("等待输入...")
                suggested_out = gr.Markdown("")
                export_btn = gr.Button("💾 导出 Markdown")
                export_file = gr.File(label="下载", visible=True)
            with gr.Tab("💬 追问对话"):
                _chatbot_kwargs = dict(label="基于文档内容提问", height=400)
                if _GRADIO_MAJOR < 6:
                    _chatbot_kwargs["type"] = "messages"  # Gradio 6 移除了该参数
                chatbot = gr.Chatbot(**_chatbot_kwargs)
                chat_input = gr.Textbox(placeholder="问任何关于文档的问题...", label="输入")
            with gr.Tab("🧠 知识图谱"):
                graph_out = gr.Markdown("生成总结后自动提取知识图谱...")
            with gr.Tab("📖 原始内容"):
                raw_out = gr.Markdown("")

    status_out = gr.Markdown("")

    # ---- Events ----
    auth_toggle_btn.click(fn=lambda: (gr.update(visible=True), gr.update(visible=True)),
                          inputs=[], outputs=[auth_panel, auth_backdrop])

    close_btn.click(fn=lambda: (gr.update(visible=False), gr.update(visible=False)),
                    inputs=[], outputs=[auth_panel, auth_backdrop])

    def do_login(user, pw):
        user = (user or "").strip()
        if not user or not pw:
            return "⚠️ 请输入用户名和密码", "", False, gr.update(visible=True), gr.update(visible=True), gr.update(visible=True), gr.update(visible=False), "", []
        if auth.is_admin_cred(user, pw):
            return "👑 管理员登录成功", user, True, gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(visible=True), f"👑 管理员：{user}", load_sessions(user, True)
        u = db.get_user(user)
        if not u or not auth.verify_password(pw, u.get("password_hash", "")):
            return "❌ 用户名或密码错误", "", False, gr.update(visible=True), gr.update(visible=True), gr.update(visible=True), gr.update(visible=False), "", []
        return "👤 登录成功", user, False, gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(visible=True), f"👤 用户：{user}", load_sessions(user, False)

    login_btn.click(fn=do_login, inputs=[login_user, login_pw],
                    outputs=[auth_status, current_user_state, is_admin_state, auth_toggle_btn, auth_panel, auth_backdrop, user_bar, user_info, history_list])

    def do_register(user, pw):
        user = (user or "").strip()
        if len(user) < 2:
            return "⚠️ 用户名至少 2 个字符"
        if config.ADMIN_USERNAME and user == config.ADMIN_USERNAME:
            return "❌ 该用户名不可用"
        if not pw or len(pw) < 4:
            return "⚠️ 密码至少 4 位"
        if db.get_user(user):
            return "❌ 用户名已存在"
        db.create_user(user, auth.hash_password(pw))
        return "✅ 注册成功，请切到「登录」页登录"

    register_btn.click(fn=do_register, inputs=[reg_user, reg_pw], outputs=[auth_status])

    def do_change_pw(old_pw, new_pw, current_user):
        current_user = (current_user or "").strip()
        if not current_user:
            return "🔒 请先登录后才能修改密码"
        if not old_pw or not new_pw or len(new_pw) < 4:
            return "⚠️ 请填写旧密码和新密码（至少 4 位）"
        u = db.get_user(current_user)
        if not u or not auth.verify_password(old_pw, u.get("password_hash", "")):
            return "❌ 旧密码错误"
        db.update_password(current_user, auth.hash_password(new_pw))
        return "✅ 密码已修改"

    chg_btn.click(fn=do_change_pw, inputs=[chg_old, chg_new, current_user_state], outputs=[auth_status])

    def do_admin_reset(target_user, new_pw, current_user, is_admin):
        target_user = (target_user or "").strip()
        if not is_admin:
            return "⛔ 仅管理员可重置他人密码"
        if not target_user or not new_pw or len(new_pw) < 4:
            return "⚠️ 请输入目标用户名和新密码（至少 4 位）"
        if not db.get_user(target_user):
            return "❌ 该用户不存在"
        db.update_password(target_user, auth.hash_password(new_pw))
        return f"✅ 已重置「{target_user}」的密码"

    res_btn.click(fn=do_admin_reset, inputs=[res_user, res_new, current_user_state, is_admin_state],
                  outputs=[auth_status])

    def do_logout():
        return "", False, "🔒 已退出（游客模式）", gr.update(visible=True), gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), "", []

    logout_btn.click(fn=do_logout,
                     outputs=[current_user_state, is_admin_state, auth_status, auth_toggle_btn, auth_panel, auth_backdrop, user_bar, user_info, history_list])

    submit_btn.click(
        fn=process_stream,
        inputs=[file_input, url_input, text_input, provider, api_key, template, sid_state, current_user_state],
        outputs=[status_out, raw_out, summary_out, suggested_out, sid_state],
        time_limit=600,  # 长文档分块总结可能超过默认超时，放宽到 10 分钟
    ).then(fn=lambda p, ak: set_chat_ctx(p, ak), inputs=[provider, api_key]).then(
        fn=lambda s: s, inputs=[raw_out], outputs=[content_state]
    )

    chat_input.submit(
        fn=chat_fn,
        inputs=[chat_input, chat_state, content_state, sid_state, current_user_state],
        outputs=[chat_input, chatbot],
    ).then(lambda h: h, inputs=[chat_state], outputs=[chatbot])

    # 换模板重新生成：基于已加载原文 + 当前模板重跑（不重新上传）
    regen_btn.click(
        fn=regen_summary,
        inputs=[content_state, provider, api_key, template, sid_state, current_user_state],
        outputs=[status_out, summary_out, suggested_out, sid_state],
    )

    export_btn.click(fn=export_md, inputs=[summary_out], outputs=[export_file])

    # Graph refresh: after summary completes, graph_out auto-updates
    summary_out.change(fn=show_graph, inputs=[sid_state, current_user_state, is_admin_state], outputs=[graph_out])

    # ---- History events ----
    def refresh_hist(current_user, is_admin):
        return load_sessions(current_user, is_admin)

    refresh_btn.click(fn=refresh_hist, inputs=[current_user_state, is_admin_state], outputs=[history_list])
    demo.load(fn=lambda: load_sessions("", False), outputs=[history_list])

    # 点击标题行直接加载该笔记（gr.Dataset 作为 input 时 preprocess 已返回选中样本行 [label, sid]）
    def on_click_note(evt: gr.SelectData, ds):
        if evt is None or ds is None:
            return ""
        try:
            return ds[1]  # 第二列 = sid
        except Exception:
            return ""

    def do_load(sid, s_state, c_state, ch_state, current_user, is_admin):
        if not sid:
            return "", "", "📋 标准摘要", "智谱 GLM", [], s_state, c_state, ch_state, ""
        s = db.get(sid)
        if not can_access(s, current_user, is_admin):
            return "", "", "📋 标准摘要", "智谱 GLM", [], s_state, c_state, ch_state, "🔒 无权访问该笔记"
        raw, summary, tmpl, prov, chat_hist, new_sid = load_session(sid)
        return raw, summary, tmpl, prov, chat_hist, new_sid, raw, chat_hist, f"已打开：{new_sid}"

    history_list.select(
        fn=on_click_note, inputs=[history_list], outputs=[sid_state]
    ).then(
        fn=do_load,
        inputs=[sid_state, sid_state, content_state, chat_state, current_user_state, is_admin_state],
        outputs=[raw_out, summary_out, template, provider, chatbot,
                 sid_state, content_state, chat_state, history_status],
    )

    # 删除当前笔记：两阶段二次确认（按钮文案本身作确认态；第二次点击才执行）
    def do_delete(btn_label, sid, current_user, is_admin):
        if btn_label == "⚠️ 再次点击确认删除当前笔记？":
            if sid:
                delete_session(sid, current_user, is_admin)
            return "🗑 删除当前笔记", load_sessions(current_user, is_admin)
        # 第一次点击 → 进入确认态
        return "⚠️ 再次点击确认删除当前笔记？", load_sessions(current_user, is_admin)

    del_btn.click(fn=do_delete, inputs=[del_btn, sid_state, current_user_state, is_admin_state], outputs=[del_btn, history_list])

    # 修改标题：点按钮显示输入框（二次确认由「确认修改」按钮承担）
    def show_rename():
        return gr.update(visible=True), gr.update(visible=True)

    def do_rename(new_title, sid, current_user, is_admin):
        if not new_title or not new_title.strip():
            return "⚠️ 标题不能为空", gr.update(visible=False), gr.update(visible=False), load_sessions(current_user, is_admin)
        if sid:
            try:
                db.save(sid, title=new_title.strip())
            except Exception:
                pass
        return f"✅ 已改名为「{new_title.strip()}」", gr.update(visible=False), gr.update(visible=False), load_sessions(current_user, is_admin)

    rename_btn.click(fn=show_rename, inputs=[], outputs=[new_title_input, confirm_rename_btn])
    confirm_rename_btn.click(
        fn=do_rename, inputs=[new_title_input, sid_state, current_user_state, is_admin_state],
        outputs=[history_status, new_title_input, confirm_rename_btn, history_list],
    )

if __name__ == "__main__":
    try:
        # generator 事件（进度流式输出）必须显式启用 queue
        demo.queue()
        demo.launch(**_LAUNCH_KWARGS)
    except Exception:
        import traceback
        traceback.print_exc()  # 显示真实启动错误（不要吞掉）
        print("❌ 应用启动失败，见上方错误")
        import time
        time.sleep(3600)
