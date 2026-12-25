"""梦鲸思客预设开关 - 浏览/开关内置 prompt 条目。

用法:
  python scripts/preset.py                # 列出所有条目 (ON/OFF)
  python scripts/preset.py on <编号>       # 开启条目
  python scripts/preset.py off <编号>      # 关闭条目
  python scripts/preset.py show <编号>     # 查看条目完整内容 -> runtime/_preset_show.txt
  python scripts/preset.py styles         # 只看文风相关条目
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

PRESET_PATH = Path(__file__).resolve().parent.parent / "梦鲸思客V3-0605.json"


def safe(text: str, maxlen: int = 100) -> str:
    """Strip non-BMP characters (emoji) that can't print in some terminals."""
    result = "".join(ch for ch in text if ord(ch) <= 0xFFFF)
    if len(result) > maxlen:
        result = result[:maxlen] + "..."
    return result


def load() -> tuple[list[dict], dict]:
    with PRESET_PATH.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return data["prompts"], data


def save(data: dict) -> None:
    with PRESET_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def cmd_list(category: str = "") -> None:
    prompts, _ = load()
    for i, p in enumerate(prompts):
        name = p.get("name", "")
        enabled = p.get("enabled", False)

        # Section headers
        if name.startswith("====") or name.startswith("----"):
            section = name.strip("= -")
            print(f"\n  [{safe(section, 60)}]")
            continue

        if category == "styles":
            style_kw = ["文风", "轻小说", "萌", "写作", "叙述", "描写", "格式"]
            if not any(kw in name for kw in style_kw):
                continue

        status = "[ON] " if enabled else "[OFF]"
        content = p.get("content", "")
        preview = safe(content[:100].replace("\n", " ")) if content else "(empty)"
        print(f"  [{i:02d}] {status} {safe(name, 60)}")
        if preview and preview != "(empty)":
            print(f"       {preview}")


def cmd_show(idx: int) -> None:
    prompts, _ = load()
    if idx < 0 or idx >= len(prompts):
        print(f"Number {idx} not found (0-{len(prompts)-1})")
        return
    p = prompts[idx]
    print(f"\n[{idx}] {safe(p.get('name',''), 80)}")
    print(f"  Enabled: {p.get('enabled')}")
    content = p.get("content", "")
    tmp = Path("runtime/_preset_show.txt")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(content, encoding="utf-8")
    print(f"  Content written to: {tmp}")
    # Also print a safe preview
    print(f"  Preview: {safe(content, 200)}")


def cmd_toggle(idx: int, enable: bool) -> None:
    prompts, data = load()
    if idx < 0 or idx >= len(prompts):
        print(f"Number {idx} not found (0-{len(prompts)-1})")
        return
    p = prompts[idx]
    p["enabled"] = enable
    save(data)
    status = "[ON]" if enable else "[OFF]"
    print(f"{status} [{idx}] {safe(p.get('name',''), 80)}")


def main() -> None:
    if not PRESET_PATH.is_file():
        print(f"Not found: {PRESET_PATH}")
        sys.exit(1)

    if len(sys.argv) < 2:
        cmd_list()
    elif sys.argv[1] == "on":
        cmd_toggle(int(sys.argv[2]), True)
    elif sys.argv[1] == "off":
        cmd_toggle(int(sys.argv[2]), False)
    elif sys.argv[1] == "show":
        cmd_show(int(sys.argv[2]))
    elif sys.argv[1] == "styles":
        cmd_list("styles")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
