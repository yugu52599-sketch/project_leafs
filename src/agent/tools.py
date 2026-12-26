"""Minimal agent tool set with a workspace path guard.

All file paths given to tools are resolved inside ``workspace``; escaping the
workspace raises :class:`PathEscapeError` (turned into ``ok=False`` by
:func:`execute_tool`).
"""

from __future__ import annotations

import fnmatch
import html
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

MAX_OUTPUT_CHARS = 16 * 1024
GREP_MAX_LINES = 200
SKIP_DIRS = {
    ".venv",
    "venv",
    ".git",
    "__pycache__",
    "runtime",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
    ".idea",
    ".vscode",
    ".tox",
    "dist",
    "build",
}

# Files the agent must never read/edit through its tools (secrets, runtime state).
_SENSITIVE_FILE_NAMES = {"providers.json", "bot_commands.jsonl"}
_SENSITIVE_SUFFIXES = (".pem", ".key", ".pfx", ".p12")


def _is_sensitive_path(workspace: Path, target: Path) -> bool:
    try:
        rel = Path(target).resolve().relative_to(Path(workspace).resolve())
    except (OSError, ValueError):
        return True
    name = Path(target).name.lower()
    if name == ".env" or name.startswith(".env."):
        return True
    if name in _SENSITIVE_FILE_NAMES or Path(target).suffix.lower() in _SENSITIVE_SUFFIXES:
        return True
    return any(part.lower() == "runtime" for part in rel.parts)


@dataclass
class ToolResult:
    ok: bool
    output: str
    error: str = ""


class PathEscapeError(Exception):
    """Raised when a path resolves outside the workspace."""


def resolve_in_workspace(workspace: Path, path: str) -> Path:
    """Resolve ``path`` (relative to ``workspace`` or absolute) and ensure it
    stays inside ``workspace``. Raises :class:`PathEscapeError` otherwise."""
    ws = Path(workspace).resolve()
    raw = Path(str(path)) if str(path) != "" else Path(".")
    candidate = raw.resolve() if raw.is_absolute() else (ws / raw).resolve()
    try:
        candidate.relative_to(ws)
    except ValueError:
        raise PathEscapeError(f"path escapes workspace: {path}") from None
    return candidate


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...[truncated: output exceeded 16KB]"


def _require(args: dict, key: str):
    if key not in args or args[key] is None:
        raise ValueError(f"missing required argument: {key}")
    return args[key]


def _to_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Tool schemas (OpenAI function-calling style)
# ---------------------------------------------------------------------------

TOOL_SPECS: list[dict] = [
    {
        "name": "read_file",
        "description": (
            "Read a text file inside the workspace. Returns lines starting at "
            "the 0-based line offset, up to limit lines."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path inside the workspace."},
                "offset": {
                    "type": "integer",
                    "description": "0-based line offset to start reading from.",
                    "default": 0,
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of lines to return.",
                    "default": 4000,
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Create or overwrite a text file inside the workspace (parent folders are created).",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path inside the workspace."},
                "content": {"type": "string", "description": "Full new file content."},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "edit_file",
        "description": (
            "Replace text in a file. `old` must occur exactly once in the file; "
            "otherwise the edit fails."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "File path inside the workspace."},
                "old": {"type": "string", "description": "Exact existing text to replace (must be unique)."},
                "new": {"type": "string", "description": "Replacement text."},
            },
            "required": ["path", "old", "new"],
        },
    },
    {
        "name": "list_dir",
        "description": "List files and folders inside a workspace directory.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Directory path inside the workspace.",
                    "default": ".",
                },
            },
            "required": [],
        },
    },
    {
        "name": "grep",
        "description": (
            "Search files in the workspace with a regular expression. Returns "
            "matching lines as path:line: text (at most 200 lines)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Python regular expression."},
                "path": {
                    "type": "string",
                    "description": "Directory or file to search.",
                    "default": ".",
                },
                "glob": {
                    "type": "string",
                    "description": "Optional filename glob filter, e.g. *.py.",
                },
            },
            "required": ["pattern"],
        },
    },
    {
        "name": "run_command",
        "description": "Run a PowerShell command with the workspace as working directory.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "PowerShell command line."},
                "cwd": {
                    "type": "string",
                    "description": "Optional working directory inside the workspace.",
                },
                "timeout": {
                    "type": "integer",
                    "description": "Timeout in seconds.",
                    "default": 120,
                },
            },
            "required": ["command"],
        },
    },
    {
        "name": "web_fetch",
        "description": "Fetch a URL over HTTP(S) and return its text content (HTML tags stripped).",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Absolute http(s) URL."},
                "timeout": {
                    "type": "integer",
                    "description": "Timeout in seconds.",
                    "default": 15,
                },
            },
            "required": ["url"],
        },
    },
]


