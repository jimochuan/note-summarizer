# QA 测试报告 — AI 文档笔记助手

- 日期：2026-08-01
- 测试方式：启动应用 → 上传文档 → 总结 → 对话 → 知识图谱 → 导出
- 运行环境：`C:\Users\即墨川\AppData\Local\Programs\Python\Python310\python.exe app.py`（DeepSeek API）
- 测试文档：`C:\tmp\note_test\`（sample.md / docx / pptx / pdf / txt，脚本 t1~t5）

---

## 一、测试结果总览

| 测试项 | 结果 | 说明 |
|--------|------|------|
| 应用启动 | ✅ | http://127.0.0.1:7860/ 返回 200，API Key 有效 |
| 文件解析 | ✅ | md / docx / pptx / pdf / txt 5 种格式全部成功 |
| 上传→总结 | ✅ | 5 文件合并 875 字符 → 1633 字符结构化总结，含引用标注 |
| 对话问答 | ✅ | 带 `[引用: …]` 标注 + 结尾追问，耗时 6.9s |
| 建议问题 | ✅ | `suggest_questions` 返回 3 个问题（函数层可用） |
| 知识图谱 | ✅ | 25 实体 / 24 关系，按类型分组展示正常 |
| 导出 Markdown | ✅ | 生成 3414 字节 .md 文件，内容一致 |
| 加载 / 删除会话 | ✅ | 加载还原 content/summary/模板/provider；删除后 DB 同步清空 |
| 边界：空输入 | ✅ | 提示「请提供输入」 |
| 边界：仅粘贴文本 | ✅ | 总结正常 |
| 边界：不支持类型 | ✅ | Gradio 前端拦截 .exe，应用层返回「❌ 不支持」 |
| 边界：FAQ 模板 | ✅ | 输出 5 个问题 |
| 边界：URL 抓取 | ✅ | example.com 抓取正常 |
| 长文档分块 | ✅ | 61750 字符自动切 8 块，76.6s 输出 1771 字符 |

---

## 二、发现的问题

### 问题 1：对话上下文用的是「总结」而不是「原文」
- 位置：`app.py` submit 链（约 L251-253）
- 现象：生成总结后，`content_state` 被赋值为**总结**；而「加载会话」时又被赋值为**原文**，两者不一致。
- 影响：用户在 UI 上刚生成总结就提问时，模型只能基于总结回答，看不到原文里的细节。
- 建议：submit 链的 `content_state` 改为接收 `raw_out`（原文）。

### 问题 2：对话历史不持久化
- 位置：`app.py` 的 `chat_fn`（约 L103-113）
- 现象：`chat_fn` 只更新浏览器端 `chat_state`，从不调用 `db.save` 更新 `chat_history`。
- 影响：刷新页面或重新加载会话后，之前的对话记录丢失。
- 建议：`chat_fn` 里每次回答后把历史写回 DB。

### 问题 3：「建议问题」没接入 UI
- 位置：`app.py` L93-97
- 现象：`process_stream` 只启动了知识图谱后台线程，没有启动 `suggest_questions`。
- 影响：「建议问题」区域永远是占位文案「💡 [建议问题] 和 [知识图谱] 后台生成中」，用户看不到真实建议问题。
- 建议：加一个后台线程跑 `suggest_questions`，并把结果回填到 `suggested_out`。

### 小问题
- `process_stream` 名为「流式」实为同步返回，无真实流式输出。
- `history_status` 组件定义了但从未使用（app.py L207）。
- Gradio 6.0 弃用警告：`Blocks` 的 `theme` 参数、`Chatbot` 的 `allow_tags`。
- 长文档分块时，合并步骤固定用「标准摘要」模板，会冲掉 FAQ / 时间线模板的效果。
- 知识图谱关系未去重（同名关系可能重复插入）。

---

## 三、复现方式

测试脚本在 `C:\tmp\note_test\`：
- `t1_parsers_upload.py` — 解析器 + 上传总结
- `t2_chat_graph.py` — 对话 + 知识图谱
- `t3_export_load_delete.py` — 导出 + 加载 + 删除
- `t4_edge_cases.py` — 边界场景
- `t5_chunked.py` — 长文档分块

运行：`python t1_parsers_upload.py`（需要 PYTHONIOENCODING=utf-8）
