"""
LLM 多模型路由模块
支持 DeepSeek / Claude / OpenAI / Gemini 自由切换
"""
from typing import Optional


def chat(prompt: str, config: dict, model_override: Optional[str] = None) -> str:
    """统一入口：根据配置选择模型发送请求"""
    llm_cfg = config.get("llm", {})
    provider = model_override or llm_cfg.get("default", "deepseek")

    print(f"  [AI] 使用模型: {provider}")

    try:
        if provider == "deepseek":
            return _call_openai_compat(prompt, llm_cfg.get("deepseek", {}))
        elif provider == "openai":
            return _call_openai_compat(prompt, llm_cfg.get("openai", {}))
        elif provider == "claude":
            return _call_claude(prompt, llm_cfg.get("claude", {}))
        elif provider == "gemini":
            return _call_gemini(prompt, llm_cfg.get("gemini", {}))
        else:
            return f"[错误] 未知的模型提供商: {provider}"
    except Exception as e:
        return f"[LLM 请求失败] {provider}: {str(e)}"


def _call_openai_compat(prompt: str, cfg: dict) -> str:
    """OpenAI 兼容接口（支持 DeepSeek / OpenAI / 中转）"""
    try:
        from openai import OpenAI
    except ImportError:
        return "[错误] 请安装 openai 库: pip install openai"

    api_key = cfg.get("api_key", "")
    if not api_key:
        return "[错误] 未配置 API Key，请在 config.yaml 中填写"

    client = OpenAI(
        api_key=api_key,
        base_url=cfg.get("base_url", "https://api.openai.com/v1"),
    )
    resp = client.chat.completions.create(
        model=cfg.get("model", "gpt-4o"),
        messages=[{"role": "user", "content": prompt}],
        temperature=0.7,
    )
    return resp.choices[0].message.content


def _call_claude(prompt: str, cfg: dict) -> str:
    """Anthropic Claude"""
    try:
        import anthropic
    except ImportError:
        return "[错误] 请安装 anthropic 库: pip install anthropic"

    api_key = cfg.get("api_key", "")
    if not api_key:
        return "[错误] 未配置 Claude API Key"

    client = anthropic.Anthropic(api_key=api_key)
    resp = client.messages.create(
        model=cfg.get("model", "claude-sonnet-4-6"),
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    return resp.content[0].text


def _call_gemini(prompt: str, cfg: dict) -> str:
    """Google Gemini"""
    try:
        import google.generativeai as genai
    except ImportError:
        return "[错误] 请安装 google-generativeai 库: pip install google-generativeai"

    api_key = cfg.get("api_key", "")
    if not api_key:
        return "[错误] 未配置 Gemini API Key"

    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(cfg.get("model", "gemini-2.0-flash"))
    resp = model.generate_content(prompt)
    return resp.text


def list_available(config: dict) -> list:
    """返回已配置 API Key 的模型列表"""
    llm_cfg = config.get("llm", {})
    providers = ["deepseek", "openai", "claude", "gemini"]
    available = []
    for p in providers:
        if llm_cfg.get(p, {}).get("api_key"):
            available.append(p)
    return available if available else ["（未配置任何 API Key）"]
