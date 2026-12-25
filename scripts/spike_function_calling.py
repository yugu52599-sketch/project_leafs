"""Spike: verify deepseek-flash function calling reliability (throwaway probe)."""
import json
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    load_dotenv(dotenv_path=str(ROOT / ".env"), encoding="utf-8-sig")
    key = os.getenv("OPENAI_API_KEY", "")
    base = os.getenv("OPENAI_BASE_URL", "https://api.deepseek.com").rstrip("/")
    model = os.getenv("OPENAI_MODEL", "deepseek-flash")
    url = f"{base}/v1/chat/completions"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    tools = [
        {
            "type": "function",
            "function": {
                "name": "add",
                "description": "Add two integers",
                "parameters": {
                    "type": "object",
                    "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
                    "required": ["a", "b"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_time",
                "description": "Get current time string",
                "parameters": {"type": "object", "properties": {}},
            },
        },
    ]
    messages = [
        {"role": "system", "content": "You are a tool-using assistant. Call tools to answer."},
        {
            "role": "user",
            "content": "What is 2+3? Use the add tool, then also call get_time, then answer briefly.",
        },
    ]
    rounds_ok = []
    for rnd in range(5):
        payload = {
            "model": model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "reasoning_effort": "none",
        }
        r = requests.post(url, headers=headers, json=payload, timeout=90)
        if r.status_code >= 400:
            print("HTTP", r.status_code, r.text[:300])
            rounds_ok.append(False)
            break
        msg = r.json()["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        print(
            f"round {rnd}: content={str(msg.get('content', ''))[:60]!r} "
            f"tool_calls={[(c['function']['name'], c['function']['arguments']) for c in calls]}"
        )
        if not calls:
            rounds_ok.append(bool(msg.get("content")))
            break
        messages.append(
            {"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls}
        )
        for c in calls:
            name = c["function"]["name"]
            try:
                args = json.loads(c["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            if name == "add":
                out = str(args.get("a", 0) + args.get("b", 0))
            elif name == "get_time":
                out = "2026-12-26 12:00"
            else:
                out = "unknown tool"
            print("  ->", name, args, "=", out)
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": out})
        rounds_ok.append(True)
    stable = bool(rounds_ok) and all(rounds_ok)
    print("RESULT:", "stable" if stable else "CHECK")
    return 0 if stable else 1


if __name__ == "__main__":
    sys.exit(main())
