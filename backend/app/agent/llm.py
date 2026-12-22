"""LLM configuration and a streaming OpenAI-compatible chat client.

The provider is chosen with environment variables, never hardcoded:
    LLM_PROVIDER   openai | groq | openrouter | gemini | deepseek | custom
    LLM_API_KEY    API key (provider-specific names such as OPENAI_API_KEY also work)
    LLM_MODEL      model name (defaults per provider)
    LLM_BASE_URL   override for OpenAI-compatible endpoints (required for "custom")

All supported providers speak the OpenAI Chat Completions API with tool calling.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from openai import APIStatusError, APITimeoutError, AsyncOpenAI, AuthenticationError, BadRequestError, RateLimitError

from ..config import settings

logger = logging.getLogger("twiggy.llm")

PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4.1-mini",
        "key_envs": ("LLM_API_KEY", "OPENAI_API_KEY"),
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile",
        "key_envs": ("LLM_API_KEY", "GROQ_API_KEY"),
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "model": "openai/gpt-4o-mini",
        "key_envs": ("LLM_API_KEY", "OPENROUTER_API_KEY"),
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "model": "gemini-2.0-flash",
        "key_envs": ("LLM_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"),
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
        "key_envs": ("LLM_API_KEY", "DEEPSEEK_API_KEY"),
    },
    "custom": {
        "base_url": None,
        "model": None,
        "key_envs": ("LLM_API_KEY", "OPENAI_API_KEY"),
    },
}


@dataclass
class LLMConfig:
    provider: str
    api_key: str
    model: str
    base_url: str | None
    configured: bool
    missing: list[str] = field(default_factory=list)
    message: str = ""

    def public_dict(self) -> dict[str, Any]:
        return {
            "configured": self.configured,
            "provider": self.provider,
            "model": self.model or None,
            "base_url": self.base_url,
            "missing": list(self.missing),
            "message": self.message,
            "supported_providers": sorted(PROVIDER_PRESETS.keys()),
        }


def resolve_llm_config() -> LLMConfig:
    """Resolve provider settings from settings / environment at call time."""
    provider = (os.environ.get("LLM_PROVIDER") or settings.llm_provider or "openai").strip().lower()
    if provider not in PROVIDER_PRESETS:
        return LLMConfig(
            provider=provider,
            api_key="",
            model="",
            base_url=None,
            configured=False,
            missing=["LLM_PROVIDER"],
            message=(
                f"Unsupported LLM_PROVIDER '{provider}'. Supported values: "
                f"{', '.join(sorted(PROVIDER_PRESETS))}."
            ),
        )
    preset = PROVIDER_PRESETS[provider]

    api_key = (settings.llm_api_key or "").strip()
    used_env = "LLM_API_KEY" if api_key else None
    if not api_key:
        for env_name in preset["key_envs"]:
            value = (os.environ.get(env_name) or "").strip()
            if value:
                api_key = value
                used_env = env_name
                break

    base_url = (os.environ.get("LLM_BASE_URL") or settings.llm_base_url or preset["base_url"] or "").strip() or None
    model = (os.environ.get("LLM_MODEL") or settings.llm_model or preset["model"] or "").strip()

    missing: list[str] = []
    problems: list[str] = []
    if not api_key:
        missing.append(preset["key_envs"][0])
        problems.append(f"the API key ({preset['key_envs'][0]})")
    if not base_url:
        missing.append("LLM_BASE_URL")
        problems.append("LLM_BASE_URL (required for the 'custom' provider)")
    if not model:
        missing.append("LLM_MODEL")
        problems.append("LLM_MODEL (required for the 'custom' provider)")

    if missing:
        message = (
            "The Genie AI is not configured. Missing: "
            + ", ".join(problems)
            + ". Set these in backend/.env or in your hosting environment and restart the backend. "
            "Example: LLM_PROVIDER=openai, LLM_API_KEY=..., LLM_MODEL=gpt-4.1-mini. "
            "Without an AI key, restaurant browsing, the cart and ordering pages still work."
        )
        return LLMConfig(
            provider=provider,
            api_key=api_key,
            model=model,
            base_url=base_url,
            configured=False,
            missing=missing,
            message=message,
        )

    logger.debug("LLM configured: provider=%s model=%s key_source=%s", provider, model, used_env)
    return LLMConfig(
        provider=provider,
        api_key=api_key,
        model=model,
        base_url=base_url,
        configured=True,
        missing=[],
        message=f"LLM configured: {provider} / {model}.",
    )


@dataclass
class StreamResult:
    """Accumulated output of one streamed chat completion."""

    content: str = ""
    tool_calls: list[dict[str, str]] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)
    finish_reason: str | None = None


class OpenAICompatLLM:
    """Streaming chat-completions client with tool calling."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self.client = AsyncOpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout=60.0,
            max_retries=1,
        )

    async def astream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None, result: StreamResult
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream one completion. Yields {"type": "token", "text": ...} and mutates `result`."""
        kwargs: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": settings.llm_temperature,
            "max_tokens": settings.llm_max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        try:
            stream = await self.client.chat.completions.create(**kwargs)
        except BadRequestError as exc:
            # Some OpenAI-compatible providers reject stream_options. Retry without it once.
            if "stream_options" in str(exc).lower() or "include_usage" in str(exc).lower():
                kwargs.pop("stream_options", None)
                stream = await self.client.chat.completions.create(**kwargs)
            else:
                raise

        tool_acc: dict[int, dict[str, str]] = {}
        try:
            async for chunk in stream:
                usage = getattr(chunk, "usage", None)
                if usage is not None:
                    prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
                    completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
                    result.usage = {
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "total_tokens": int(getattr(usage, "total_tokens", prompt_tokens + completion_tokens) or 0),
                    }
                choices = getattr(chunk, "choices", None) or []
                if not choices:
                    continue
                choice = choices[0]
                if getattr(choice, "finish_reason", None):
                    result.finish_reason = choice.finish_reason
                delta = getattr(choice, "delta", None)
                if delta is None:
                    continue
                text = getattr(delta, "content", None)
                if text:
                    result.content += text
                    yield {"type": "token", "text": text}
                for tc in getattr(delta, "tool_calls", None) or []:
                    idx = getattr(tc, "index", None)
                    if idx is None:
                        idx = len(tool_acc)
                    entry = tool_acc.setdefault(int(idx), {"id": "", "name": "", "arguments": ""})
                    tc_id = getattr(tc, "id", None)
                    if tc_id:
                        entry["id"] = tc_id
                    fn = getattr(tc, "function", None)
                    if fn is not None:
                        fn_name = getattr(fn, "name", None)
                        if fn_name and not entry["name"]:
                            entry["name"] = fn_name
                        fn_args = getattr(fn, "arguments", None)
                        if fn_args:
                            entry["arguments"] += fn_args
        finally:
            close = getattr(stream, "close", None)
            if close is not None:
                try:
                    await close()
                except Exception:  # pragma: no cover - best effort
                    pass

        calls: list[dict[str, str]] = []
        for idx in sorted(tool_acc):
            entry = tool_acc[idx]
            if not entry["name"]:
                continue
            calls.append(
                {
                    "id": entry["id"] or f"call_{idx}_{abs(hash(entry['name'])) % 10_000_000}",
                    "name": entry["name"],
                    "arguments": entry["arguments"] or "{}",
                }
            )
        result.tool_calls = calls


def friendly_llm_error(exc: Exception, config: LLMConfig) -> str:
    """Turn a provider error into a clear, non-leaky message."""
    if isinstance(exc, AuthenticationError):
        return (
            f"The AI provider ({config.provider}) rejected the API key. Check LLM_API_KEY / "
            f"{PROVIDER_PRESETS.get(config.provider, {}).get('key_envs', ['LLM_API_KEY'])[0]} and try again."
        )
    if isinstance(exc, RateLimitError):
        return "The AI provider rate-limited the request. Wait a few seconds and try again."
    if isinstance(exc, APITimeoutError):
        return f"The AI provider ({config.provider}) timed out. Try again."
    if isinstance(exc, BadRequestError):
        text = str(exc)
        if len(text) > 240:
            text = text[:240] + "..."
        return f"The AI provider rejected the request for model '{config.model}'. Check LLM_MODEL and provider settings. ({text})"
    if isinstance(exc, APIStatusError):
        return f"The AI provider returned HTTP {exc.status_code}. Try again later or check the provider configuration."
    name = type(exc).__name__
    if "Connection" in name or "Connect" in name:
        return f"Could not reach the AI provider at {config.base_url}. Check network access and LLM_BASE_URL."
    return f"The AI request failed ({name}). Check the backend logs and LLM settings."
