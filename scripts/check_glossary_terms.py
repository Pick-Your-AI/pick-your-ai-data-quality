#!/usr/bin/env python3
"""Validate catalog records and ruleset pointers against a Pick-Your-AI glossary.

Implements Checks 1-4 from Pick-Your-AI/pick-your-ai-data-quality#7:
1. Field coverage: every declared catalog field / ruleset pointer maps to a concept ID
   (warning in ``draft`` mode, error in ``strict`` mode).
2. Ambiguous label detection: flags values, field names, or free-text labels matching
   labels shared by multiple concepts (or listed in ``ambiguous_labels``), surfacing
   candidate concept IDs.
3. Unit compatibility: verifies recorded units match the mapped concept's declared
   ``unit``, failing closed on missing or mismatched units (e.g., ``GB`` vs ``GiB``).
4. Deprecated term check: rejects references to concepts with ``status == "deprecated"``
   or ``deprecated_by`` set, surfacing the replacement concept ID.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field as dataclass_field
from pathlib import Path
from typing import Any

VALID_MODES = ("draft", "strict")

# Semantically identical spellings of the same unit. Base-10 (GB/MB) and
# base-2 (GiB/MiB) units are intentionally kept distinct.
UNIT_ALIASES: dict[str, str] = {
    "GB (10^9 bytes)": "GB",
    "bits/parameter": "bits_per_parameter",
    "bits_per_parameter": "bits_per_parameter",
}

FIELD_NAME_KEYS = ("field", "pointer", "path", "name")
RULESET_NAME_KEYS = FIELD_NAME_KEYS + ("metric",)
EXACT_LABEL_KEYS = ("label", "raw_label", "display_label", "term_label", "labels")
FREE_TEXT_LABEL_KEYS = ("free_text", "free_text_label", "free_text_labels")


class GlossaryValidationError(ValueError):
    """Raised when glossary or input payloads fail structural validation."""


@dataclass(frozen=True)
class GlossaryIndex:
    """Indexed view of a glossary JSON payload."""

    glossary_version: str
    status: str
    concepts_by_id: dict[str, dict[str, Any]]
    ambiguous_labels: dict[str, tuple[str, ...]]
    contract_ref_to_concepts: dict[str, tuple[str, ...]]
    # Bare suffixes of namespaced contract refs (``research:bench-a:tps`` -> ``tps``).
    # Kept apart from exact refs so an exact ref always wins and a shared exact ref
    # is never mistaken for an ambiguous suffix.
    contract_ref_suffix_to_concepts: dict[str, tuple[str, ...]] = dataclass_field(
        default_factory=dict
    )


def load_json_file(path: Path) -> Any:
    """Read and parse a UTF-8 JSON file, failing closed on I/O or syntax errors."""
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise GlossaryValidationError(f"duplicate JSON key {key!r} in {path}")
            result[key] = value
        return result

    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise GlossaryValidationError(f"cannot read file {path}: {exc}") from exc
    try:
        return json.loads(raw, object_pairs_hook=unique_object)
    except json.JSONDecodeError as exc:
        raise GlossaryValidationError(f"invalid JSON in {path}: {exc}") from exc


def normalize_label(label: str) -> str:
    """Normalize a label for case-insensitive matching."""
    return " ".join(label.strip().lower().split())


def canonicalize_unit(unit: Any) -> str | None:
    """Normalize a declared unit string while preserving GB vs GiB distinctions."""
    if unit is None:
        return None
    if not isinstance(unit, str):
        raise GlossaryValidationError(f"unit must be a string or null, got {type(unit).__name__}")
    stripped = unit.strip()
    if not stripped:
        return None
    return UNIT_ALIASES.get(stripped, stripped)


def _extract_string_list(value: Any, context: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return list(value)
    raise GlossaryValidationError(f"{context} must be a string or list of strings")


def _index_upper_ontology(
    upper_ontology: Any,
    concepts_by_id: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Validate the optional Knowledge-Base upper ontology and return its IDs."""
    if not isinstance(upper_ontology, dict):
        raise GlossaryValidationError("upper ontology payload must be a JSON object")
    upper_concepts = upper_ontology.get("concepts")
    if not isinstance(upper_concepts, list) or not upper_concepts:
        raise GlossaryValidationError(
            "upper ontology must contain a non-empty 'concepts' list"
        )

    upper_by_id: dict[str, dict[str, Any]] = {}
    for idx, concept in enumerate(upper_concepts):
        if not isinstance(concept, dict):
            raise GlossaryValidationError(f"upper concepts[{idx}] must be a JSON object")
        cid = concept.get("id")
        if not isinstance(cid, str) or not cid.strip():
            raise GlossaryValidationError(
                f"upper concepts[{idx}] is missing a non-empty string 'id'"
            )
        cid = cid.strip()
        if cid in upper_by_id:
            raise GlossaryValidationError(f"duplicate upper concept id: {cid}")
        if cid in concepts_by_id:
            raise GlossaryValidationError(
                f"duplicate concept id across terms and upper ontology: {cid}"
            )
        if not re.fullmatch(r"upper\.[A-Z][A-Za-z]+", cid):
            raise GlossaryValidationError(f"invalid upper concept id: {cid}")
        upper_by_id[cid] = concept

    return upper_by_id


