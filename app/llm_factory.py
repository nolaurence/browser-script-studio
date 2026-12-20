from __future__ import annotations

import os
from typing import Any, Dict, Tuple
from langchain_openai import ChatOpenAI, AzureChatOpenAI
from langchain_anthropic import ChatAnthropic
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama
from pydantic import SecretStr

DEFAULT_ENDPOINTS: Dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "anthropic": "https://api.anthropic.com",
    "google": "",
    "alibaba": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "siliconflow": "https://api.siliconflow.cn/v1",
    "moonshot": "https://api.moonshot.cn/v1",
    "ollama": "http://localhost:11434",
    "custom": "",
}

DEFAULT_MODELS: Dict[str, str] = {
    "openai": "gpt-4o",
    "deepseek": "deepseek-chat",
    "anthropic": "claude-sonnet-4-20250514",
    "google": "gemini-2.5-flash",
    "alibaba": "qwen-plus",
    "siliconflow": "deepseek-ai/DeepSeek-V3",
    "moonshot": "moonshot-v1-8k",
    "ollama": "qwen2.5:14b",
    "custom": "gpt-4o",
}


def build_llm(config: Dict[str, Any]) -> Tuple[Any, bool]:
    """
    Build a LangChain chat model for browser-use Agent.
    Returns (llm, effective_use_vision).
    """
    provider = (config.get("provider") or "openai").strip().lower()
    model_name = (config.get("model_name") or DEFAULT_MODELS.get(provider, "gpt-4o")).strip()
    api_key = (config.get("api_key") or "").strip()
    base_url = (config.get("base_url") or DEFAULT_ENDPOINTS.get(provider, "")).strip()
    temperature = float(config.get("temperature", 0.0))
    use_vision = bool(config.get("use_vision", True))

    if provider != "ollama" and not api_key:
        raise ValueError("尚未配置大模型 API Key，请先点击右上角「模型配置」填写后再运行")

    if provider in ("openai", "custom"):
        kwargs: Dict[str, Any] = {
            "model": model_name,
            "temperature": temperature,
            "api_key": api_key,
        }
        if base_url:
            kwargs["base_url"] = base_url
        return ChatOpenAI(**kwargs), use_vision

    if provider == "deepseek":
        # DeepSeek text models do not support vision payloads
        if "vl" not in model_name.lower():
            use_vision = False
        return (
            ChatOpenAI(
                model=model_name,
                temperature=temperature,
                base_url=base_url or DEFAULT_ENDPOINTS["deepseek"],
                api_key=SecretStr(api_key),
            ),
            use_vision,
        )

    if provider in ("alibaba", "siliconflow", "moonshot"):
        return (
            ChatOpenAI(
                model=model_name,
                temperature=temperature,
                base_url=base_url or DEFAULT_ENDPOINTS[provider],
                api_key=api_key,
            ),
            use_vision,
        )

    if provider == "anthropic":
        kwargs = {
            "model": model_name,
            "temperature": temperature,
            "api_key": api_key,
        }
        if base_url:
            kwargs["base_url"] = base_url
        return ChatAnthropic(**kwargs), use_vision

    if provider == "google":
        return (
            ChatGoogleGenerativeAI(
                model=model_name,
                temperature=temperature,
                google_api_key=api_key,
            ),
            use_vision,
        )

    if provider == "ollama":
        return (
            ChatOllama(
                model=model_name,
                temperature=temperature,
                base_url=base_url or DEFAULT_ENDPOINTS["ollama"],
                num_ctx=int(config.get("ollama_num_ctx", 32000)),
            ),
            use_vision,
        )

    if provider == "azure_openai":
        return (
            AzureChatOpenAI(
                model=model_name,
                temperature=temperature,
                azure_endpoint=base_url,
                api_key=api_key,
                api_version=config.get("api_version") or os.getenv("AZURE_OPENAI_API_VERSION", "2025-01-01-preview"),
            ),
            use_vision,
        )

    raise ValueError(f"不支持的模型厂商：{provider}")
