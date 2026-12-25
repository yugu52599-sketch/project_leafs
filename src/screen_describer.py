"""Send a screenshot to a vision-capable LLM and get back a text description.

Supports DashScope native API (default) and OpenAI-compatible endpoints.
"""

from base64 import b64encode
from pathlib import Path

import requests


class ScreenDescriber:
    """Calls a vision model to describe what's on screen."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "",
        model: str = "qwen-vl-flash",
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/") if base_url else ""
        self._model = model
        # Detect DashScope native API vs OpenAI-compatible
        self._is_dashscope = "dashscope.aliyuncs.com" in self._base_url

    def describe(self, image_path: Path) -> str:
        if not image_path.exists():
            return ""

        b64 = b64encode(image_path.read_bytes()).decode("ascii")

        if self._is_dashscope:
            return self._describe_dashscope(b64)
        return self._describe_openai(b64)

    # ── DashScope native API ──────────────────────────────

    def _describe_dashscope(self, b64: str) -> str:
        url = (
            "https://dashscope.aliyuncs.com/api/v1/services/aigc/"
            "multimodal-generation/generation"
        )
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        prompt_text = (
            "请全面描述这张截图，帮助一个AI角色理解用户屏幕上的一切。用中文，4-8句话。"
            "\n\n"
            "包含以下所有方面：\n"
            "1. 外观：画面整体布局、颜色、风格。"
            "如果有人物/角色形象，描述外貌特征（发色、服装、表情等）。\n"
            "2. 身份：识别画面上的人或角色是谁"
            "（如：这是若叶睦的Live2D形象、这是某个主播的直播间）。\n"
            "3. 事件/活动：用户在干什么——在看视频？写代码？聊天？调试程序？"
            "概括当前任务和上下文。\n"
            "4. 关键信息：应用名称、网页标题、终端输出、聊天文字、代码等"
            "——摘录重要的原文内容。\n\n"
            "目标：让读到描述的人既知道画面长什么样，"
            "又知道谁在上面、在发生什么事——就像亲眼看到并理解了这个屏幕。"
        )

        payload = {
            "model": self._model,
            "input": {
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"image": f"data:image/png;base64,{b64}"},
                            {"text": prompt_text},
                        ],
                    }
                ]
            },
            "parameters": {"max_tokens": 300},
        }

        for attempt in (1, 2):
            try:
                resp = requests.post(url, headers=headers, json=payload, timeout=90)
                resp.raise_for_status()
                data = resp.json()
                output = data.get("output", {})
                choices = output.get("choices", [])
                if choices:
                    content = choices[0].get("message", {}).get("content", "")
                    if isinstance(content, list):
                        parts = [p.get("text", "") for p in content if isinstance(p, dict)]
                        return "".join(parts).strip()
                    return str(content).strip()
                return ""
            except Exception as exc:
                if attempt == 1:
                    continue  # retry once
                detail = ""
                try:
                    detail = exc.response.text[:300] if hasattr(exc, "response") else ""
                except Exception:
                    pass
                print(f"[屏幕理解] DashScope请求失败: {exc}")
                if detail:
                    print(f"[屏幕理解] 返回详情: {detail}")
                return ""

    # ── OpenAI-compatible API ─────────────────────────────

    def _describe_openai(self, b64: str) -> str:
        data_url = f"data:image/png;base64,{b64}"

        prompt_text = (
            "请全面描述这张截图，帮助一个AI角色理解用户屏幕上的一切。用中文，4-8句话。"
            "\n\n"
            "包含以下所有方面：\n"
            "1. 外观：画面整体布局、颜色、风格。"
            "如果有人物/角色形象，描述外貌特征（发色、服装、表情等）。\n"
            "2. 身份：识别画面上的人或角色是谁"
            "（如：这是若叶睦的Live2D形象、这是某个主播的直播间）。\n"
            "3. 事件/活动：用户在干什么——在看视频？写代码？聊天？调试程序？"
            "概括当前任务和上下文。\n"
            "4. 关键信息：应用名称、网页标题、终端输出、聊天文字、代码等"
            "——摘录重要的原文内容。\n\n"
            "目标：让读到描述的人既知道画面长什么样，"
            "又知道谁在上面、在发生什么事——就像亲眼看到并理解了这个屏幕。"
        )

        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": data_url}},
                    {"type": "text", "text": prompt_text},
                ],
            }
        ]

        url = f"{self._base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        payload = {
            "model": self._model,
            "messages": messages,
            "max_tokens": 300,
            "temperature": 0.3,
        }

        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=60)
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return content.strip()
        except Exception as exc:
            print(f"[屏幕理解] OpenAI兼容请求失败: {exc}")
            return ""
