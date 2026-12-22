"""Active Secret Scrubber & DLP Guard (closes v2's `secrets-stay-out` teeth gap).

Scans text, dicts, logs, and files for credentials, API keys, private keys, OAuth tokens,
and high-entropy secret assignments before they can touch disk, SQLite, logs, or SSE streams.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from enforcer.types import SecurityViolation

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----")),
    ("openai-key", re.compile(r"\bsk-(?:proj-|live-|test-)?[A-Za-z0-9_-]{20,}\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("xai-key", re.compile(r"\bxai-[A-Za-z0-9_-]{20,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("github-token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}\b")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b")),
    ("bearer-jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("url-basic-auth", re.compile(r"https?://[^/\s:@]+:[^/\s@]+@[^\s]+", re.I)),
    (
        "secret-assignment",
        re.compile(
            r"""(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|refresh[_-]?token|password|passwd|client[_-]?secret|gemini_api_key|openai_api_key|anthropic_api_key)\b\s*[:=]\s*["']?([A-Za-z0-9/+=._-]{16,})["']?"""
        ),
    ),
)

# Ignore obvious placeholders or hex digests (64-char sha256 hashes are normal in Enforcer).
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PLACEHOLDER_WORDS = ("example", "placeholder", "changeme", "your_", "dummy", "redacted", "xxxx", "test_only")


@dataclass(frozen=True)
class SecretFinding:
    rule: str
    preview: str
    position: int


def shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    counts: dict[str, int] = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    length = len(s)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def _is_benign_match(text: str) -> bool:
    low = text.lower()
    if _SHA256_RE.match(low):
        return True
    return any(word in low for word in _PLACEHOLDER_WORDS)


def scan_text(text: str) -> list[SecretFinding]:
    """Return all secret findings in a string."""
    if not text:
        return []
    findings: list[SecretFinding] = []
    for name, pattern in PATTERNS:
        for match in pattern.finditer(text):
            token = match.group(1) if match.lastindex else match.group(0)
            if _is_benign_match(token):
                continue
            if name == "secret-assignment" and shannon_entropy(token) < 3.0:
                continue
            preview = token[:4] + "..." + token[-2:] if len(token) > 10 else "***"
            findings.append(SecretFinding(rule=name, preview=preview, position=match.start()))
    return findings


def scan_object(obj: Any) -> list[SecretFinding]:
    """Recursively scan nested dicts/lists/strings for secrets."""
    findings: list[SecretFinding] = []
    if isinstance(obj, str):
        findings.extend(scan_text(obj))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            findings.extend(scan_object(k))
            findings.extend(scan_object(v))
    elif isinstance(obj, (list, tuple, set)):
        for item in obj:
            findings.extend(scan_object(item))
    return findings


def assert_no_secrets(obj: Any, context: str = "payload") -> None:
    """Fail-closed check: raise SecurityViolation if any secret is detected."""
    findings = scan_object(obj)
    if findings:
        rules = sorted({f.rule for f in findings})
        raise SecurityViolation(
            f"Secret blocked from {context} ({len(findings)} finding(s): {', '.join(rules)})."
        )


def redact_text(text: str) -> str:
    """Replace any detected secrets in text with deterministic redaction markers."""
    if not text:
        return text
    out = text
    for name, pattern in PATTERNS:
        def _repl(match: re.Match[str], rule_name: str = name) -> str:
            token = match.group(1) if match.lastindex else match.group(0)
            if _is_benign_match(token):
                return match.group(0)
            if rule_name == "secret-assignment" and shannon_entropy(token) < 3.0:
                return match.group(0)
            return f"[REDACTED:{rule_name}]"
        out = pattern.sub(_repl, out)
    return out


def redact_object(obj: Any) -> Any:
    """Recursively redact secrets in nested structures."""
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, dict):
        return {k: redact_object(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact_object(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(redact_object(v) for v in obj)
    return obj
