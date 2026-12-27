"""Shared utility helpers for formatting, validation, code extraction, and security."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

_SECRET_PATTERNS = [
    re.compile(r"gsk_[A-Za-z0-9]{10,}"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.]{10,}", re.IGNORECASE),
    re.compile(r"(api[_-]?key[\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9_\-]{10,}", re.IGNORECASE),
]

_CODE_BLOCK_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\s*\n(.*?)```", re.DOTALL)


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def mask_api_key(api_key: Optional[str]) -> str:
    """Return a masked representation of an API key safe for UI display."""
    if not api_key or not api_key.strip():
        return "Not configured"
    cleaned = api_key.strip()
    if len(cleaned) <= 10:
        return "*" * len(cleaned)
    return f"{cleaned[:4]}{'*' * 8}{cleaned[-4:]}"


def sanitize_error_message(message: str, api_key: Optional[str] = None) -> str:
    """Strip API keys or bearer tokens from error messages before logging or display."""
    if not message:
        return "An unknown error occurred."
    sanitized = str(message)
    if api_key and api_key.strip():
        sanitized = sanitized.replace(api_key.strip(), "[REDACTED]")
    sanitized = _SECRET_PATTERNS[0].sub("gsk_[REDACTED]", sanitized)
    sanitized = _SECRET_PATTERNS[1].sub(r"\1[REDACTED]", sanitized)
    sanitized = _SECRET_PATTERNS[2].sub(r"\1[REDACTED]", sanitized)
    return sanitized


def validate_prompt(prompt: Optional[str], max_length: int = 30000) -> tuple[bool, str]:
    """Validate user prompt text."""
    if prompt is None or not str(prompt).strip():
        return False, "Please enter a coding prompt before submitting."
    cleaned = str(prompt).strip()
    if len(cleaned) < 5:
        return False, "Prompt is too short. Please provide a clearer task description (at least 5 characters)."
    if len(cleaned) > max_length:
        return False, f"Prompt exceeds maximum allowed length of {max_length:,} characters."
    return True, cleaned


def extract_code_blocks(text: Optional[str]) -> list[tuple[str, str]]:
    """Extract fenced markdown code blocks as (language, code) tuples."""
    if not text:
        return []
    blocks: list[tuple[str, str]] = []
    for match in _CODE_BLOCK_RE.finditer(text):
        lang = (match.group(1) or "").strip().lower()
        code = match.group(2).rstrip()
        if code:
            blocks.append((lang, code))
    return blocks


def extract_primary_python_code(text: Optional[str]) -> Optional[str]:
    """Extract the most likely Python solution block from an AI response."""
    blocks = extract_code_blocks(text)
    if not blocks:
        return None
    python_blocks = [code for lang, code in blocks if lang in ("python", "py", "python3")]
    if python_blocks:
        return max(python_blocks, key=len)
    unlabeled = [code for lang, code in blocks if lang == ""]
    if unlabeled:
        return max(unlabeled, key=len)
    return None


def format_latency(seconds: Optional[float]) -> str:
    """Format latency in seconds for display."""
    if seconds is None:
        return "N/A"
    return f"{seconds:.2f}s"


def format_tokens(count: Optional[int]) -> str:
    """Format token count for display."""
    if count is None:
        return "N/A"
    return f"{int(count):,}"


def format_cost(cost: Optional[float]) -> str:
    """Format estimated USD API cost for display."""
    if cost is None:
        return "N/A"
    if cost == 0:
        return "$0.000000"
    if cost < 0.0001:
        return f"${cost:.8f}"
    if cost < 0.01:
        return f"${cost:.6f}"
    return f"${cost:.4f}"


def format_score(score: Optional[float]) -> str:
    """Format evaluation score out of 10."""
    if score is None:
        return "N/A"
    return f"{score:.2f} / 10"


def format_timestamp(iso_ts: Optional[str]) -> str:
    """Format an ISO timestamp into a readable UTC string."""
    if not iso_ts:
        return "N/A"
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return str(iso_ts)


def truncate_text(text: Optional[str], max_chars: int = 120) -> str:
    """Truncate text cleanly for tables and previews."""
    if not text:
        return ""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 3].rstrip() + "..."
