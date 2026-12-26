# Compatibility rules as data

This directory converts the eight prose compatibility-rule files in
[pick-your-ai-research](https://github.com/Pick-Your-AI/pick-your-ai-research)
`research/T1|T2|T3-*/rules/*.md` into machine-readable rulesets. It then runs them
with the frozen v1 reference evaluator against pinned real catalog records.

Everything here is a **research conversion, not an approved ruleset**. The prose
files say they are proposals pending research #40. The rulesets use the frozen
`contracts/v1` Ruleset grammar unchanged, and nothing in `contracts/v1` is
modified. Contract changes still go through research #40.

## What is here

| Path | Contents |
| --- | --- |
| `rulesets/*.ruleset.json` | One v1 `Ruleset` (schema 1.0.0) per prose file, 50 rules in total. Rule IDs reuse the prose IDs. |
| `coverage.json` | Maps every `##` section of every prose file to rule IDs. Each entry gives a disposition, the missing context it needs, and the outcomes it can reach. |
| `needs.json` | Every missing operand (`needs` tag), with a verbatim quote from the pinned prose or frozen contract showing why v1 cannot express it. |
| `results/evaluation.json` | Frozen-evaluator outcomes for every scenario, including sweeps across all real records of a kind. |
| `results/record-field-coverage.json` | For each catalog field a rule reads: how many real records carry it. |
| `scenarios/real-records.json` | Builds made only from pinned real records, with expected outcomes. |
| `scenarios/edge-cases.json`, `scenarios/edge-catalog.json` | Edge cases that need clearly labelled **SYNTHETIC** fixtures, for branches no real record reaches. |
| `sources.lock.json` | Research commit, git blob SHA of each prose file, and the blob SHA of every vendored file. |
| `vendor/research/` | Byte-identical, blob-pinned copies of the frozen evaluator, six v1 schemas and 62 real `catalog/proposals` records (MIT). |
| `tools/` | `rules_source.py` and `needs_source.py` are the source of truth. `compat.py` generates, runs and checks. |

## Dispositions

* **encoded**: v1 operands decide pass and fail as the prose specifies.
* **partial**: some branches are decided. The rest return `unknown`, never a pass.
* **applicability_only**: v1 can decide applicability (`skipped` versus applicable),
  but the assertion needs operands that do not exist yet, so it returns `unknown`.
* **retired_into**: the prose itself merges this section into a family, and
  `covered_by` names the rules. No duplicate rule ID is created.
* **referenced_external**: the rule is owned outside the eight files (W-R10, D-R2a/b),
  so it is not duplicated here.
* **non_rule_section**: the section describes tests or a hand-off and adds no rule.

## The `needs` convention

The v1 DSL has no "unknown" literal and no operands for many prose inputs (completeness
markers, per-component operator, joint support tuples, KV geometry, and others).
`needs(tag)` is a plain `eq` against the build pointer `/x-dq-needs/<tag>`. The frozen
build schema forbids extra root properties, so a valid build can never resolve that
pointer and the frozen evaluator always returns `unknown` for it. This keeps every
unresolved branch explicit and grep-able. A vNext ruleset should replace each tag with
a real operand. Three-valued logic then gives the prose semantics:

* An absence from an unmarked list stays `unknown`.
* A known violation still fails, because `all(false, unknown)` is `false`.
* An unknown scope stays `unknown` instead of being skipped.

## Running

```sh
python3 compatibility-rules/tools/compat.py check        # drift, pins, expectations, reachability, mapping
python3 compatibility-rules/tools/compat.py generate     # rewrite generated files after editing tools/*_source.py
python3 -m unittest discover -s compatibility-rules/tests -v
PYA_RESEARCH_ROOT=/path/to/pick-your-ai-research python3 compatibility-rules/tools/compat.py sources --research-root "$PYA_RESEARCH_ROOT"
```

The scripts use only the standard library. The schema tests use `jsonschema` and are
skipped when it is missing. The upstream source test needs a research checkout.

`check` verifies four things:

1. Vendored bytes match their pins.
2. The generated files are current.
3. Every scenario expectation holds.
4. For every rule, the set of observed outcomes equals its declared reachable set.

`sources` verifies four things against the pinned commit:

1. The set of prose rule files is exactly these eight.
2. Every `##` heading is mapped.
3. Every quote is verbatim.
4. Every pin matches upstream.

## Boundaries

* The frozen evaluator resolves one enabled selection per kind and role. Per-path
  quantification (EMB common scope), build-link relations and arithmetic
  (`M x S + H`, `accelerator_count x instances`) cannot be expressed. Each gap is
  listed in `needs.json`.
* The catalog contains no real ResourceEstimate records, so memory-fit rules stay `unknown`.
* `metrics` overrides appear only in synthetic edge scenarios. The frozen evaluator
  labels them a development override.
* An outcome is a rules-screen result. It does not certify deployment, measured
  capacity or quality.
