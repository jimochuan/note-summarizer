# 📋 任务进度表

> 多会话协作约定：**每完成一步、继续下一步之前，先更新本表**。

| 任务 | 负责人 | 状态 | 备注 |
|------|--------|------|------|
| 下载 Ollama 安装包 | Claude | 已完成 | gh-proxy.com 镜像多线程下载，SHA256 校验通过 |
| 静默安装 Ollama | Claude | 已完成 | 模型存默认位置（C 盘），`OLLAMA_MODELS=D:\ollama_models` 已设，后续模型走 D 盘 |
| 启动 Ollama 服务并验证 | Claude | 已完成 | 端口 11434 正常响应 |
| 拉取本地模型 | Claude | 已完成 | qwen2.5:3b（1.9GB），直连下载无阻 |
| 笔记助手接入本地 Ollama | Claude | 已完成 | 修复 httpx 系统代理 404 问题；总结 5.5s、对话 1.2s |
| docling 集成 | Claude | 未开始 | 上次安装失败，待重试 |
| QA 测试报告 | Claude | 已完成 | 完整链路测试通过（上传→总结→对话→图谱→导出），见下方「测试结果与发现的问题」 |
| 修复：对话上下文用总结而非原文 | Claude | 已完成 | submit 链 `content_state` 改赋 `raw_out`（[app.py](app.py) submit 链）；实测：基于原文能答出总结中未写明的细节（a=5/b=8/c=15/l=20 千米、7.2万/千米、20-24万附加费） |
| 修复：对话历史不落库，重载丢失 | Claude | 已完成 | `chat_fn` 加 `sid` 参数，对话后 `db.save(sid, chat_history=...)` 落库；实测：2 轮对话→落库 4 条→重载完整恢复 4 条 |
| 修复：建议问题未接入 UI | Claude | 已完成 | `process_stream` 最终 yield 前同步调 `suggest_questions` 写入 `suggested_out`；实测：真实 LLM 生成 3 个建议问题（169 字符），失败回退提示不阻断总结 |
| 完善总结功能（并行提速+进度显示+模板保持+容错重试） | Claude | 已完成 | 已验证：8块 76.6s→30.9s；进度逐块显示；FAQ模板保持；另修复生成器被系统代理挂起 + 长段落分块边界 |
| 支持 .doc 老式 Word 格式 | Claude | 已完成 | parsers 新增 doc_parser.py（Win32COM 调 Word/WPS，DispatchEx 独立实例）；实测真实《输油管的布置.doc》3.5s 解析 645 字符，端到端总结 11.3s。另修复：挂起 Word/WPS 后台实例锁住 gradio 缓存文件导致上传 PermissionError（副本解析 + 清理残留进程） |
| 换模板重新生成 | Claude | 已完成 | 新增 `regen_summary()` + 「🔁 换模板重新生成」按钮（基于已加载原文+当前模板重跑，覆盖落库）；实测：标准摘要→FAQ 重生成 1645 字符，DB template 更新。见 docs/plans/main-design-20260801-214656.md |
| 历史列表改纯标题列表（时间/删除/改标题/二次确认） | Claude | 已完成 | 侧边栏换 gr.Dataset 纯标题列表（标题·时间可见、sid 隐藏列），点击标题直接加载；删除改两阶段确认按钮（删当前笔记）；新增「✏️ 修改标题」输入+确认；时间格式兼容 ISO/本地（MM-DD HH:MM）。全部函数层+浏览器验证通过 |
| Supabase 后台数据库接入 | Claude | 已完成 | supabase_store.py（PostgREST REST 零新依赖）+ db.py 云为主本地兜底 + graphrag.py 图谱上云。用 service_role key（绕过 RLS 42501 报错）。已验证：云端 CRUD 全通过、图谱云读写通过、断网自动退回 SQLite |
| 账号登录 + 数据隔离（部署前改造） | Claude | 已完成 | 一人一个账号：访客自注册、只看自己笔记；管理员看全部。新建 auth.py（pbkdf2）+ users 表 + sessions.owner_user 列 + app.py 登录/注册门 + can_access 防绕过。函数层验证通过。待用户跑迁移 SQL（建 users 表 + 加 owner_user 列）后云端全链路生效 |
| 智谱 GLM 免费模型接入 | Claude | 已完成 | config 加 ZHIPU_API_KEY；_get_client 智谱优先用独立 key；.env 配 key。实测：glm-4-flash 31s/质量好但慢；glm-4.7-flash 质量更好但更慢（72s）且免费池 429 限流。**最终默认「智谱 GLM」=glm-4-flash**（稳定不限流）；其他模型必须用户自填 API Key（不偷用服务器默认 key） |
| 游客模式 + 可选登录 | Claude | 已完成 | 游客直接用（免费 glm-4-flash）不保存；「登录/注册」为可选按钮，登录后笔记带 owner_user 保存到账号。process_stream/chat_fn/regen_summary 均按登录态控制落库 |
| 移动端优化 | Claude | 已完成 | app.py 加 `_MOBILE_CSS`（≤768px）：侧边栏变顶部通栏、输入两列纵向堆叠、按钮≥44px、输入16px防iOS缩放；`elem_id`=input_row/settings_row。已注入验证 HTTP200 |
| 公开上线：GitHub/Gitee 同步 + 阿里云部署 | Claude | 已完成 | GitHub(github.com/jimochuan/note-summarizer) + Gitee(gitee.com/jimo-river/note-summarizer) 公开仓已推送；**阿里云服务器已上线 http://121.40.168.114:7860/**（systemd 自启 + Supabase 云存储 + 智谱免费模型 + 管理员 admin）。修复：Gradio6 的 theme/css/head 兼容（5.x 放 Blocks、6.x 放 launch 自适应）、requirements 固定 gradio==5.50（6.22 在服务器挂起）、PyPDF2 依赖、安全组 7860 端口。魔搭创空间排队中（备份） |
| 登录弹窗 + 改密/管理员重置 | Claude | 已完成 | 登录/注册改为居中弹窗（遮罩+卡片，含 登录/注册/修改密码/管理员重置 四个 Tab）。后端：db.py+supabase_store.py 新增 update_password（PATCH /users）。改密需旧密码验证；管理员可重置任意用户密码。函数层+部署后验证通过 |

