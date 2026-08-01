import os
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("API_KEY", "")
API_BASE_URL = os.getenv("API_BASE_URL", "https://api.deepseek.com")
MODEL = os.getenv("MODEL", "deepseek-chat")

# 智谱 GLM 独立 key（glm-4-flash 永久免费）；界面选「智谱 GLM」且 API Key 留空时使用
ZHIPU_API_KEY = os.getenv("ZHIPU_API_KEY", "").strip()

# Supabase 后台数据库（云为主 + 本地兜底）。留空则完全走本地 SQLite。
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "").strip()

# 管理员账号（主人）：登录后可见全部笔记。部署前务必改成自己的。
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "").strip()

PROVIDERS = {
    "DeepSeek":       {"base_url": "https://api.deepseek.com",        "model": "deepseek-chat"},
    "OpenAI":         {"base_url": "https://api.openai.com/v1",       "model": "gpt-4o-mini"},
    "Claude (OpenRouter)": {"base_url": "https://openrouter.ai/api/v1", "model": "anthropic/claude-sonnet-4"},
    "通义千问":       {"base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-turbo"},
    "智谱 GLM":       {"base_url": "https://open.bigmodel.cn/api/paas/v4", "model": "glm-4-flash"},
    "本地 Ollama":    {"base_url": "http://127.0.0.1:11434/v1",    "model": "qwen2.5:3b"},
}
