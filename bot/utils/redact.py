"""
Hides what looks like a secret in the log lines of the containers, before they leave for Telegram.
"""
import re

_HIDDEN = "‹nascosto›"
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_RULES = (
    (re.compile(r"(?i)\b(bearer|basic)\s+[^\s\"',]+"), rf"\1 {_HIDDEN}"),
    (re.compile(r"(\w+://)[^\s/@]*:[^\s/]*@"), rf"\1{_HIDDEN}@"),
    (
        re.compile(
            r"(?i)([\w.-]*(?:passw(?:or)?d|pass|pwd|secret|token|key|auth|credential|cookie|session)[\w.-]*[\"']?\s*[=:]\s*)"
            r"(\"[^\"]*\"|'[^']*'|[^\s,;&)}\]]+)"
        ),
        rf"\1{_HIDDEN}",
    ),
    (re.compile(r"(?<![\w-])(?=(?:[\w-]*?\d){3})(?=[\w-]*[A-Za-z])(?![0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3})[\w-]{24,}"), _HIDDEN),
)


def redact(line: str) -> str:
    line = _ANSI.sub("", line)
    for pattern, replacement in _RULES:
        line = pattern.sub(replacement, line)
    return line