## 🔍 QA 测试结果与发现的问题（2026-08-01）

> 运行方式：`C:\Users\即墨川\AppData\Local\Programs\Python\Python310\python.exe app.py`，服务 http://127.0.0.1:7860/
> 测试文档在 `C:\tmp\note_test\`（sample.md/docx/pptx/pdf/txt + 测试脚本 t1~t5），测试会话已清理，未污染 notes.db

### ✅ 通过项
| 测试项 | 结果 | 说明 |
|--------|------|------|
| 解析器 | ✅ | md / docx / pptx / pdf / txt 5 种格式全部解析成功（PDF 走 PyMuPDF） |
| 上传→总结（5 文件合并） | ✅ | 875 字符 → 1633 字符结构化总结，含引用标注 |
| 对话问答 | ✅ | 带 `[引用: …]` 标注 + 结尾追问，6.9s |
| 建议问题（函数层） | ✅ | `suggest_questions` 返回 3 个问题 |
| 知识图谱 | ✅ | 25 实体 / 24 关系，按类型分组展示正常 |
| 导出 Markdown | ✅ | 生成 3414 字节 .md 文件，内容一致 |
| 加载 / 删除会话 | ✅ | 加载还原 content/summary/template/provider；删除后 DB 同步清空 |
| 边界：空输入 / 仅文本 / 不支持类型 | ✅ | 空输入提示「请提供输入」；不支持类型由 Gradio 前端拦截 |
| 边界：FAQ 模板 / URL 抓取 | ✅ | FAQ 输出 5 个问题；example.com 抓取正常 |
| 长文档分块 | ✅ | 61750 字符自动切 8 块，76.6s 输出 1771 字符（注：耗时长） |

### ⚠️ 发现的问题
1. **对话上下文用的是「总结」不是「原文」**：`app.py` submit 链把 `content_state` 赋值为 `summary_out`（总结），而 `do_load` 时赋值为原文，两者不一致。用户在 UI 刚生成总结后立即对话，模型只能基于总结回答，看不到原文细节。→ **已修复（2026-08-01）**：submit 链 `content_state` 改为 `raw_out`，与 `do_load` 行为对齐；实测基于原文能答出总结中未写明的原文细节（具体距离/费用数字）。
2. ~~**对话历史不持久化**：`chat_fn` 只改浏览器端 `chat_state`，从不 `db.save` 更新 `chat_history`。刷新页面 / 重新加载会话后对话记录丢失。~~ → **已修复（2026-08-01）**：`chat_fn` 加 `sid` 参数并在对话后 `db.save(sid, chat_history=json.dumps(chat_hist))` 落库；实测对话 2 轮 → DB 4 条 → 重载恢复 4 条。
3. **「建议问题」未接入 UI**：`process_stream` 只启动了知识图谱后台线程，没启动 `suggest_questions`，`suggested_out` 永远是占位文案，用户看不到建议问题。→ **已修复（2026-08-01）**：`process_stream` 最终 yield 前同步调用 `suggest_questions`，结果写入 `suggested_out`；实测真实 LLM 生成 3 个建议问题，失败回退提示不阻断总结。
4. ~~小问题：长文档时合并步骤固定用标准摘要模板会冲掉 FAQ/时间线模板~~ → **已修复**（合并复用用户所选模板）。
5. ~~`process_stream` 名为流式实为同步~~ → **已重构为生成器**，逐块上报进度。

### ✅ 总结功能完善（2026-08-01，已完成并验证）
按用户选定方向实施（对话功能暂缓）：
| 项 | 结果 |
|----|------|
| 并行提速 | `chunked_summarize` / `process_stream` 用 ThreadPoolExecutor 并行分块；实测 8 块长文档 **76.6s → 30.9s** |
| 进度显示 | `process_stream` 改为生成器，状态栏逐块显示「正在总结 第 X/N 块」→「合并总结」→「完成」(浏览器实测通过) |
| 模板保持 | 合并阶段复用用户所选模板，FAQ/时间线不再被标准摘要冲掉（实测 FAQ 输出 Q1/A 格式保持） |
| 容错重试 | 新增 `_call_llm` 指数退避重试（3 次）；单块失败跳过并在合并时标注，不静默丢块 |
| 边界修复 | `_split_chunks` 对无段落分隔的超长文本也会按字符分块，避免超长单块被 12000 截断 |
| 关键环境修复 | **Gradio 生成器被系统代理挂起**：Steam++ 系统代理导致 Gradio 内部 SSE 流挂起、生成器事件不执行。已在 `app.py` 顶部设置 `NO_PROXY=127.0.0.1,localhost` 解决 |
