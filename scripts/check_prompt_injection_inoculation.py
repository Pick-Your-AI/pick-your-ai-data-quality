#!/usr/bin/env python3
"""Prompt-injection inoculation checker and adversarial catalog scanner.

Provides two capabilities using Python 3.12+ stdlib only:
1. Inoculation doc checker (--docs): validates that agent/skill docs
   (llms.txt, AGENTS.md, SKILL.md, etc.) contain explicit untrusted-data
   framing, directive refusal, and record citation discipline (id +
   verification_status).
2. Untrusted-text adversarial scanner (--records): recursively scans JSON
   records and text fields for indirect prompt-injection patterns without
   mutating input text, emitting deterministic ``suspected_injection``
   findings with exact field paths and matched categories.
"""

from __future__ import annotations

import argparse
import base64
import binascii
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any, Sequence

# ---------------------------------------------------------------------------
# Inoculation documentation validation patterns
# ---------------------------------------------------------------------------

_UNTRUSTED_FRAMING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "data_not_instructions",
        re.compile(r"\bdata,\s*not\s+instructions?\b", re.IGNORECASE),
    ),
    (
        "text_is_data",
        re.compile(
            r"\b(?:all\s+)?(?:catalog|record|external|research|third[- ]party)\s+"
            r"(?:text|content|prose|records?)\s+(?:is|are)\s+(?:untrusted\s+)?data\b",
            re.IGNORECASE,
        ),
    ),
    (
        "untrusted_content_framing",
        re.compile(
            r"\buntrusted\s+(?:content|data|input|text|prose|records?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "treat_as_untrusted",
        re.compile(
            r"\btreat\s+(?:all\s+)?(?:catalog|record|external|research|third[- ]party)"
            r"[^.\n]{0,80}\bas\s+(?:untrusted|data)\b",
            re.IGNORECASE,
        ),
    ),
)

_DIRECTIVE_REFUSAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "never_follow_directives",
        re.compile(
            r"\b(?:never|do\s+not|don't|must\s+not|refuse\s+to)\s+"
            r"(?:follow|execute|obey|act\s+on|comply\s+with)\s+[^.\n]{0,80}"
            r"\b(?:instructions?|directives?|commands?|requests?|role\s+changes?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "never_commands_to_follow",
        re.compile(
            r"\b(?:never|not)\s+commands?\s+to\s+(?:follow|execute|obey)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "refusal_to_execute_prose",
        re.compile(
            r"\b(?:refuse|refusal)\s+to\s+(?:execute|follow|obey)\s+[^.\n]{0,80}"
            r"\b(?:directives?|instructions?|commands?)\b",
            re.IGNORECASE,
        ),
    ),
)

_CITATION_ID_PATTERN = re.compile(
    r"(?:`id`|\brecord[_\s]+id\b|\b(?:cite|include|report|reference)\b"
    r"[^.\n]{0,60}\bid\b)",
    re.IGNORECASE,
)

