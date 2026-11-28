"""Remove secrets from build logs before any text leaves the CI runner."""

from __future__ import annotations

import re

_PATTERNS = [
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "[github-token]"),
    (re.compile(r"glpat-[A-Za-z0-9_\-]{20,}"), "[gitlab-token]"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "[aws-key]"),
    (re.compile(r"(?i)(authorization:\s*bearer\s+)[A-Za-z0-9._\-]+"), r"\1[token]"),
    (re.compile(r"(?i)(netrc|password|passwd|secret|token)(\s*[=:]\s*)\S+"), r"\1\2[redacted]"),
    (re.compile(r"(https?://)[^/\s:@]+:[^/\s@]+@"), r"\1[credentials]@"),
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "[email]"),
]


def redact(text: str) -> str:
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text