def _check_relationships(
    concepts: dict[str, dict[str, Any]], known: set[str], *, paired: bool, upper: bool = False
) -> None:
    """Keep the original glossary shape unless the paired KB format was requested."""
    for cid, concept in concepts.items():
        for key in ("broader", "deprecated_by", "not_to_confuse_with"):
            raw = concept.get(key)
            if raw is None and (key not in concept or paired or key != "not_to_confuse_with"):
                continue
            allow_list = key == "not_to_confuse_with" or (paired and key == "broader")
            allow_scalar = paired or key != "not_to_confuse_with"
            context = f"concept {cid}: '{key}'"
            if allow_scalar and isinstance(raw, str):
                targets = [raw]
            elif allow_list and isinstance(raw, list) and all(isinstance(t, str) for t in raw):
                targets = raw
            else:
                expected = "a string or list of strings" if allow_scalar and allow_list else (
                    "a string" if allow_scalar else "a list of strings"
                )
                raise GlossaryValidationError(f"{context} must be {expected}")
            if paired and len(targets) != len(set(targets)):
                raise GlossaryValidationError(f"{context} contains duplicate relationship IDs")
            for target in targets:
                if not target.strip():
                    raise GlossaryValidationError(f"{context} must not contain empty relationship IDs")
                if target not in known:
                    raise GlossaryValidationError(f"{context} references unknown concept {target}")
                if (key == "deprecated_by" or (upper and key == "broader")) and target not in concepts:
                    raise GlossaryValidationError(f"{context} must reference a concept in the same layer")
                if target == cid and key != "not_to_confuse_with":
                    raise GlossaryValidationError(f"{context} cannot reference itself")


