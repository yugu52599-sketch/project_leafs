"""OpenAI-compatible chat client + protocol-agnostic tool calling types.

Uniform tool/message format used by both ChatClient and AnthropicClient:
  tools:    [{"name": str, "description": str, "parameters": <JSON Schema>}]
  messages: [{"role": "user", "content": str}
             {"role": "assistant", "content": str, "tool_calls": [{"id","name","arguments"}]}
             {"role": "tool", "tool_call_id": str, "name": str, "content": str}]
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Iterator, Optional, Union

import requests

ImageInput = Optional[Union[str, list[str]]]


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict = field(default_factory=dict)


@dataclass
class ToolReply:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


def _tc_field(tc, key, default=None):
    if isinstance(tc, dict):
        return tc.get(key, default)
    return getattr(tc, key, default)


def to_openai_messages(messages: list[dict]) -> list[dict]:
    wire: list[dict] = []
    for m in messages:
        role = m.get("role", "user")
        if role == "assistant" and m.get("tool_calls"):
            calls = []
            for tc in m["tool_calls"]:
                args = _tc_field(tc, "arguments", {}) or {}
                calls.append(
                    {
                        "id": _tc_field(tc, "id", ""),
                        "type": "function",
                        "function": {
                            "name": _tc_field(tc, "name", ""),
                            "arguments": args if isinstance(args, str) else json.dumps(args, ensure_ascii=False),
                        },
                    }
                )
            wire.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": calls})
        elif role == "tool":
            wire.append(
                {"role": "tool", "tool_call_id": m.get("tool_call_id", ""), "content": m.get("content", "")}
            )
        else:
            wire.append({"role": role, "content": m.get("content", "")})
    return wire


def to_openai_tools(tools: list[dict]) -> list[dict]:
    return [{"type": "function", "function": t} for t in tools]


def _parse_openai_tool_calls(raw_calls) -> list[ToolCall]:
    out: list[ToolCall] = []
    for c in raw_calls or []:
        fn = c.get("function", {}) if isinstance(c, dict) else {}
        raw_args = fn.get("arguments", "{}")
        try:
            args = json.loads(raw_args or "{}")
        except (json.JSONDecodeError, TypeError):
            args = {}
        out.append(ToolCall(id=str(c.get("id", "")), name=str(fn.get("name", "")), arguments=args if isinstance(args, dict) else {}))
    return out


class ChatClient:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        system_prompt: str,
        reasoning_effort: str = "none",
        timeout: int = 120,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._system_prompt = system_prompt
        self._reasoning_effort = (reasoning_effort or "").strip().lower()
        self._timeout = timeout

    @property
    def system_prompt(self) -> str:
        """Current base system prompt (persona rebuilds update this)."""
        return self._system_prompt

    def _build_messages(
        self,
        user_text: str,
        image_data_url: ImageInput = None,
        history: Optional[list[dict[str, str]]] = None,
        system_prompt: Optional[str] = None,
    ) -> list[dict]:
        if image_data_url:
            urls = [image_data_url] if isinstance(image_data_url, str) else list(image_data_url)
            user_content = [{"type": "text", "text": user_text}]
            user_content.extend(
                {"type": "image_url", "image_url": {"url": url}} for url in urls if url
            )
        else:
            user_content = user_text

        sp = system_prompt if system_prompt is not None else self._system_prompt
        messages: list[dict] = []
        if sp:
            messages.append({"role": "system", "content": sp})
        if history:
            messages.extend(history)
        messages.append({"role": "user", "content": user_content})
        return messages

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}

    def _payload(self, messages: list[dict]) -> dict:
        payload = {"model": self._model, "messages": messages, "temperature": 0.4}
        if self._reasoning_effort:
            payload["reasoning_effort"] = self._reasoning_effort
        return payload

    def _endpoint(self) -> str:
        base = self._base_url.rstrip("/")
        if base.endswith("/v1"):
            return f"{base}/chat/completions"
        return f"{base}/v1/chat/completions"

    def _post(self, payload: dict, stream: bool = False):
        url = self._endpoint()
        resp = requests.post(url, headers=self._headers(), json=payload, timeout=self._timeout, stream=stream)
        if (
            resp.status_code == 400
            and "reasoning_effort" in (getattr(resp, "text", "") or "")
            and "reasoning_effort" in payload
        ):
            payload = {k: v for k, v in payload.items() if k != "reasoning_effort"}
            resp = requests.post(url, headers=self._headers(), json=payload, timeout=self._timeout, stream=stream)
        if not resp.ok:
            detail = ""
            try:
                detail = resp.text[:500]
            except Exception:
                pass
            print(f"[LLM] API返回详情: {detail}")
        resp.raise_for_status()
        return resp

    def reply(
        self,
        user_text: str,
        image_data_url: ImageInput = None,
        history: Optional[list[dict[str, str]]] = None,
        system_prompt: Optional[str] = None,
    ) -> str:
        messages = self._build_messages(user_text, image_data_url, history, system_prompt)
        resp = self._post(self._payload(messages))
        data = resp.json()
        content = data["choices"][0]["message"].get("content") or ""
        return content.strip()

    def reply_stream(
        self,
        user_text: str,
        image_data_url: ImageInput = None,
        history: Optional[list[dict[str, str]]] = None,
        system_prompt: Optional[str] = None,
    ) -> Iterator[str]:
        """Yield text chunks via SSE streaming."""
        messages = self._build_messages(user_text, image_data_url, history, system_prompt)
        payload = self._payload(messages)
        payload["stream"] = True
        resp = self._post(payload, stream=True)
        # Some providers omit charset on text/event-stream; requests would then
        # decode as ISO-8859-1 and garble UTF-8 Chinese chunks.
        try:
            resp.encoding = "utf-8"
        except Exception:  # noqa: BLE001
            pass
        try:
            for line in resp.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data: "):
                    continue
                data_str = line[6:]
                if data_str.strip() == "[DONE]":
                    break
                try:
                    data = json.loads(data_str)
                    choices = data.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {}) or {}
                    content = delta.get("content") or ""
                    if content:
                        yield content
                except (json.JSONDecodeError, KeyError, IndexError, AttributeError):
                    continue
        finally:
            close = getattr(resp, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass

    def chat_with_tools(self, messages: list[dict], tools: list[dict]) -> ToolReply:
        payload = self._payload(to_openai_messages(messages))
        if tools:
            payload["tools"] = to_openai_tools(tools)
            payload["tool_choice"] = "auto"
        resp = self._post(payload)
        msg = resp.json()["choices"][0]["message"]
        return ToolReply(
            content=(msg.get("content") or "").strip(),
            tool_calls=_parse_openai_tool_calls(msg.get("tool_calls")),
        )
