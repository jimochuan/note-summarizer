"""AI 文档笔记助手 — 核心引擎 v2
新增：多模板 · 分块总结 · 流式输出 · 对话问答 · 智能建议
"""
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from openai import OpenAI
import config

# ====================================================================
# 引用规则
# ====================================================================
CITATION_RULE = """
【引用规则（重要）】
- 每个要点末尾标注来源，格式：`[来源: 第{N}部分]` 或 `[来源: {文件名}]`
- 引用要具体，让读者能追溯到原文段落
- 示例：`深度学习使用多层神经网络实现特征自动提取 [来源: 第1部分]`
"""

# ====================================================================
# 输出模板
# ====================================================================
TEMPLATES = {
    "📋 标准摘要": f"""你是专业笔记助手。对内容做结构化总结，Markdown 格式：
1. **核心摘要**（2-3句概括）
2. **关键要点**（5-8个编号要点）
3. **关键概念**（重要术语+简要解释）
4. **逻辑结构**（缩进列表展示层次关系）
5. **延伸思考**（2-3个值得深入的问题）
{CITATION_RULE}
中文输出，简洁精炼。""",

    "❓ FAQ 问答": f"""你是专业笔记助手。将内容整理为 FAQ 格式：
1. 提取 5-8 个读者最可能问的问题
2. 每个问题给出详细回答（引用原文依据）
3. 按"基础问题→进阶问题"排列
格式：**Q1: 问题** → **A:** 回答
{CITATION_RULE}
中文输出。""",

    "⏳ 时间线": f"""你是专业笔记助手。提取内容中的时间线索：
1. 按时间顺序列出所有事件/节点
2. 每个事件标注时间 + 事件描述 + 影响/意义
3. 若内容无明显时间线，提取逻辑递进关系替代
格式：| 时间 | 事件 | 意义 |
{CITATION_RULE}
中文输出。""",

    "📖 学习指南": f"""你是专业笔记助手。将内容转为学习指南：
1. **学习目标**（3-5 条，学完后应掌握什么）
2. **核心概念**（逐个解释，配合例子）
3. **知识框架**（缩进层级展示知识体系）
4. **自测题**（5 道选择题+答案+解析）
5. **延伸阅读建议**（推荐相关主题）
{CITATION_RULE}
中文输出。""",
}

CHAT_SYSTEM = """你是一个基于文档内容回答问题的助手。
规则：
- 只基于提供的文档内容回答，不编造
- 文档没有的信息，明确说"文档未涉及"
- 每个回答必须标注引用来源，格式：`[引用: 原文段落摘要...]`
- 回答后追问 1 个相关问题引导进一步探索
- 中文输出，简洁友好。"""


# ====================================================================
# 分块工具
# ====================================================================
def _split_chunks(text: str, chunk_size: int = 8000) -> list:
    """按段落边界切分，尽量不打断段落；单段落过长时硬切兜底"""
    paras = text.split("\n\n")
    chunks, buf, n = [], "", 0
    for p in paras:
        # 单个段落本身超过 chunk_size：先按字符硬切，避免整段塞进一块导致超长被截断
        if len(p) > chunk_size:
            if buf:
                chunks.append(buf.strip())
                buf, n = "", 0
            for i in range(0, len(p), chunk_size):
                chunks.append(p[i:i + chunk_size].strip())
            continue
        if n + len(p) > chunk_size and buf:
            chunks.append(buf.strip())
            buf, n = p, len(p)
        else:
            buf = buf + "\n\n" + p if buf else p
            n += len(p)
    if buf.strip():
        chunks.append(buf.strip())
    return chunks or [text]


# ====================================================================
# 核心 API
# ====================================================================
def _get_client(provider: str, api_key: str):
    # 智谱：界面 API Key 留空时用智谱独立 key（glm-4-flash 永久免费，服务器已配好）
    if provider == "智谱 GLM" and not api_key:
        api_key = config.ZHIPU_API_KEY
    # 其他模型：必须用户自己填 API Key（不偷偷用服务器的默认 key，避免 key 泄露/烧额度）
    key = api_key
    if not key:
        raise ValueError("请填写该模型的 API Key")
    cfg = config.PROVIDERS.get(provider, config.PROVIDERS["DeepSeek"])
    base = cfg["base_url"]
    if "127.0.0.1" in base or "localhost" in base:
        # 本地 Ollama：禁用系统代理，避免 httpx 把本地请求路由到代理导致 404
        import httpx
        return OpenAI(api_key=key, base_url=base,
                      http_client=httpx.Client(trust_env=False)), cfg["model"]
    return OpenAI(api_key=key, base_url=base), cfg["model"]


