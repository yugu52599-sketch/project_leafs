"""Build an LLM client from a ProviderProfile and probe its capabilities."""

from __future__ import annotations

from src.llm_anthropic import AnthropicClient
from src.llm_client import ChatClient
from src.providers import ProviderProfile

_PIXEL_URL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)

_PROBE_TOOLS = [
    {
        "name": "ping",
        "description": "Ping back",
        "parameters": {"type": "object", "properties": {"x": {"type": "string"}}},
    }
]


def _profile_model(profile: ProviderProfile, model: str) -> str:
    if model:
        return model
    models = profile.models or {}
    for key in ("chat", "fast", "agent", "vision"):
        if models.get(key):
            return models[key]
    return ""


def create_client(
    profile: ProviderProfile,
    *,
    model: str = "",
    system_prompt: str = "",
    reasoning_effort: str | None = None,
    timeout: int | None = None,
) -> ChatClient | AnthropicClient:
    resolved_model = _profile_model(profile, model)
    extra_kwargs = {"timeout": timeout} if timeout is not None else {}
    if profile.protocol == "anthropic_messages":
        return AnthropicClient(
            profile.api_key, profile.base_url, resolved_model, system_prompt, **extra_kwargs
        )
    if reasoning_effort is not None:
        effort = reasoning_effort
    elif isinstance(profile.extra, dict) and "reasoning_effort" in profile.extra:
        effort = str(profile.extra.get("reasoning_effort") or "")
    else:
        effort = "none"
    return ChatClient(
        profile.api_key,
        profile.base_url,
        resolved_model,
        system_prompt,
        reasoning_effort=effort,
        **extra_kwargs,
    )


def probe_capabilities(profile: ProviderProfile) -> dict[str, bool]:
    caps = {"chat": False, "stream": False, "vision": False, "tools": False}
    try:
        client = create_client(profile, timeout=15)
    except Exception:
        return caps
    try:
        client.reply("ping")
        caps["chat"] = True
    except Exception:
        pass
    try:
        for _ in client.reply_stream("ping"):
            break
        caps["stream"] = True
    except Exception:
        pass
    try:
        client.reply("describe this pixel in one word", image_data_url=_PIXEL_URL)
        caps["vision"] = True
    except Exception:
        pass
    try:
        client.chat_with_tools([{"role": "user", "content": "call ping"}], _PROBE_TOOLS)
        caps["tools"] = True
    except Exception:
        pass
    return caps
