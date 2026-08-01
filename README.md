# 📚 AI 文档笔记助手

基于 Gradio 的多功能文档总结工具：上传文档/输入网址/粘贴文本 → AI 自动生成结构化总结、FAQ、时间线或学习指南，支持基于原文的追问对话、知识图谱、Markdown 导出。

## ✨ 功能

- **多格式解析**：PDF / Word(.docx/.doc) / PPT / Markdown / TXT / 网址
- **4 种输出模板**：标准摘要、FAQ 问答、时间线、学习指南（带引用标注）
- **追问对话**：基于原文问答，可追溯来源
- **知识图谱**：自动提取实体与关系，可视化展示
- **游客模式**：打开即用，免费 AI 模型，无需注册
- **账号体系**：登录后可保存笔记到个人账号（多用户隔离），管理员可查看全部
- **云存储**：Supabase 后台数据库（云端为主 + 本地 SQLite 兜底）
- **移动端适配**：手机浏览器自动响应式布局

## 🚀 本地运行

```bash
pip install -r requirements.txt
cp .env.example .env   # 填入你的 API Key 与 Supabase 配置
python app.py          # 打开 http://127.0.0.1:7860/
```

### 环境变量（.env）

| 变量 | 说明 |
|------|------|
| `API_KEY` | DeepSeek API Key（可选，默认模型用智谱免费） |
| `ZHIPU_API_KEY` | 智谱 GLM Key（默认免费模型 glm-4-flash，界面留空即用） |
| `SUPABASE_URL` / `SUPABASE_ANON_KEY` | Supabase 云存储（可选，留空则走本地） |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | 管理员账号（可看全部笔记，部署前务必修改） |
| `SERVER_NAME` / `PORT` | 监听地址与端口（部署到平台时设 `SERVER_NAME=0.0.0.0`） |

## 🗄 Supabase 建表

在 Supabase SQL Editor 执行 `supabase_setup.sql` 即可。

## 📄 相关文档

- `docs/TASKS.md` — 任务进度与协作约定