# ---------------------------------------------------------------------------
# Individual tool implementations
# ---------------------------------------------------------------------------


def _read_file(workspace: Path, args: dict) -> ToolResult:
    path_arg = _require(args, "path")
    target = resolve_in_workspace(workspace, str(path_arg))
    if _is_sensitive_path(workspace, target):
        return ToolResult(False, "", f"path not allowed: {path_arg}")
    if not target.exists():
        return ToolResult(False, "", f"file not found: {path_arg}")
    if target.is_dir():
        return ToolResult(False, "", f"not a file: {path_arg}")
    text = target.read_text(encoding="utf-8", errors="replace")
    offset = max(0, _to_int(args.get("offset", 0), 0))
    limit = max(1, _to_int(args.get("limit", 4000), 4000))
    lines = text.splitlines()
    return ToolResult(True, _truncate("\n".join(lines[offset : offset + limit])))


def _write_file(workspace: Path, args: dict) -> ToolResult:
    path_arg = _require(args, "path")
    content = _require(args, "content")
    target = resolve_in_workspace(workspace, str(path_arg))
    if _is_sensitive_path(workspace, target):
        return ToolResult(False, "", f"path not allowed: {path_arg}")
    if target.is_dir():
        return ToolResult(False, "", f"is a directory: {path_arg}")
    content_str = content if isinstance(content, str) else str(content)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content_str, encoding="utf-8")
    return ToolResult(True, f"wrote {len(content_str)} chars to {path_arg}")


def _edit_file(workspace: Path, args: dict) -> ToolResult:
    path_arg = _require(args, "path")
    old = _require(args, "old")
    new = _require(args, "new")
    if not isinstance(old, str) or not isinstance(new, str):
        raise ValueError("old and new must be strings")
    if old == "":
        return ToolResult(False, "", "old text must not be empty")
    target = resolve_in_workspace(workspace, str(path_arg))
    if _is_sensitive_path(workspace, target):
        return ToolResult(False, "", f"path not allowed: {path_arg}")
    if not target.is_file():
        return ToolResult(False, "", f"file not found: {path_arg}")
    text = target.read_text(encoding="utf-8", errors="replace")
    count = text.count(old)
    if count == 0:
        return ToolResult(False, "", "old text not found in file")
    if count > 1:
        return ToolResult(False, "", f"old text is not unique ({count} matches)")
    target.write_text(text.replace(old, new, 1), encoding="utf-8")
    return ToolResult(True, f"edited {path_arg}")


def _list_dir(workspace: Path, args: dict) -> ToolResult:
    path_arg = args.get("path") or "."
    target = resolve_in_workspace(workspace, str(path_arg))
    if not target.is_dir():
        return ToolResult(False, "", f"not a directory: {path_arg}")
    entries = sorted(target.iterdir(), key=lambda p: p.name.lower())
    lines = [entry.name + ("/" if entry.is_dir() else "") for entry in entries]
    return ToolResult(True, _truncate("\n".join(lines)))


def _grep(workspace: Path, args: dict) -> ToolResult:
    pattern = _require(args, "pattern")
    if not isinstance(pattern, str):
        raise ValueError("pattern must be a string")
    try:
        rx = re.compile(pattern)
    except re.error as exc:
        return ToolResult(False, "", f"invalid regex: {exc}")
    ws = Path(workspace).resolve()
    base = resolve_in_workspace(workspace, str(args.get("path") or "."))
    if _is_sensitive_path(workspace, base):
        return ToolResult(False, "", f"path not allowed: {args.get('path')}")
    if not base.exists():
        return ToolResult(False, "", f"path not found: {args.get('path')}")
    glob = args.get("glob") or None

    files: list[Path] = []
    if base.is_file():
        files = [base]
    else:
        for root, dirs, filenames in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for filename in sorted(filenames):
                candidate = Path(root) / filename
                if _is_sensitive_path(ws, candidate):
                    continue
                files.append(candidate)

    matches: list[str] = []
    truncated = False
    for file_path in files:
        try:
            rel = file_path.relative_to(ws).as_posix()
        except ValueError:
            rel = file_path.as_posix()
        if glob and not (
            fnmatch.fnmatch(file_path.name, glob) or fnmatch.fnmatch(rel, glob)
        ):
            continue
        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as fh:
                for lineno, line in enumerate(fh, 1):
                    if rx.search(line):
                        matches.append(f"{rel}:{lineno}: {line.rstrip()}")
                        if len(matches) >= GREP_MAX_LINES:
                            truncated = True
                            break
        except OSError:
            continue
        if truncated:
            break

    output = "\n".join(matches)
    if truncated:
        output += f"\n... (truncated at {GREP_MAX_LINES} results)"
    return ToolResult(True, _truncate(output))