def _call_llm(client, model: str, messages: list, temperature: float = 0.3,
              max_tokens: int = 4096, stream: bool = False, retries: int = 3):
    """调用 LLM，带简单重试（临时性错误指数退避，最多 retries 次）"""
    last_err = None
    for attempt in range(retries):
        try:
            return client.chat.completions.create(
                model=model, messages=messages, temperature=temperature,
                max_tokens=max_tokens, stream=stream,
            )
        except Exception as e:
            last_err = e
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
    raise last_err


def summarize(content: str, provider: str = "DeepSeek", api_key: str = "",
              template: str = "📋 标准摘要", stream: bool = False):
    """总结内容（支持流式）。返回 str（非流式）或 generator（流式）"""
    if not content.strip():
        return "❌ 没有可总结的内容，请上传文档或输入文本。"
    sys_prompt = TEMPLATES.get(template, TEMPLATES["📋 标准摘要"])
    client, model = _get_client(provider, api_key)

    if len(content) > 12000:
        content = content[:12000] + "\n\n[内容过长，已截取前 12000 字符]"

    resp = _call_llm(
        client, model,
        messages=[
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": f"请总结以下内容：\n\n{content}"},
        ],
        temperature=0.3, max_tokens=4096, stream=stream,
    )
    if stream:
        return (chunk.choices[0].delta.content or "" for chunk in resp)
    return resp.choices[0].message.content


def chunked_summarize(content: str, provider: str = "DeepSeek",
                      api_key: str = "", template: str = "📋 标准摘要",
                      progress_cb=None, max_workers: int = 3):
    """分块总结：并行逐块总结 → 合并总结，解决长文档截断问题。

    - 并行调用各块（网络 IO，提速明显）
    - 合并阶段复用所选模板，避免 FAQ/时间线等模板被"标准摘要"冲掉
    - 单块失败自动重试（见 _call_llm），仍失败则跳过并在结果中标注
    - progress_cb(done, total)：每完成一块回调一次（在工作线程中调用，需线程安全）
    """
    chunks = _split_chunks(content, 8000)
    if len(chunks) == 1:
        return summarize(chunks[0], provider, api_key, template)

    partials, errors = {}, []
    lock = threading.Lock()

    def _do(i, chunk):
        try:
            return i, summarize(chunk, provider, api_key, template), None
        except Exception as e:
            return i, None, f"第{i}块: {e}"

    with ThreadPoolExecutor(max_workers=min(max_workers, len(chunks))) as ex:
        futures = [ex.submit(_do, i, c) for i, c in enumerate(chunks, 1)]
        for f in as_completed(futures):
            i, s, err = f.result()
            with lock:
                if err:
                    errors.append(err)
                else:
                    partials[i] = s
            if progress_cb:
                progress_cb(len(partials), len(chunks))

    if not partials:
        raise ValueError("所有分块总结失败：" + "; ".join(errors))

    parts = [f"## 第 {i} 部分\n{partials[i]}" for i in sorted(partials)]
    if errors:
        parts.append(
            "\n\n## ⚠️ 失败的分块\n"
            + "\n".join(errors)
            + "\n（以上分块未能完成总结，合并时请忽略缺失内容并保持整体结构完整。）"
        )

    # 合并：保持用户所选模板，避免多块文档下模板效果丢失
    merged = summarize("\n\n---\n\n".join(parts), provider, api_key, template)
    return merged


def chat_answer(question: str, context: str, provider: str = "DeepSeek",
                api_key: str = ""):
    """基于文档上下文回答问题"""
    client, model = _get_client(provider, api_key)
    ctx = context[:45000]  # 留 token 给 system + answer
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": CHAT_SYSTEM},
            {"role": "user", "content": f"文档内容：\n{ctx}\n\n问题：{question}"},
        ],
        temperature=0.3,
        max_tokens=2048,
    )
    return resp.choices[0].message.content


def suggest_questions(content: str, provider: str = "DeepSeek",
                      api_key: str = "") -> list:
    """基于文档内容生成 3 个建议问题"""
    client, model = _get_client(provider, api_key)
    ctx = content[:30000]
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "基于文档内容生成 3 个读者最想追问的问题。每行一个问题，以 'Q: ' 开头，不要序号。纯文本输出。"},
            {"role": "user", "content": f"文档内容：\n{ctx}"},
        ],
        temperature=0.5,
        max_tokens=300,
    )
    lines = resp.choices[0].message.content.strip().split("\n")
    return [l.replace("Q:", "").replace("Q：", "").strip()
            for l in lines if l.strip().startswith(("Q:", "Q：", "1", "2", "3"))][:3]
