# Glossary Checks Specification

**Status:** `Proposed` (implements Checks 1–4 for [Pick-Your-AI/pick-your-ai-data-quality#7](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/issues/7); not yet adopted org-wide pending glossary freeze and downstream pipeline integration).

## Scope

`scripts/check_glossary_terms.py` validates catalog field observations and ruleset pointers/metrics against a concept glossary following the `contracts/v1/glossary/terms.json` structure proposed in `pick-your-ai-research#544` and `Knowledge-Base#12`.

It implements Checks 1–4 from `#7`:

1. **Field coverage (`field_coverage`)**: Every declared catalog field and ruleset pointer/metric must map to a valid `concept_id` (explicitly on the entry, via `mappings`, or for ruleset pointers/metrics via `contract_refs`).
   - `--mode draft`: unmapped fields/pointers emit warnings (exit `0` if no other errors).
   - `--mode strict`: unmapped fields/pointers emit errors (exit `1`).
   - Unknown `concept_id` references (`unknown_concept`) always fail closed (exit `1`).
2. **Ambiguous label detection (`ambiguous_label`)**: Flags unbound or mis-bound field names, data values (e.g., `"4-bit"`), or free-text labels matching any label shared by more than one concept (or declared in the optional `ambiguous_labels` table), surfacing sorted `candidate_concepts`. When a field name, value, or label matches a shared label, binding the entry explicitly to a single valid candidate `concept_id` resolves the ambiguity. A ruleset pointer/metric that resolves through `contract_refs` to more than one concept (for example a bare suffix `tps` shared by `research:bench-a:tps` and `research:bench-b:tps`) is also an `ambiguous_label` error and does not count as mapped; use the full contract ref, an explicit `concept_id`, or a `mappings` entry.
3. **Unit compatibility (`unit_compatibility`)**: Verifies each mapped field's `unit` matches the concept's declared `unit`. Missing units on unit-bearing concepts, units supplied on unitless (`null`) concepts, and mismatched units such as `GB` vs `GiB` fail closed (exit `1`).
   - `GB` and `GiB` are strictly distinct.
   - Semantically identical unit spellings (`GB (10^9 bytes)` -> `GB`, `bits/parameter` <-> `bits_per_parameter`) are normalized without blurring binary vs. decimal prefixes.
4. **Deprecated term check (`deprecated_term`)**: Rejects references to any concept with `status == "deprecated"` or `deprecated_by` set, surfacing `replacement_concept_id` when defined.

Check 5 from `#7` (resolving or asking the user about ambiguous terms in conversational/voice input before reaching rules) is out of scope for static record checks and belongs in interactive input consumers.

## CLI Usage

```bash
python3 scripts/check_glossary_terms.py \
  --glossary path/to/terms.json \
  --records path/to/records.json \
  --mode draft \
  --json
```

### Flags

- `--glossary PATH`: Path to the glossary JSON file (`{"concepts": [...]}`).
- `--records PATH`: Path to the catalog/ruleset JSON file (`{"records": [...], "fields": [...], "ruleset_pointers": [...], "mappings": {...}}` or a list of record/field objects).
- `--mode {draft,strict}`: Validation strictness for unmapped fields/pointers (`draft` warns; `strict` errors). Default: `draft`.
- `--json`: Emit deterministic, sorted JSON output to stdout.

### Exit Codes

- `0`: All checks passed (or only `field_coverage` warnings in `--mode draft`).
- `1`: One or more errors, structural/JSON validation failures, or unreadable files (fail closed).

## Proposed Answers to Issue #7 Questions

1. **Should a missing term be a warning during the draft and an error after v1.1?**
   **Proposed: Yes.** Run `--mode draft` while the glossary and `Knowledge-Base` repository hand-backs remain in draft so coverage gaps are visible without blocking contributors, then switch automated gates to `--mode strict` once a glossary/dictionary version is frozen and adopted for downstream consumers.
2. **Which component types first?**
   **Proposed:** Prioritize rule-referenced pointers and metrics first—specifically `model`, `accelerator`, `compute_profile`, `inference_engine`, and `context_policy` / context-related fields—before expanding across all 29 component types alongside `pick-your-ai-schema#7` and `pick-your-ai-catalog-pipeline`.
