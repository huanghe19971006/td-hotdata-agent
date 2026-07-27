import logging
import sys

from config.settings import LoggingConfig


def setup_logging() -> None:
    level_name = LoggingConfig.LEVEL or "CRITICAL"
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        force=True,
    )


def _truncate_block(value: str, limit: int | None = None) -> str:
    text = (value or "").strip()
    if not text:
        return "<empty>"
    resolved_limit = LoggingConfig.AI_IO_MAX_CHARS if limit is None else max(0, limit)
    if resolved_limit <= 0 or len(text) <= resolved_limit:
        return text
    omitted = len(text) - resolved_limit
    return f"{text[:resolved_limit]}\n... [truncated {omitted} chars]"


def emit_readable_log(title: str, sections: list[tuple[str, str]], *, enabled: bool = True) -> None:
    if not enabled:
        return

    lines = [
        "",
        "=" * 24 + f" {title} " + "=" * 24,
    ]
    for label, content in sections:
        lines.append(f"[{label}]")
        lines.append(_truncate_block(content))
        lines.append("")
    lines.append("=" * (50 + len(title)))
    sys.stdout.write("\n".join(lines) + "\n")
    sys.stdout.flush()
