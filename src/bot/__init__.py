"""Project Leaf QQ Bot — OneBot v11 group chat module."""

__all__ = ["run_bot"]


def _get_run_bot():
    from src.bot.qq_bot import run_bot as _run_bot

    return _run_bot


def __getattr__(name: str):
    if name == "run_bot":
        return _get_run_bot()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
