"""Guards that keep design decisions free of markup and executable code."""

import re

_CODE_PATTERNS = [
    r"<\s*/?\s*[a-zA-Z!][^>]*>",
    r"<\s*(script|style|iframe|img|svg|div|span|a)\b",
    r"\b(javascript|vbscript)\s*:",
    r"\bdata:[a-z]+/",
    r"\bon[a-z]{3,}\s*=",
    r"\bfunction\s*\w*\s*\(",
    r"\b(const|let|var)\s+\w+\s*=",
    r"\bimport\s+.+\s+from\b|\bexport\s+default\b",
    r"\bdef\s+\w+\s*\(",
    r"=>",
    r"\b(eval|exec|require|fetch|alert)\s*\(",
    r"\b(document|window|process)\s*\.",
    r"[{}][^}]*:[^}]*;?[^}]*[}]",
    r"@import|@media|url\s*\(|expression\s*\(",
    r"\bstyle\s*=",
    r"className|dangerouslySetInnerHTML|useState|useEffect",
    r"```",
    r"\b__\w+__\b",
]
_CODE_RE = re.compile("|".join(_CODE_PATTERNS), re.IGNORECASE)


def contains_code(value: object) -> bool:
    return isinstance(value, str) and bool(_CODE_RE.search(value))


def plain_text(value: object, limit: int = 400) -> str:
    """Return trimmed single-line prose, or "" when it is missing or looks like code."""
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.split())
    if not cleaned or contains_code(cleaned):
        return ""
    return cleaned[:limit].rstrip()


def safe_repr(value: object, limit: int = 80) -> str:
    """Describe a rejected value without echoing code back out."""
    if contains_code(value):
        return "<rejected code>"
    rendered = value if isinstance(value, str) else repr(value)
    return rendered[:limit]