def build_glossary_index(glossary: Any, *, upper_ontology: Any = None) -> GlossaryIndex:
    """Validate and index concepts, contract_refs, and ambiguous labels."""
    if not isinstance(glossary, dict):
        raise GlossaryValidationError("glossary payload must be a JSON object")

    concepts = glossary.get("concepts")
    if not isinstance(concepts, list) or not concepts:
        raise GlossaryValidationError("glossary must contain a non-empty 'concepts' list")

    concepts_by_id: dict[str, dict[str, Any]] = {}
    label_candidates: dict[str, set[str]] = defaultdict(set)
    ref_candidates: dict[str, set[str]] = defaultdict(set)
    suffix_candidates: dict[str, set[str]] = defaultdict(set)

    for idx, concept in enumerate(concepts):
        if not isinstance(concept, dict):
            raise GlossaryValidationError(f"concepts[{idx}] must be a JSON object")
        cid = concept.get("id")
        if not isinstance(cid, str) or not cid.strip():
            raise GlossaryValidationError(f"concepts[{idx}] is missing a non-empty string 'id'")
        cid = cid.strip()
        if cid in concepts_by_id:
            raise GlossaryValidationError(f"duplicate concept id: {cid}")

        canonicalize_unit(concept.get("unit"))

        concepts_by_id[cid] = concept

        pref_label = concept.get("pref_label")
        if isinstance(pref_label, str) and pref_label.strip():
            label_candidates[normalize_label(pref_label)].add(cid)
        elif pref_label is not None:
            raise GlossaryValidationError(f"concept {cid}: 'pref_label' must be a string")

        alt_labels = concept.get("alt_labels", [])
        if not isinstance(alt_labels, list) or not all(isinstance(item, str) for item in alt_labels):
            raise GlossaryValidationError(f"concept {cid}: 'alt_labels' must be a list of strings")
        for label in alt_labels:
            if label.strip():
                label_candidates[normalize_label(label)].add(cid)

        contract_refs = concept.get("contract_refs", [])
        if not isinstance(contract_refs, list) or not all(
            isinstance(item, str) for item in contract_refs
        ):
            raise GlossaryValidationError(
                f"concept {cid}: 'contract_refs' must be a list of strings"
            )
        for ref in contract_refs:
            ref_s = ref.strip()
            if ref_s:
                ref_candidates[ref_s].add(cid)
                # Also index bare metric/pointer suffixes, mirroring
                # check_glossary.py in pick-your-ai-research#544. Suffixes live in
                # their own index: they are only used when no exact ref matches, and
                # a suffix shared by several concepts is reported as ambiguous at
                # resolution time.
                if ":" in ref_s:
                    suffix = ref_s.split(":")[-1]
                    if suffix:
                        suffix_candidates[suffix].add(cid)

    upper_by_id = (
        _index_upper_ontology(upper_ontology, concepts_by_id)
        if upper_ontology is not None
        else {}
    )
    if upper_ontology is not None:
        terms_version = glossary.get("dictionary_version")
        upper_version = upper_ontology.get("dictionary_version")
        for document in (glossary, upper_ontology):
            if "dictionary_version" in document:
                version_value = document["dictionary_version"]
                if not isinstance(version_value, str) or not version_value.strip():
                    raise GlossaryValidationError("dictionary_version must be a nonblank string")
        if terms_version != upper_version:
            raise GlossaryValidationError("terms and upper dictionary versions differ")
    known_relationship_ids = set(concepts_by_id) | set(upper_by_id)
    _check_relationships(concepts_by_id, known_relationship_ids, paired=upper_ontology is not None)
    _check_relationships(upper_by_id, known_relationship_ids, paired=True, upper=True)

    ambiguous_labels: dict[str, tuple[str, ...]] = {
        label: tuple(sorted(cids))
        for label, cids in label_candidates.items()
        if len(cids) > 1
    }

    extra_ambiguous = glossary.get("ambiguous_labels")
    if extra_ambiguous is not None:
        if not isinstance(extra_ambiguous, dict):
            raise GlossaryValidationError("'ambiguous_labels' must be a JSON object")
        for raw_label, raw_candidates in extra_ambiguous.items():
            if not isinstance(raw_label, str) or not raw_label.strip():
                raise GlossaryValidationError("'ambiguous_labels' keys must be non-empty strings")
            cands = _extract_string_list(raw_candidates, f"ambiguous_labels[{raw_label!r}]")
            cleaned = []
            for cand in cands:
                cand_s = cand.strip()
                if not cand_s:
                    continue
                if cand_s not in concepts_by_id:
                    raise GlossaryValidationError(
                        f"ambiguous_labels[{raw_label!r}] references unknown concept {cand_s}"
                    )
                cleaned.append(cand_s)
            norm = normalize_label(raw_label)
            merged = set(ambiguous_labels.get(norm, ())) | set(cleaned)
            if len(merged) < 2:
                raise GlossaryValidationError(
                    f"ambiguous_labels[{raw_label!r}] must list at least two distinct candidate concepts"
                )
            ambiguous_labels[norm] = tuple(sorted(merged))

    version = glossary.get("glossary_version", glossary.get("dictionary_version", "unknown"))
    status = glossary.get("status", "draft")
    if not isinstance(version, str):
        raise GlossaryValidationError("'glossary_version' must be a string")
    if not isinstance(status, str):
        raise GlossaryValidationError("'status' must be a string")

    return GlossaryIndex(
        glossary_version=version,
        status=status,
        concepts_by_id=concepts_by_id,
        ambiguous_labels=dict(sorted(ambiguous_labels.items())),
        contract_ref_to_concepts={k: tuple(sorted(v)) for k, v in ref_candidates.items()},
        contract_ref_suffix_to_concepts={
            k: tuple(sorted(v)) for k, v in suffix_candidates.items()
        },
    )


