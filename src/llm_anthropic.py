"""Anthropic Messages API client (POST /v1/messages, SSE streaming, tool use)."""

from __future__ import annotations

import json
from typing import Iterator, Optional

import requests

from src.llm_client import ImageInput, ToolCall, ToolReply, _tc_field


def _split_data_url(url: str) -> tuple[str, str]:
    """Return (media_type, base64_data) from a data URL."""
    if not url.startswith("data:"):
        return "image/jpeg", url
    header, _, data = url.partition(",")
    media_type = header[5:].split(";")[0] or "image/jpeg"
    return media_type, data


def _image_blocks(image_data_url: ImageInput) -> list[dict]:
    if not image_data_url:
        return []
    urls = [image_data_url] if isinstance(image_data_url, str) else list(image_data_url)
    blocks = []
    for url in urls:
        if not url:
            continue
        media_type, data = _split_data_url(url)
        blocks.append(
            {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}}
        )
    return blocks


def to_anthropic_tools(tools: list[dict]) -> list[dict]:
    return [
        {
            "name": t["name"],
            "description": t.get("description", ""),
            "input_schema": t.get("parameters", {"type": "object", "properties": {}}),
        }
        for t in tools
    ]


def extract_system_text(messages: list[dict]) -> str:
    parts = [str(m.get("content", "")).strip() for m in messages if m.get("role") == "system"]
    return "\n\n".join(p for p in parts if p)


def to_anthropic_messages(messages: list[dict]) -> list[dict]:
    out: list[dict] = []
    i = 0
    while i < len(messages):
        m = messages[i]
        role = m.get("role", "user")
        if role == "system":
            i += 1
            continue
        if role == "tool":
            blocks = []
            while i < len(messages) and messages[i].get("role") == "tool":
                tm = messages[i]
                blocks.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": tm.get("tool_call_id", ""),
                        "content": tm.get("content", ""),
                    }
                )
                i += 1
            out.append({"role": "user", "content": blocks})
            continue
        if role == "assistant" and m.get("tool_calls"):
            blocks = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            for tc in m["tool_calls"]:
                args = _tc_field(tc, "arguments", {}) or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": _tc_field(tc, "id", ""),
                        "name": _tc_field(tc, "name", ""),
                        "input": args if isinstance(args, dict) else {},
                    }
                )
            out.append({"role": "assistant", "content": blocks})
            i += 1
            continue
        content = m.get("content", "")
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        new_role = "assistant" if role == "assistant" else "user"
        if out and out[-1]["role"] == new_role and isinstance(out[-1]["content"], list) and isinstance(content, list):
            out[-1]["content"] = out[-1]["content"] + content
        else:
            out.append({"role": new_role, "content": content})
        i += 1
    return out


def _parse_tool_use(content) -> tuple[str, list[ToolCall]]:
    texts: list[str] = []
    calls: list[ToolCall] = []
    for block in content or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text":
            texts.append(block.get("text", ""))
        elif block.get("type") == "tool_use":
            calls.append(
                ToolCall(
                    id=str(block.get("id", "")),
                    name=str(block.get("name", "")),
                    arguments=block.get("input") if isinstance(block.get("input"), dict) else {},
                )
            )
    return "\n".join(t for t in texts if t).strip(), calls


class AnthropicClient:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        system_prompt: str,
        max_tokens: int = 1024,
        timeout: int = 120,
    ) -> None:
        self._api_key = api_key
        self._base_url = (base_url or "https://api.anthropic.com").rstrip("/")
        self._model = model
        self._system_prompt = system_prompt
        self._max_tokens = max_tokens
        self._timeout = timeout

    @property
    def system_prompt(self) -> str:
        return self._system_prompt

    def _headers(self) -> dict:
        return {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

    def _endpoint(self) -> str:
        base = self._base_url.rstrip("/")
        if base.endswith("/v1"):
            return f"{base}/messages"
        return f"{base}/v1/messages"

    def _post(self, payload: dict, stream: bool = False):
        url = self._endpoint()
        resp = requests.post(url, headers=self._headers(), json=payload, timeout=self._timeout, stream=stream)
        if not resp.ok:
            detail = ""
            try:
                detail = resp.text[:500]
            except Exception:
                pass
            print(f"[LLM] Anthropic API返回详情: {detail}")
        resp.raise_for_status()
        return resp

    def _build_messages(
        self,
        user_text: str,
        image_data_url: ImageInput = None,
        history: Optional[list[dict[str, str]]] = None,
    ) -> list[dict]:
        blocks = [{"type": "text", "text": user_text}] + _image_blocks(image_data_url)
        msgs: list[dict] = []
        for item in history or []:
            role = item.get("role", "user")
            msgs.append({"role": role if role in ("user", "assistant") else "user", "content": str(item.get("content", ""))})
        msgs.append({"role": "user", "content": blocks})
        return msgs

    def _base_payload(self, messages: list[dict], system_prompt: Optional[str] = None) -> dict:
        sp = system_prompt if system_prompt is not None else self._system_prompt
        payload: dict = {"model": self._model, "max_tokens": self._max_tokens, "messages": messages}
        if sp:
            payload["system"] = sp
        return payload

    def reply(
        self,
        user_text: str,
        image_data_url: ImageInput = None,
        history: Optional[list[dict[str, str]]] = None,
        system_prompt: Optional[str] = None,
    ) -> str:
        payload = self._base_payload(self._build_messages(user_text, image_data_url, history), system_prompt)
        data = self._post(payload).json()
        text, _calls = _parse_tool_use(data.get("content"))
        return text

    def reply_stream(
        self,
        user_text: str,
        image_data_url: ImageInput = None,
        history: Optional[list[dict[str, str]]] = None,
        system_prompt: Optional[str] = None,
    ) -> Iterator[str]:
        payload = self._base_payload(self._build_messages(user_text, image_data_url, history), system_prompt)
        payload["stream"] = True
        resp = self._post(payload, stream=True)
        try:
            resp.encoding = "utf-8"
        except Exception:  # noqa: BLE001
            pass
        try:
            for line in resp.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data: "):
                    continue
                data_str = line[6:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    data = json.loads(data_str)
                    if data.get("type") == "content_block_delta":
                        delta = data.get("delta", {}) or {}
                        text = delta.get("text") or ""
                        if text:
                            yield text
                except (json.JSONDecodeError, AttributeError):
                    continue
        finally:
            close = getattr(resp, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass

    def chat_with_tools(self, messages: list[dict], tools: list[dict]) -> ToolReply:
        payload = self._base_payload(to_anthropic_messages(messages))
        sys_extra = extract_system_text(messages)
        if sys_extra:
            base_sys = payload.get("system", "")
            payload["system"] = (base_sys + "\n\n" + sys_extra).strip() if base_sys else sys_extra
        if tools:
            payload["tools"] = to_anthropic_tools(tools)
        data = self._post(payload).json()
        text, calls = _parse_tool_use(data.get("content"))
        return ToolReply(content=text, tool_calls=calls)
