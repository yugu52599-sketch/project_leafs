"""LLM provider profiles (cc-switch style) stored in runtime/providers.json."""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

PURPOSES = ("chat", "agent", "vision", "summary")

TEMPLATES: dict[str, dict] = {
    "deepseek_openai": {
        "name": "DeepSeek (OpenAI 兼容)",
        "protocol": "openai_chat",
        "base_url": "https://api.deepseek.com",
        "models": {"chat": "deepseek-flash", "agent": "deepseek-flash", "vision": "deepseek-flash", "fast": "deepseek-flash"},
    },
    "deepseek_anthropic": {
        "name": "DeepSeek (Anthropic 兼容)",
        "protocol": "anthropic_messages",
        "base_url": "https://api.deepseek.com/anthropic",
        "models": {"chat": "deepseek-flash", "agent": "deepseek-flash", "vision": "deepseek-flash", "fast": "deepseek-flash"},
    },
    "anthropic": {
        "name": "Anthropic",
        "protocol": "anthropic_messages",
        "base_url": "https://api.anthropic.com",
        "models": {"chat": "claude-sonnet-4-6", "agent": "claude-opus-4-8", "vision": "claude-sonnet-4-6", "fast": "claude-haiku-4-5-20251001"},
    },
    "openai": {
        "name": "OpenAI",
        "protocol": "openai_chat",
        "base_url": "https://api.openai.com",
        "models": {"chat": "gpt-4.1-mini", "agent": "gpt-4.1", "vision": "gpt-4.1-mini", "fast": "gpt-4.1-mini"},
    },
}


@dataclass
class ProviderProfile:
    id: str
    name: str = ""
    protocol: str = "openai_chat"
    base_url: str = ""
    api_key: str = ""
    models: dict[str, str] = field(default_factory=dict)
    capabilities: dict[str, bool] = field(default_factory=dict)
    extra: dict = field(default_factory=dict)


class ProviderStore:
    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._profiles: list[ProviderProfile] = []
        self._active: dict[str, str] = {}
        self._corrupt = False

    def load(self) -> None:
        self._profiles = []
        self._active = {}
        self._corrupt = False
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            self._corrupt = True
            print(f"[供应商] 读取 {self._path} 失败：{exc}（将保留原文件备份）")
            return
        if not isinstance(data, dict):
            self._corrupt = True
            print(f"[供应商] {self._path} 格式不对（应为 JSON 对象），已忽略。")
            return
        raw_profiles = data.get("profiles", [])
        if not isinstance(raw_profiles, list):
            raw_profiles = []
        for item in raw_profiles:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            models = item.get("models", {})
            capabilities = item.get("capabilities", {})
            extra = item.get("extra", {})
            self._profiles.append(
                ProviderProfile(
                    id=str(item["id"]),
                    name=str(item.get("name", "")),
                    protocol=str(item.get("protocol", "openai_chat")),
                    base_url=str(item.get("base_url", "")).rstrip("/"),
                    api_key=str(item.get("api_key", "")),
                    models={str(k): str(v) for k, v in models.items() if v} if isinstance(models, dict) else {},
                    capabilities={str(k): bool(v) for k, v in capabilities.items()} if isinstance(capabilities, dict) else {},
                    extra=dict(extra) if isinstance(extra, dict) else {},
                )
            )
        active = data.get("active", {})
        if isinstance(active, dict):
            self._active = {str(k): str(v) for k, v in active.items() if v}

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "active": self._active,
            "profiles": [asdict(p) for p in self._profiles],
        }
        tmp = self._path.with_name(f"{self._path.name}.{os.getpid()}.tmp")
        # providers.json holds API keys: create the temp file owner-only (0o600)
        # and replace atomically.
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(tmp, flags, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, self._path)
        except OSError:
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self._path)

    def profiles(self) -> list[ProviderProfile]:
        return list(self._profiles)

    def get(self, pid: str) -> ProviderProfile | None:
        for p in self._profiles:
            if p.id == pid:
                return p
        return None

    def upsert(self, profile: ProviderProfile) -> None:
        for i, p in enumerate(self._profiles):
            if p.id == profile.id:
                self._profiles[i] = profile
                self.save()
                return
        self._profiles.append(profile)
        self.save()

    def delete(self, pid: str) -> bool:
        before = len(self._profiles)
        self._profiles = [p for p in self._profiles if p.id != pid]
        if len(self._profiles) == before:
            return False
        for purpose, active_id in list(self._active.items()):
            if active_id == pid:
                del self._active[purpose]
        self.save()
        return True

    def active(self, purpose: str) -> ProviderProfile | None:
        pid = self._active.get(purpose)
        if pid:
            found = self.get(pid)
            if found is not None:
                return found
        if purpose != "chat":
            fallback = self._active.get("chat")
            if fallback:
                found = self.get(fallback)
                if found is not None:
                    return found
        if self._profiles:
            return self._profiles[0]
        return None

    def set_active(self, purpose: str, pid: str) -> None:
        if self.get(pid) is None:
            raise KeyError(f"unknown provider profile: {pid}")
        self._active[purpose] = pid
        self.save()

    def ensure_from_env(self, api_key: str, base_url: str, model: str) -> None:
        if self._profiles:
            return
        if self._corrupt and self._path.exists():
            # Keep a copy of the unreadable file before replacing it with a fresh default.
            backup = self._path.with_name(self._path.name + ".bak")
            try:
                if not backup.exists():
                    backup.write_bytes(self._path.read_bytes())
            except OSError:
                pass
        self._profiles.append(
            ProviderProfile(
                id="default",
                name="默认 (来自 .env)",
                protocol="openai_chat",
                base_url=base_url.rstrip("/"),
                api_key=api_key,
                models={"chat": model, "agent": model, "vision": model, "fast": model},
            )
        )
        self._active = {purpose: "default" for purpose in PURPOSES}
        self.save()


def new_profile_id() -> str:
    return uuid.uuid4().hex[:8]