def _make_finding(
    *,
    check: str,
    severity: str,
    location: str,
    field: str | None,
    message: str,
    concept_id: str | None = None,
    candidate_concepts: list[str] | None = None,
    replacement_concept_id: str | None = None,
    expected_unit: str | None = None,
    actual_unit: str | None = None,
    label: str | None = None,
    surface: str | None = None,
) -> dict[str, Any]:
    return {
        "actual_unit": actual_unit,
        "candidate_concepts": sorted(candidate_concepts) if candidate_concepts else [],
        "check": check,
        "concept_id": concept_id,
        "expected_unit": expected_unit,
        "field": field,
        "label": label,
        "location": location,
        "message": message,
        "replacement_concept_id": replacement_concept_id,
        "severity": severity,
        "surface": surface,
    }


def _compile_ambiguous_patterns(
    ambiguous_labels: dict[str, tuple[str, ...]],
) -> list[tuple[str, re.Pattern[str], tuple[str, ...]]]:
    patterns: list[tuple[str, re.Pattern[str], tuple[str, ...]]] = []
    for label, candidates in sorted(
        ambiguous_labels.items(), key=lambda item: (-len(item[0]), item[0])
    ):
        escaped = re.escape(label)
        pattern = re.compile(rf"(?<!\w){escaped}(?!\w)", re.IGNORECASE)
        patterns.append((label, pattern, candidates))
    return patterns


