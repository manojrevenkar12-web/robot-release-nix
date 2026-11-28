"""Writes the human explanation for a triage finding.

The finding (class, package, owners, action) is fixed before the drafter is
called; the model only turns it into a short message. Without an API key the
NullDrafter writes the same message from the configured hint.
"""

from __future__ import annotations

import json
import os
import urllib.request

from .redact import redact
from .triage import Finding

MODEL = "claude-haiku-5-5"


class NullDrafter:
    def draft(self, finding: Finding, log_tail: str) -> str:
        who = ", ".join(finding.owners) or "infra on-call"
        lines = [f"**{finding.cls}** in `{finding.package or 'unknown package'}` → {finding.action} ({who})."]
        lines.append(finding.hint)
        if finding.test:
            lines.append(f"Failing test: `{finding.test}`")
        if finding.got_hash:
            lines.append(f"New hash: `{finding.got_hash}`")
        if finding.evidence:
            lines.append("Evidence:\n" + "\n".join(f"    {e}" for e in finding.evidence))
        return "\n".join(lines)


class ClaudeDrafter:
    """Anthropic Messages API over urllib; any failure falls back to NullDrafter."""

    def __init__(self, api_key: str, model: str = MODEL, timeout: float = 20.0) -> None:
        self.api_key, self.model, self.timeout = api_key, model, timeout

    def draft(self, finding: Finding, log_tail: str) -> str:
        fallback = NullDrafter().draft(finding, log_tail)
        prompt = (
            "You explain a failed Nix CI build to the engineer who owns it. The failure class, package, "
            "owner and action below are decided and must not be changed. In at most 5 sentences, say what "
            "broke and the most likely fix, quoting the evidence.\n\n"
            f"Decided: {json.dumps({'class': finding.cls, 'package': finding.package, 'owners': finding.owners, 'action': finding.action})}\n"
            f"Hint: {finding.hint}\n\nLog tail (redacted):\n{redact(log_tail[-4000:])}"
        )
        body = json.dumps({"model": self.model, "max_tokens": 300, "messages": [{"role": "user", "content": prompt}]})
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=body.encode(),
            headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                text = "".join(b.get("text", "") for b in json.loads(r.read()).get("content", []))
        except (OSError, ValueError):
            return fallback
        # The decision line always comes from code, whatever the model wrote.
        return fallback.splitlines()[0] + "\n" + text.strip() if text.strip() else fallback


def make_drafter():
    key = os.environ.get("ANTHROPIC_API_KEY")
    return ClaudeDrafter(key) if key else NullDrafter()
