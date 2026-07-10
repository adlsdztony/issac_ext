from __future__ import annotations

from typing import Any


LOG_PREFIX = "[zilong.isaac_agent]"


try:
    import carb
except Exception:  # pragma: no cover - only used outside Isaac/Kit.
    carb = None


def _format(message: str) -> str:
    return f"{LOG_PREFIX} {message}"


def info(message: str) -> None:
    if carb is not None:
        carb.log_info(_format(message))
    else:
        print(_format(message))


def warn(message: str) -> None:
    if carb is not None:
        carb.log_warn(_format(message))
    else:
        print(_format(f"WARNING: {message}"))


def error(message: str) -> None:
    if carb is not None:
        carb.log_error(_format(message))
    else:
        print(_format(f"ERROR: {message}"))


def exception(message: str, exc: BaseException) -> None:
    error(f"{message}: {exc}")


def safe_repr(value: Any, max_len: int = 200) -> str:
    text = repr(value)
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."
