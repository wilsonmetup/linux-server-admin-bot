"""
Hides what looks like a secret in the log lines of the containers, before they leave for Telegram.
After a secret name the rest of the line is hidden: losing some text costs less than showing a password.
"""
import re

MAX_CHARS = 1000
_HIDDEN = "‹nascosto›"
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_NAME = r"[\w.-]*(?:passw|pass\b|passphrase|pwd|psw|secret|token|key(?!error)|auth(?!or\b)|credential|cookie|session)[\w.-]*"
_COUNT = r"(?![\w.-]*tokens[\\\"']*\s*[=:]\s*\d{1,7}\b)"
_RULES = (
    (re.compile(r"(\w+://)[^\s@]*:\S*@"), rf"\1{_HIDDEN}@"),
    (re.compile(rf"(?i)({_COUNT}{_NAME}[\\\"']*\s*[=:,]\s*).+"), rf"\1{_HIDDEN}"),
    (re.compile(r"(?i)(\s--?[\w-]*(?:pass|pwd|secret|token|key)[\w-]*\s+).+"), rf"\1{_HIDDEN}"),
    (re.compile(r"(?i)(\b(?:mysql|mariadb)\S*\s(?:.*\s)?-p)\S.*"), rf"\1{_HIDDEN}"),
    (re.compile(r"(?i)\b(bearer|basic)\s+\S+"), rf"\1 {_HIDDEN}"),
    (re.compile(r"(?i)([?&](?:sig|signature|code|state)=)[^\s&\"']+"), rf"\1{_HIDDEN}"),
    (re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"), _HIDDEN),
    (re.compile(r"(?<![\w+/=-])(?=(?:[\w+/=-]*?\d){3})(?=[\w+/=-]*?[A-Z])(?=[\w+/=-]*?[a-z])[\w+/=-]{40,}"), _HIDDEN),
    (
        re.compile(r"(?<![\w-])(?=(?:[\w-]*?\d){3})(?=[\w-]*[A-Za-z])(?![0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3})[\w-]{24,}"),
        _HIDDEN,
    ),
)


def redact(line: str) -> str:
    """The line is cut first: on a word of thousands of characters the rules would block the bot."""
    line = _ANSI.sub("", line[:MAX_CHARS])
    for pattern, replacement in _RULES:
        line = pattern.sub(replacement, line)
    return line