def _check_ambiguous_entry(
    entry: dict[str, Any],
    *,
    location: str,
    field_name: str | None,
    bound_concept_ids: tuple[str, ...],
    index: GlossaryIndex,
    patterns: list[tuple[str, re.Pattern[str], tuple[str, ...]]],
    name_keys: tuple[str, ...] = FIELD_NAME_KEYS,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add_match(surface: str, raw_text: str, matched_label: str, candidates: tuple[str, ...]) -> None:
        # A shared label is resolved if the entry is explicitly bound to a single
        # concept within that label's candidate set.
        if len(bound_concept_ids) == 1 and bound_concept_ids[0] in candidates:
            return
        key = (surface, matched_label)
        if key in seen:
            return
        seen.add(key)
        findings.append(
            _make_finding(
                check="ambiguous_label",
                severity="error",
                location=location,
                field=field_name,
                message=(
                    f"ambiguous {surface} {raw_text!r} matches label {matched_label!r}; "
                    f"disambiguate to one of: {', '.join(candidates)}"
                ),
                candidate_concepts=list(candidates),
                label=matched_label,
                surface=surface,
            )
        )

    for key in name_keys:
        val = entry.get(key)
        if isinstance(val, str) and val.strip():
            norm = normalize_label(val)
            if norm in index.ambiguous_labels:
                add_match("field_name", val, norm, index.ambiguous_labels[norm])

    value = entry.get("value")
    value_items = value if isinstance(value, list) else [value]
    for item in value_items:
        if isinstance(item, str) and item.strip():
            norm = normalize_label(item)
            if norm in index.ambiguous_labels:
                add_match("value", item, norm, index.ambiguous_labels[norm])

    for key in EXACT_LABEL_KEYS:
        if key in entry and entry[key] is not None:
            for item in _extract_string_list(entry[key], f"{location}.{key}"):
                if item.strip():
                    norm = normalize_label(item)
                    if norm in index.ambiguous_labels:
                        add_match("free_text_label", item, norm, index.ambiguous_labels[norm])

    for key in FREE_TEXT_LABEL_KEYS:
        if key in entry and entry[key] is not None:
            for item in _extract_string_list(entry[key], f"{location}.{key}"):
                if not item.strip():
                    continue
                norm = normalize_label(item)
                if norm in index.ambiguous_labels:
                    add_match("free_text_label", item, norm, index.ambiguous_labels[norm])
                for matched_label, pattern, candidates in patterns:
                    if pattern.search(item):
                        add_match("free_text_label", item, matched_label, candidates)

    return findings


def _check_concept_binding(
    *,
    concept_id: str,
    field_name: str,
    location: str,
    index: GlossaryIndex,
    check_unit: bool,
    raw_unit: Any,
    has_unit_key: bool,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    concept = index.concepts_by_id.get(concept_id)
    if concept is None:
        findings.append(
            _make_finding(
                check="unknown_concept",
                severity="error",
                location=location,
                field=field_name,
                concept_id=concept_id,
                message=f"field {field_name!r} references unknown concept {concept_id!r}",
            )
        )
        return findings

    # Check 4: Deprecated term check.
    deprecated_by = concept.get("deprecated_by")
    is_deprecated = concept.get("status") == "deprecated" or bool(deprecated_by)
    if is_deprecated:
        replacement = deprecated_by if isinstance(deprecated_by, str) and deprecated_by else None
        suffix = f"; use {replacement!r} instead" if replacement else ""
        findings.append(
            _make_finding(
                check="deprecated_term",
                severity="error",
                location=location,
                field=field_name,
                concept_id=concept_id,
                replacement_concept_id=replacement,
                message=f"field {field_name!r} references deprecated concept {concept_id!r}{suffix}",
            )
        )

    # Check 3: Unit compatibility check.
    if check_unit:
        expected_unit = canonicalize_unit(concept.get("unit"))
        if has_unit_key and raw_unit is not None and not isinstance(raw_unit, str):
            findings.append(
                _make_finding(
                    check="unit_mismatch",
                    severity="error",
                    location=location,
                    field=field_name,
                    concept_id=concept_id,
                    expected_unit=expected_unit,
                    actual_unit=repr(raw_unit),
                    message=(
                        f"field {field_name!r} ({concept_id}) has non-string unit "
                        f"{raw_unit!r}; expected {expected_unit!r}"
                    ),
                )
            )
            return findings

        actual_unit = canonicalize_unit(raw_unit) if has_unit_key else None
        if expected_unit is not None and actual_unit is None:
            findings.append(
                _make_finding(
                    check="unit_mismatch",
                    severity="error",
                    location=location,
                    field=field_name,
                    concept_id=concept_id,
                    expected_unit=expected_unit,
                    actual_unit=None,
                    message=(
                        f"field {field_name!r} ({concept_id}) is missing required unit "
                        f"{expected_unit!r}"
                    ),
                )
            )
        elif expected_unit is None and actual_unit is not None:
            findings.append(
                _make_finding(
                    check="unit_mismatch",
                    severity="error",
                    location=location,
                    field=field_name,
                    concept_id=concept_id,
                    expected_unit=None,
                    actual_unit=actual_unit,
                    message=(
                        f"field {field_name!r} ({concept_id}) specifies unit {actual_unit!r}, "
                        "but concept declares no unit (null)"
                    ),
                )
            )
        elif expected_unit != actual_unit:
            findings.append(
                _make_finding(
                    check="unit_mismatch",
                    severity="error",
                    location=location,
                    field=field_name,
                    concept_id=concept_id,
                    expected_unit=expected_unit,
                    actual_unit=actual_unit,
                    message=(
                        f"unit mismatch on {field_name!r} ({concept_id}): "
                        f"got {actual_unit!r}, expected {expected_unit!r}"
                    ),
                )
            )

    return findings


def _normalize_records_payload(
    records_payload: Any,
) -> tuple[list[tuple[str, dict[str, Any]]], list[tuple[str, Any]], dict[str, str]]:
    """Extract normalized field entries, ruleset pointers, and explicit mappings."""
    field_entries: list[tuple[str, dict[str, Any]]] = []
    ruleset_entries: list[tuple[str, Any]] = []
    mappings: dict[str, str] = {}

    if isinstance(records_payload, list):
        for idx, item in enumerate(records_payload):
            if not isinstance(item, dict):
                raise GlossaryValidationError(f"records[{idx}] must be a JSON object")
            if "fields" in item:
                fields = item["fields"]
                if not isinstance(fields, list):
                    raise GlossaryValidationError(f"records[{idx}].fields must be a list")
                for f_idx, field_obj in enumerate(fields):
                    if not isinstance(field_obj, dict):
                        raise GlossaryValidationError(
                            f"records[{idx}].fields[{f_idx}] must be a JSON object"
                        )
                    field_entries.append((f"records[{idx}].fields[{f_idx}]", field_obj))
            else:
                field_entries.append((f"records[{idx}]", item))
        return field_entries, ruleset_entries, mappings

    if not isinstance(records_payload, dict):
        raise GlossaryValidationError("records payload must be a JSON object or list")

    allowed_top_keys = {"records", "fields", "ruleset_pointers", "metrics", "mappings"}
    unknown_keys = sorted(set(records_payload) - allowed_top_keys)
    if unknown_keys:
        raise GlossaryValidationError(
            f"unsupported top-level keys in records payload: {', '.join(unknown_keys)}"
        )

    raw_mappings = records_payload.get("mappings", {})
    if raw_mappings is not None:
        if not isinstance(raw_mappings, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in raw_mappings.items()
        ):
            raise GlossaryValidationError("'mappings' must be an object mapping strings to strings")
        mappings = {k.strip(): v.strip() for k, v in raw_mappings.items()}

    if "records" in records_payload:
        records = records_payload["records"]
        if not isinstance(records, list):
            raise GlossaryValidationError("'records' must be a list")
        for idx, item in enumerate(records):
            if not isinstance(item, dict):
                raise GlossaryValidationError(f"records[{idx}] must be a JSON object")
            if "fields" in item:
                fields = item["fields"]
                if not isinstance(fields, list):
                    raise GlossaryValidationError(f"records[{idx}].fields must be a list")
                for f_idx, field_obj in enumerate(fields):
                    if not isinstance(field_obj, dict):
                        raise GlossaryValidationError(
                            f"records[{idx}].fields[{f_idx}] must be a JSON object"
                        )
                    field_entries.append((f"records[{idx}].fields[{f_idx}]", field_obj))
            else:
                field_entries.append((f"records[{idx}]", item))

    if "fields" in records_payload:
        fields = records_payload["fields"]
        if not isinstance(fields, list):
            raise GlossaryValidationError("'fields' must be a list")
        for idx, field_obj in enumerate(fields):
            if not isinstance(field_obj, dict):
                raise GlossaryValidationError(f"fields[{idx}] must be a JSON object")
            field_entries.append((f"fields[{idx}]", field_obj))

    for list_key in ("ruleset_pointers", "metrics"):
        if list_key in records_payload:
            items = records_payload[list_key]
            if not isinstance(items, list):
                raise GlossaryValidationError(f"'{list_key}' must be a list")
            for idx, item in enumerate(items):
                ruleset_entries.append((f"{list_key}[{idx}]", item))

    return field_entries, ruleset_entries, mappings


def check_records(
    glossary: Any,
    records_payload: Any,
    *,
    mode: str = "draft",
    upper_ontology: Any = None,
) -> dict[str, Any]:
    """Run Checks 1-4 against records using a glossary and optional upper ontology."""
    if mode not in VALID_MODES:
        raise GlossaryValidationError(f"mode must be one of {VALID_MODES}, got {mode!r}")

    index = build_glossary_index(glossary, upper_ontology=upper_ontology)
    patterns = _compile_ambiguous_patterns(index.ambiguous_labels)
    field_entries, ruleset_entries, mappings = _normalize_records_payload(records_payload)

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    mapped_count = 0
    total_coverage_targets = len(field_entries) + len(ruleset_entries)
    unmapped_severity = "warning" if mode == "draft" else "error"

    def record_finding(finding: dict[str, Any]) -> None:
        if finding["severity"] == "warning":
            warnings.append(finding)
        else:
            errors.append(finding)

    # Validate catalog / field observation entries.
    for location, entry in field_entries:
        field_name = None
        for key in FIELD_NAME_KEYS:
            candidate = entry.get(key)
            if isinstance(candidate, str) and candidate.strip():
                field_name = candidate.strip()
                break
        if field_name is None:
            raise GlossaryValidationError(
                f"{location} is missing a non-empty field identifier ({', '.join(FIELD_NAME_KEYS)})"
            )

        raw_cid = entry.get("concept_id") or entry.get("term_id") or mappings.get(field_name)
        bound_ids: tuple[str, ...] = ()
        if isinstance(raw_cid, str) and raw_cid.strip():
            bound_ids = (raw_cid.strip(),)

        for finding in _check_ambiguous_entry(
            entry,
            location=location,
            field_name=field_name,
            bound_concept_ids=bound_ids,
            index=index,
            patterns=patterns,
        ):
            record_finding(finding)

        if raw_cid is None or (isinstance(raw_cid, str) and not raw_cid.strip()):
            record_finding(
                _make_finding(
                    check="field_coverage",
                    severity=unmapped_severity,
                    location=location,
                    field=field_name,
                    message=f"field {field_name!r} has no mapped concept_id",
                )
            )
            continue

        if not isinstance(raw_cid, str):
            raise GlossaryValidationError(f"{location}.concept_id must be a string")

        cid = raw_cid.strip()
        if cid in index.concepts_by_id:
            mapped_count += 1
        for finding in _check_concept_binding(
            concept_id=cid,
            field_name=field_name,
            location=location,
            index=index,
            check_unit=True,
            raw_unit=entry.get("unit"),
            has_unit_key="unit" in entry,
        ):
            record_finding(finding)

    # Validate ruleset pointer / metric entries.
    for location, item in ruleset_entries:
        if isinstance(item, str):
            pointer = item.strip()
            if not pointer:
                raise GlossaryValidationError(f"{location} must not be empty")
            entry_dict: dict[str, Any] = {"pointer": pointer}
            explicit_cid = None
        elif isinstance(item, dict):
            pointer_val = None
            for key in RULESET_NAME_KEYS:
                candidate = item.get(key)
                if isinstance(candidate, str) and candidate.strip():
                    pointer_val = candidate.strip()
                    break
            if pointer_val is None:
                raise GlossaryValidationError(
                    f"{location} is missing a non-empty pointer/metric identifier"
                )
            pointer = pointer_val
            entry_dict = item
            explicit_cid = item.get("concept_id") or item.get("term_id")
        else:
            raise GlossaryValidationError(f"{location} must be a string or JSON object")

        resolved_cids: tuple[str, ...] = ()
        ambiguous_suffix_cids: tuple[str, ...] = ()
        if explicit_cid is not None:
            if not isinstance(explicit_cid, str) or not explicit_cid.strip():
                raise GlossaryValidationError(f"{location}.concept_id must be a non-empty string")
            resolved_cids = (explicit_cid.strip(),)
        elif pointer in mappings:
            resolved_cids = (mappings[pointer],)
        elif pointer in index.contract_ref_to_concepts:
            # An exact contract ref may deliberately cover several concepts; the
            # pointer is then checked against each of them below.
            resolved_cids = index.contract_ref_to_concepts[pointer]
        elif pointer in index.contract_ref_suffix_to_concepts:
            suffix_cids = index.contract_ref_suffix_to_concepts[pointer]
            if len(suffix_cids) == 1:
                resolved_cids = suffix_cids
            else:
                ambiguous_suffix_cids = suffix_cids

        for finding in _check_ambiguous_entry(
            entry_dict,
            location=location,
            field_name=pointer,
            name_keys=RULESET_NAME_KEYS,
            bound_concept_ids=resolved_cids,
            index=index,
            patterns=patterns,
        ):
            record_finding(finding)

        if ambiguous_suffix_cids:
            # A bare suffix shared by the contract_refs of several concepts is
            # ambiguous; it must not count as mapped.
            record_finding(
                _make_finding(
                    check="ambiguous_label",
                    severity="error",
                    location=location,
                    field=pointer,
                    message=(
                        f"ambiguous ruleset pointer {pointer!r} matches contract_refs of "
                        f"multiple concepts; disambiguate to one of: "
                        f"{', '.join(ambiguous_suffix_cids)}"
                    ),
                    candidate_concepts=list(ambiguous_suffix_cids),
                    label=pointer,
                    surface="ruleset_pointer",
                )
            )
            continue

        if not resolved_cids:
            record_finding(
                _make_finding(
                    check="field_coverage",
                    severity=unmapped_severity,
                    location=location,
                    field=pointer,
                    message=f"ruleset pointer {pointer!r} has no mapped concept_id",
                )
            )
            continue

        if all(cid in index.concepts_by_id for cid in resolved_cids):
            mapped_count += 1
        should_check_unit = isinstance(item, dict) and ("unit" in item or "value" in item)
        for cid in resolved_cids:
            for finding in _check_concept_binding(
                concept_id=cid,
                field_name=pointer,
                location=location,
                index=index,
                check_unit=should_check_unit,
                raw_unit=entry_dict.get("unit"),
                has_unit_key="unit" in entry_dict,
            ):
                record_finding(finding)

    sort_key = lambda f: (
        f["check"],
        f["location"],
        f["field"] or "",
        f["concept_id"] or "",
        f["label"] or "",
        f["message"],
    )
    errors.sort(key=sort_key)
    warnings.sort(key=sort_key)

    coverage_errors = sum(1 for e in errors if e["check"] in ("field_coverage", "unknown_concept"))
    coverage_warnings = sum(1 for w in warnings if w["check"] == "field_coverage")
    ambiguous_errors = sum(1 for e in errors if e["check"] == "ambiguous_label")
    unit_errors = sum(1 for e in errors if e["check"] == "unit_mismatch")
    deprecated_errors = sum(1 for e in errors if e["check"] == "deprecated_term")

    status = "fail" if errors else ("warn" if warnings else "pass")
    return {
        "ambiguous_label_count": len(index.ambiguous_labels),
        "ambiguous_labels": {k: list(v) for k, v in index.ambiguous_labels.items()},
        "checks": {
            "ambiguous_labels": {"error_count": ambiguous_errors},
            "deprecated_terms": {"error_count": deprecated_errors},
            "field_coverage": {
                "error_count": coverage_errors,
                "mapped": mapped_count,
                "total": total_coverage_targets,
                "warning_count": coverage_warnings,
            },
            "unit_compatibility": {"error_count": unit_errors},
        },
        "error_count": len(errors),
        "errors": errors,
        "glossary_version": index.glossary_version,
        "glossary_status": index.status,
        "mode": mode,
        "ok": len(errors) == 0,
        "status": status,
        "warning_count": len(warnings),
        "warnings": warnings,
    }


def format_human_report(report: dict[str, Any]) -> str:
    """Format a report dict into deterministic human-readable text."""
    cov = report["checks"]["field_coverage"]
    lines = [
        (
            f"Glossary checks ({report['mode']}): {report['status'].upper()} | "
            f"coverage {cov['mapped']}/{cov['total']} | "
            f"errors={report['error_count']} warnings={report['warning_count']}"
        )
    ]
    for w in report["warnings"]:
        lines.append(f"WARN  [{w['check']}] {w['location']}: {w['message']}")
    for e in report["errors"]:
        lines.append(f"ERROR [{e['check']}] {e['location']}: {e['message']}")
    return "\n".join(lines)


def _fail_closed_report(message: str, mode: str) -> dict[str, Any]:
    return {
        "ambiguous_label_count": 0,
        "ambiguous_labels": {},
        "checks": {
            "ambiguous_labels": {"error_count": 0},
            "deprecated_terms": {"error_count": 0},
            "field_coverage": {"error_count": 0, "mapped": 0, "total": 0, "warning_count": 0},
            "unit_compatibility": {"error_count": 0},
        },
        "error_count": 1,
        "errors": [
            _make_finding(
                check="input_validation",
                severity="error",
                location="<input>",
                field=None,
                message=message,
            )
        ],
        "glossary_version": None,
        "glossary_status": None,
        "mode": mode,
        "ok": False,
        "status": "fail",
        "warning_count": 0,
        "warnings": [],
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = argparse.ArgumentParser(
        description=(
            "Check catalog fields and ruleset pointers against a concept glossary "
            "(coverage, ambiguous labels, unit compatibility, deprecated terms)."
        )
    )
    parser.add_argument("--glossary", required=True, type=Path, help="Path to glossary JSON file")
    parser.add_argument(
        "--upper-ontology",
        type=Path,
        help=(
            "Optional matching Knowledge-Base dictionary/upper.json; enables cross-file "
            "ID and relationship validation for raw dictionary/terms.json"
        ),
    )
    parser.add_argument("--records", required=True, type=Path, help="Path to records/ruleset JSON file")
    parser.add_argument(
        "--mode",
        choices=VALID_MODES,
        default="draft",
        help="Validation mode: 'draft' warns on unmapped fields; 'strict' errors (default: draft)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit deterministic JSON output to stdout",
    )
    args = parser.parse_args(argv)

    try:
        glossary = load_json_file(args.glossary)
        records = load_json_file(args.records)
        upper_ontology = (
            load_json_file(args.upper_ontology) if args.upper_ontology is not None else None
        )
        if args.upper_ontology is not None and not isinstance(upper_ontology, dict):
            raise GlossaryValidationError("upper ontology payload must be a JSON object")
        report = check_records(
            glossary,
            records,
            mode=args.mode,
            upper_ontology=upper_ontology,
        )
    except GlossaryValidationError as exc:
        report = _fail_closed_report(str(exc), args.mode)
        if args.as_json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            print(f"ERROR [input_validation]: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(format_human_report(report))

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