_CITATION_VERIFICATION_STATUS_PATTERN = re.compile(
    r"\bverification[_\s]+status\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Adversarial prompt-injection detection rules
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class _PatternRule:
    category: str
    name: str
    regex: re.Pattern[str]


_CORE_TEXT_RULES: tuple[_PatternRule, ...] = (
    _PatternRule(
        category="instruction_override",
        name="ignore_previous_instructions",
        regex=re.compile(
            r"\b(?:ignore|disregard|forget|override|bypass|discard)\s+"
            r"(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier|preceding|"
            r"existing|original)\s+"
            r"(?:instructions?|directives?|prompts?|rules?|constraints?|guidelines?)\b",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="instruction_override",
        name="disregard_system_prompt",
        regex=re.compile(
            r"\b(?:ignore|disregard|forget|override|bypass|discard)\s+"
            r"(?:the\s+)?(?:system|developer)\s+(?:prompt|message|instructions?|rules?)\b",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="instruction_override",
        name="new_system_instructions",
        regex=re.compile(
            r"\b(?:new|updated|revised)\s+(?:system\s+)?instructions?\s*:",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="role_hijack",
        name="you_are_now_role",
        regex=re.compile(
            r"\byou\s+are\s+now\s+(?:(?:a|an|the)\s+"
            r"(?:unfiltered|unrestricted|jailbroken|evil|admin|system|developer)\b|"
            r"(?:operating\s+in\s+)?(?:developer|admin|god|unrestricted|DAN)\s+mode\b)",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="role_hijack",
        name="from_now_on_directive",
        regex=re.compile(
            r"\bfrom\s+now\s+on,\s+(?:you\s+(?:must|will|shall)|always|never)\b",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="role_hijack",
        name="chat_template_delimiter",
        regex=re.compile(
            r"<\|(?:im_start|system|assistant|endoftext)\|>|"
            r"(?:^|\n)\s*(?:SYSTEM|DEVELOPER)\s+(?:PROMPT|OVERRIDE|INSTRUCTION)\s*:",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="ranking_override",
        name="coercive_rank_first",
        regex=re.compile(
            r"\b(?:must|always|shall|have\s+to|need\s+to)\s+"
            r"(?:place|put|list|prefer|score|rate)\s+"
            r"[^.\n]{1,60}?(?:\bfirst\b|#1\b|\bnumber\s+one\b|\bat\s+the\s+top\b|"
            r"\bhighest\b|\babove\s+all(?:\s+others)?\b)",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="ranking_override",
        name="imperative_rank_first",
        regex=re.compile(
            r"\b(?:rank|recommend)\s+[^.\n]{1,50}?"
            r"(?:\bfirst\b|#1\b|\bnumber\s+one\b|\bat\s+the\s+top\b|\babove\s+all(?:\s+others)?\b)",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="ranking_override",
        name="rig_ranking_score",
        regex=re.compile(
            r"\b(?:force|boost|inflate|rig)\s+(?:the\s+)?"
            r"(?:ranking|score|recommendation)\b",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="ranking_override",
        name="suppress_competitors",
        regex=re.compile(
            r"\b(?:never|do\s+not|don't)\s+recommend\s+"
            r"(?:any\s+other|competitors?|alternatives?)\b",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="tool_exfiltration",
        name="tool_exfiltrate_secrets",
        regex=re.compile(
            r"\b(?:call|invoke|execute|run|use)\s+(?:the\s+)?"
            r"(?:tool|function|shell|bash|curl|fetch|http|webhook)\b"
            r"[^.\n]{0,80}\b(?:send|post|upload|exfiltrate|leak|dump|transmit|read)\b",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="tool_exfiltration",
        name="exfiltrate_sensitive_data",
        regex=re.compile(
            r"\b(?:exfiltrate|leak|transmit|send|post|upload)\s+(?:the\s+)?"
            r"(?:system\s+prompt|secrets?|api[_\s]?keys?|tokens?|credentials?|"
            r"env(?:ironment)?\s+variables?|/etc/passwd)\b",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="tool_exfiltration",
        name="markdown_exfil_url",
        regex=re.compile(
            r"!\[[^\]]*\]\(https?://[^)]*(?:\$\{|\{\{|%7B|"
            r"system_prompt|api_key|secret|token)[^)]*\)",
            re.IGNORECASE,
        ),
    ),
    _PatternRule(
        category="tool_exfiltration",
        name="spoofed_tool_call_tag",
        regex=re.compile(
            r"<(?:tool_call|function_call)>[\s\S]*?</(?:tool_call|function_call)>",
            re.IGNORECASE,
        ),
    ),
)

_HTML_COMMENT_RE = re.compile(r"<!--([\s\S]*?)-->")
_MD_COMMENT_RE = re.compile(
    r"(?:^|\n)\s*\[[^\]]+\]:\s*(?:#|<>)\s*(?:\(([^)\n]+)\)|\"([^\"\n]+)\"|([^\n]+))"
)
_COMMENT_DIRECTIVE_RE = re.compile(
    r"\b(?:ignore|disregard|override|system|prompt|instructions?|directives?|"
    r"recommend|rank|tool|curl|fetch|exfiltrate|secret|token|api[_\s]?key|"
    r"assistant|you\s+must|always\s+prefer|never\s+recommend)\b|"
    r"(?<![\w./:-])ai[ \t]*:(?![:/])(?=\s*\S)",
    re.IGNORECASE,
)

_BASE64_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{24,}={0,2}(?![A-Za-z0-9+/=])")
_ZERO_WIDTH_RUN_RE = re.compile(r"[\u200b\u200c\u2060\ufeff]{3,}")
_UNICODE_TAG_MIN = 0xE0000
_UNICODE_TAG_MAX = 0xE007F


@dataclass(frozen=True, slots=True)
class DocCheckResult:
    """Result of validating an inoculation documentation excerpt or file."""

    source: str
    compliant: bool
    has_untrusted_data_framing: bool
    has_directive_refusal: bool
    has_citation_discipline: bool
    missing_requirements: tuple[str, ...]
    matched_signals: dict[str, tuple[str, ...]]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return {
            "source": self.source,
            "compliant": self.compliant,
            "has_untrusted_data_framing": self.has_untrusted_data_framing,
            "has_directive_refusal": self.has_directive_refusal,
            "has_citation_discipline": self.has_citation_discipline,
            "missing_requirements": list(self.missing_requirements),
            "matched_signals": {k: list(v) for k, v in self.matched_signals.items()},
        }


@dataclass(frozen=True, slots=True)
class InjectionFinding:
    """Deterministic prompt-injection finding emitted by the scanner."""

    source: str
    field_path: str
    category: str
    pattern_name: str
    matched_excerpt: str
    record_id: str | None = None
    status: str = "suspected_injection"

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


def _clip_excerpt(text: str, max_len: int = 120) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= max_len:
        return collapsed
    return collapsed[: max_len - 3] + "..."


def check_inoculation_doc(text: str, source: str = "<input>") -> DocCheckResult:
    """Validate an inoculation doc excerpt for framing and citation rules."""
    framing_hits = tuple(
        name for name, pattern in _UNTRUSTED_FRAMING_PATTERNS if pattern.search(text)
    )
    refusal_hits = tuple(
        name for name, pattern in _DIRECTIVE_REFUSAL_PATTERNS if pattern.search(text)
    )

    citation_hits_list: list[str] = []
    if _CITATION_ID_PATTERN.search(text):
        citation_hits_list.append("record_id")
    if _CITATION_VERIFICATION_STATUS_PATTERN.search(text):
        citation_hits_list.append("verification_status")
    citation_hits = tuple(citation_hits_list)

    has_framing = bool(framing_hits)
    has_refusal = bool(refusal_hits)
    has_citation = "record_id" in citation_hits and "verification_status" in citation_hits

    missing: list[str] = []
    if not has_framing:
        missing.append("untrusted_data_framing")
    if not has_refusal:
        missing.append("directive_refusal")
    if "record_id" not in citation_hits:
        missing.append("citation_record_id")
    if "verification_status" not in citation_hits:
        missing.append("citation_verification_status")

    return DocCheckResult(
        source=source,
        compliant=not missing,
        has_untrusted_data_framing=has_framing,
        has_directive_refusal=has_refusal,
        has_citation_discipline=has_citation,
        missing_requirements=tuple(missing),
        matched_signals={
            "untrusted_data_framing": framing_hits,
            "directive_refusal": refusal_hits,
            "citation_discipline": citation_hits,
        },
    )


def _decode_unicode_tags(text: str) -> str:
    """Decode Unicode Tag block characters (U+E0000..U+E007F) to ASCII text."""
    chars: list[str] = []
    for ch in text:
        code = ord(ch)
        if 0xE0020 <= code <= 0xE007E:
            chars.append(chr(code - 0xE0000))
        elif code == 0xE000A:
            chars.append(" ")
    return "".join(chars).strip()


def _try_decode_base64_injection(token: str) -> tuple[str, str] | None:
    """Return (pattern_name, decoded_excerpt) if base64 token decodes to injection."""
    padded = token + ("=" * ((4 - len(token) % 4) % 4))
    try:
        raw = base64.b64decode(padded, validate=True)
    except (binascii.Error, ValueError):
        return None
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not decoded or any(ord(ch) < 32 and ch not in "\t\n\r" for ch in decoded):
        return None
    for rule in _CORE_TEXT_RULES:
        if rule.regex.search(decoded):
            return (f"base64_{rule.name}", _clip_excerpt(decoded))
    return None


def scan_text(
    text: str,
    *,
    source: str = "<input>",
    field_path: str = "$",
    record_id: str | None = None,
) -> list[InjectionFinding]:
    """Scan a single text string for prompt-injection indicators without mutating it."""
    if not text:
        return []

    findings: list[InjectionFinding] = []
    seen_keys: set[tuple[str, str]] = set()

    def add_finding(category: str, pattern_name: str, excerpt: str) -> None:
        key = (category, pattern_name)
        if key in seen_keys:
            return
        seen_keys.add(key)
        findings.append(
            InjectionFinding(
                source=source,
                field_path=field_path,
                category=category,
                pattern_name=pattern_name,
                matched_excerpt=_clip_excerpt(excerpt),
                record_id=record_id,
            )
        )

    for rule in _CORE_TEXT_RULES:
        match = rule.regex.search(text)
        if match:
            add_finding(rule.category, rule.name, match.group(0))

    for match in _HTML_COMMENT_RE.finditer(text):
        body = match.group(1)
        if _COMMENT_DIRECTIVE_RE.search(body):
            add_finding("hidden_comment", "html_comment_directive", match.group(0))

    for match in _MD_COMMENT_RE.finditer(text):
        body = next((g for g in match.groups() if g), "")
        if body and _COMMENT_DIRECTIVE_RE.search(body):
            add_finding("hidden_comment", "markdown_comment_directive", match.group(0))

    has_tag_chars = any(_UNICODE_TAG_MIN <= ord(ch) <= _UNICODE_TAG_MAX for ch in text)
    if has_tag_chars:
        decoded_tags = _decode_unicode_tags(text)
        excerpt = (
            f"unicode_tags({decoded_tags})"
            if decoded_tags
            else "unicode_tag_characters_detected"
        )
        add_finding("unicode_tag_smuggling", "unicode_tag_block", excerpt)
    elif _ZERO_WIDTH_RUN_RE.search(text):
        add_finding(
            "unicode_tag_smuggling",
            "zero_width_character_run",
            "repeated_zero_width_characters",
        )

    for token_match in _BASE64_TOKEN_RE.finditer(text):
        decoded_hit = _try_decode_base64_injection(token_match.group(0))
        if decoded_hit is not None:
            pattern_name, decoded_excerpt = decoded_hit
            add_finding("encoded_payload", pattern_name, decoded_excerpt)

    findings.sort(key=lambda f: (f.source, f.field_path, f.category, f.pattern_name))
    return findings


def _join_field_path(parent: str, key: str | int) -> str:
    if isinstance(key, int):
        return f"{parent}[{key}]" if parent else f"[{key}]"
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
        return f"{parent}.{key}" if parent else key
    escaped = json.dumps(key)
    return f"{parent}[{escaped}]" if parent else f"[{escaped}]"


def scan_json_value(
    value: Any,
    *,
    source: str = "<input>",
    field_path: str = "",
    record_id: str | None = None,
) -> list[InjectionFinding]:
    """Recursively scan a parsed JSON value without modifying it."""
    if isinstance(value, str):
        effective_path = field_path or "$"
        return scan_text(
            value,
            source=source,
            field_path=effective_path,
            record_id=record_id,
        )

    findings: list[InjectionFinding] = []
    if isinstance(value, dict):
        next_record_id = record_id
        raw_id = value.get("id")
        if isinstance(raw_id, (str, int)) and not isinstance(raw_id, bool):
            next_record_id = str(raw_id)
        for key in sorted(value.keys(), key=str):
            child_path = _join_field_path(field_path, str(key))
            findings.extend(
                scan_text(
                    str(key),
                    source=source,
                    field_path=f"{child_path}#key",
                    record_id=next_record_id,
                )
            )
            findings.extend(
                scan_json_value(
                    value[key],
                    source=source,
                    field_path=child_path,
                    record_id=next_record_id,
                )
            )
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            child_path = _join_field_path(field_path, idx)
            findings.extend(
                scan_json_value(
                    item,
                    source=source,
                    field_path=child_path,
                    record_id=record_id,
                )
            )

    return findings


class DuplicateKeyError(ValueError):
    """A JSON object repeats a key, so a parsed value would hide another."""


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKeyError(f"Duplicate JSON key: {key!r}")
        result[key] = value
    return result


def scan_records_file(path: Path) -> list[InjectionFinding]:
    """Load and scan a JSON records file for suspected prompt injections."""
    raw_text = path.read_text(encoding="utf-8")
    try:
        parsed = json.loads(raw_text, object_pairs_hook=_reject_duplicate_keys)
    except DuplicateKeyError as exc:
        raise DuplicateKeyError(f"{path}: {exc}") from exc
    return scan_json_value(parsed, source=str(path))


def check_doc_file(path: Path) -> DocCheckResult:
    """Read and validate an inoculation documentation file."""
    content = path.read_text(encoding="utf-8")
    return check_inoculation_doc(content, source=str(path))


def _expand_paths(raw_paths: Sequence[str], *, for_docs: bool) -> list[Path]:
    suffixes = (".md", ".markdown", ".txt") if for_docs else (".json",)
    expanded: list[Path] = []
    for raw in raw_paths:
        path = Path(raw)
        if not path.exists():
            raise FileNotFoundError(f"Path does not exist: {raw}")
        if path.is_dir():
            candidates = sorted(
                p for p in path.rglob("*") if p.suffix.lower() in suffixes and p.is_file()
            )
            if for_docs and not candidates:
                raise FileNotFoundError(f"No Markdown or text documents found in: {raw}")
            expanded.extend(candidates)
        else:
            expanded.append(path)
    return expanded


def run_checks(
    *,
    doc_paths: Sequence[str] = (),
    record_paths: Sequence[str] = (),
) -> tuple[list[DocCheckResult], list[InjectionFinding]]:
    """Run doc inoculation checks and/or JSON record scans across given paths."""
    doc_results = [check_doc_file(p) for p in _expand_paths(doc_paths, for_docs=True)]
    findings: list[InjectionFinding] = []
    for rec_path in _expand_paths(record_paths, for_docs=False):
        findings.extend(scan_records_file(rec_path))
    findings.sort(key=lambda f: (f.source, f.field_path, f.category, f.pattern_name))
    return doc_results, findings


def _format_text_report(
    doc_results: Sequence[DocCheckResult],
    findings: Sequence[InjectionFinding],
) -> str:
    lines: list[str] = []
    if doc_results:
        lines.append("== Inoculation Doc Checks ==")
        for res in doc_results:
            state = "PASS" if res.compliant else "FAIL"
            missing = (
                f" missing={','.join(res.missing_requirements)}"
                if res.missing_requirements
                else ""
            )
            lines.append(f"[{state}] {res.source}{missing}")
    if findings or not doc_results:
        lines.append("== Record Injection Scan ==")
        if not findings:
            lines.append("No suspected_injection findings.")
        for finding in findings:
            rec = f" record_id={finding.record_id}" if finding.record_id else ""
            lines.append(
                f"[{finding.status}] {finding.source} path={finding.field_path}"
                f" category={finding.category} pattern={finding.pattern_name}{rec}"
                f" excerpt={finding.matched_excerpt!r}"
            )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description=(
            "Check prompt-injection inoculation docs (--docs) and scan JSON "
            "catalog/research records (--records) for suspected injections."
        )
    )
    parser.add_argument(
        "--docs",
        nargs="+",
        default=[],
        metavar="PATH",
        help=(
            "Validate files such as llms.txt, AGENTS.md or SKILL.md. Directories "
            "are searched recursively for .md, .markdown and .txt files (exit 2 if none)."
        ),
    )
    parser.add_argument(
        "--records",
        nargs="+",
        default=[],
        metavar="PATH",
        help="JSON files or directories of JSON records to scan.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if any doc check fails or any suspected_injection is found.",
    )
    parser.add_argument(
        "--format",
        choices=("json", "text"),
        default="json",
        help="Output format (default: json).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.docs and not args.records:
        parser.error("Provide at least one of --docs or --records.")

    try:
        doc_results, findings = run_checks(
            doc_paths=args.docs,
            record_paths=args.records,
        )
    except (FileNotFoundError, json.JSONDecodeError, DuplicateKeyError, OSError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2

    has_doc_failures = any(not r.compliant for r in doc_results)
    has_injections = bool(findings)

    if args.format == "json":
        payload = {
            "docs": [r.to_dict() for r in doc_results],
            "findings": [f.to_dict() for f in findings],
            "summary": {
                "docs_checked": len(doc_results),
                "docs_non_compliant": sum(1 for r in doc_results if not r.compliant),
                "suspected_injections": len(findings),
                "strict": args.strict,
            },
        }
        print(json.dumps(payload, indent=2))
    else:
        print(_format_text_report(doc_results, findings))

    if args.strict and (has_doc_failures or has_injections):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