def _decode_output(data: bytes) -> str:
    if not data:
        return ""
    for encoding in ("utf-8", "gbk", "mbcs"):
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


def run_command(workspace: Path, command: str, timeout: int = 120) -> ToolResult:
    """Run ``command`` via PowerShell with cwd=workspace."""
    cwd = str(Path(workspace).resolve())
    kwargs: dict = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            cwd=cwd,
            capture_output=True,
            timeout=timeout,
            **kwargs,
        )
    except subprocess.TimeoutExpired:
        return ToolResult(False, "", f"command timeout after {timeout}s")
    except Exception as exc:  # noqa: BLE001 - report any launch failure as tool error
        return ToolResult(False, "", f"{type(exc).__name__}: {exc}")

    stdout = _decode_output(proc.stdout or b"")
    stderr = _decode_output(proc.stderr or b"")
    output = stdout
    if stderr.strip():
        output = f"{output}\n{stderr}" if output and not output.endswith("\n") else output + stderr
    output = _truncate(output)

    if proc.returncode != 0:
        err = f"exit code {proc.returncode}"
        if stderr.strip():
            err += f": {_truncate(stderr.strip(), 2000)}"
        return ToolResult(False, output, err)
    return ToolResult(True, output)


def _strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style|noscript)\b[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<!--.*?-->", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def _web_host_is_private(host: str) -> bool:
    """True for localhost / private / link-local / non-global addresses (SSRF guard)."""
    import ipaddress
    import socket

    h = (host or "").strip().lower().strip("[]").rstrip(".")
    if not h:
        return True
    if h == "localhost" or h.endswith((".local", ".internal", ".localhost")):
        return True
    try:
        return not ipaddress.ip_address(h).is_global
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(h, None)
    except OSError:
        return False
    for info in infos:
        try:
            if not ipaddress.ip_address(info[4][0]).is_global:
                return True
        except (ValueError, IndexError):
            continue
    return False


def _web_fetch(workspace: Path, args: dict) -> ToolResult:
    from urllib.parse import urlparse

    url = _require(args, "url")
    if not isinstance(url, str) or not re.match(r"^https?://", url, re.IGNORECASE):
        return ToolResult(False, "", "url must start with http:// or https://")
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return ToolResult(False, "", "invalid url")
    if _web_host_is_private(parsed.hostname):
        return ToolResult(False, "", "fetch blocked: local/private address not allowed")
    timeout = max(1, min(60, _to_int(args.get("timeout", 15), 15)))
    try:
        import requests

        with requests.get(
            url,
            timeout=timeout,
            headers={"User-Agent": "Mozilla/5.0 (ProjectLeaf Agent)"},
            stream=True,
        ) as response:
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "") or ""
            raw = b""
            for chunk in response.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                raw += chunk
                if len(raw) >= 512 * 1024:
                    raw = raw[: 512 * 1024]
                    break
            encoding = getattr(response, "encoding", None) or "utf-8"
            text = raw.decode(encoding, errors="replace")
    except Exception as exc:  # noqa: BLE001 - network errors become tool errors
        return ToolResult(False, "", f"fetch failed: {type(exc).__name__}: {exc}")

    if "html" in content_type.lower() or "<html" in text[:1000].lower():
        text = _strip_html(text)
    return ToolResult(True, _truncate(text))


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------


def execute_tool(name: str, args: dict, workspace: Path) -> ToolResult:
    """Execute one of the agent tools. Never raises for bad args or paths."""
    args = args if isinstance(args, dict) else {}
    try:
        if name == "read_file":
            return _read_file(workspace, args)
        if name == "write_file":
            return _write_file(workspace, args)
        if name == "edit_file":
            return _edit_file(workspace, args)
        if name == "list_dir":
            return _list_dir(workspace, args)
        if name == "grep":
            return _grep(workspace, args)
        if name == "run_command":
            command = _require(args, "command")
            if not isinstance(command, str):
                raise ValueError("command must be a string")
            cwd_arg = args.get("cwd")
            if cwd_arg:
                cwd_path = resolve_in_workspace(workspace, str(cwd_arg))
                if not cwd_path.is_dir():
                    return ToolResult(False, "", f"cwd not a directory: {cwd_arg}")
            else:
                cwd_path = Path(workspace).resolve()
            timeout = _to_int(args.get("timeout", 120), 120)
            return run_command(cwd_path, command, timeout=timeout)
        if name == "web_fetch":
            return _web_fetch(workspace, args)
        return ToolResult(False, "", f"unknown tool: {name}")
    except PathEscapeError as exc:
        return ToolResult(False, "", f"path outside workspace: {exc}")
    except Exception as exc:  # noqa: BLE001 - tool errors must not crash the loop
        return ToolResult(False, "", f"{type(exc).__name__}: {exc}")
