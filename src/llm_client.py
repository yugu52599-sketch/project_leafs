from typing import Iterator, Optional, Union

import requests

ImageInput = Optional[Union[str, list[str]]]


class ChatClient:
    def __init__(self, api_key: str, base_url: str, model: str, system_prompt: str) -> None:
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._system_prompt = system_prompt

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
        # Accept one data URL or several (e.g. multiple group images).
        if image_data_url:
            urls = (
                [image_data_url]
                if isinstance(image_data_url, str)
                else list(image_data_url)
            )
            user_content = [{"type": "text", "text": user_text}]
            user_content.extend(
                {"type": "image_url", "image_url": {"url": url}}
                for url in urls
                if url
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

    def reply(
        self,
        user_text: str,
        image_data_url: ImageInput = None,
        history: Optional[list[dict[str, str]]] = None,
        system_prompt: Optional[str] = None,
    ) -> str:
        url = f"{self._base_url}/v1/chat/completions"
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        messages = self._build_messages(user_text, image_data_url, history, system_prompt)
        payload = {"model": self._model, "messages": messages, "temperature": 0.4}

        response = requests.post(url, headers=headers, json=payload, timeout=120)
        if not response.ok:
            detail = ""
            try:
                detail = response.text[:500]
            except Exception:
                pass
            print(f"[LLM] API返回详情: {detail}")
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"].strip()

    def reply_stream(
        self,
        user_text: str,
        image_data_url: ImageInput = None,
        history: Optional[list[dict[str, str]]] = None,
        system_prompt: Optional[str] = None,
    ) -> Iterator[str]:
        """Yield text chunks via SSE streaming."""
        url = f"{self._base_url}/v1/chat/completions"
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        messages = self._build_messages(user_text, image_data_url, history, system_prompt)
        payload = {
            "model": self._model,
            "messages": messages,
            "temperature": 0.4,
            "stream": True,
        }

        response = requests.post(url, headers=headers, json=payload, timeout=120, stream=True)
        if not response.ok:
            detail = ""
            try:
                detail = response.text[:500]
            except Exception:
                pass
            print(f"[LLM] API返回详情: {detail}")
        response.raise_for_status()

        for line in response.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data: "):
                continue
            data_str = line[6:]  # strip "data: " prefix
            if data_str.strip() == "[DONE]":
                break
            try:
                import json

                data = json.loads(data_str)
                delta = data["choices"][0].get("delta", {})
                content = delta.get("content", "")
                if content:
                    yield content
            except (json.JSONDecodeError, KeyError, IndexError):
                continue
