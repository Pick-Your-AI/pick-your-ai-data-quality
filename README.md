<!-- showcase:banner:start -->
<p align="center">
  <img src="docs/images/banner.png" alt="pick-your-ai-data-quality by Pick Your AI" width="100%">
</p>
<!-- showcase:banner:end -->

<!-- showcase:nav:start -->
**Pick Your AI** · [All repositories](https://github.com/Pick-Your-AI) · [Docs](docs/) · [Contributing](https://github.com/Pick-Your-AI/.github/blob/main/CONTRIBUTING.md) · [Security](https://github.com/Pick-Your-AI/.github/blob/main/SECURITY.md)
<!-- showcase:nav:end -->

<div align="center">

# Pick Your AI: Data Quality

<!-- showcase:badges:start -->
![Language Python](https://img.shields.io/badge/language-Python-115E59)
![Type Workspace](https://img.shields.io/badge/type-Workspace-0F766E)
![License MIT](https://img.shields.io/badge/license-MIT-115E59)
[![CI](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/actions/workflows/ci.yml/badge.svg)](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/actions/workflows/ci.yml)
<!-- showcase:badges:end -->

<!-- showcase:tagline:start -->
<!-- showcase:tagline:generated sha256=d49445bde81e64b050cf68453c29536b47f62e472e4bd9b337260cbd652698be -->
**Validate Pick Your AI catalog records against concept glossaries, unit rules, and prompt-injection checks.**
<!-- showcase:tagline:end -->

</div>

---

## About

Keeping the Pick Your AI catalog trustworthy through fail-closed verification checks, [second-person verification records](record-audit/README.md), concept-glossary enforcement, prompt-injection inoculation scanning, machine-readable compatibility rules, component-kind coverage tracking, and benchmark measurement links.

**Lead maintainer:** `@zwright8`
**Team:** `@Mattycodes69`, `@CompleteDotTech`

## Install

Requires Python 3.12+ (standard library only for both validators; `pytest` optional for running tests as in CI):

```bash
git clone https://github.com/Pick-Your-AI/pick-your-ai-data-quality.git
cd pick-your-ai-data-quality
```

## Quick Start

Run the full unit test suite (43 tests, stdlib `unittest` or `pytest`):

```bash
python3 -m unittest discover -s tests -v
```

Validate inoculation documentation in strict enforcing mode (exit `1` on any missing requirement):

```bash
python3 scripts/check_prompt_injection_inoculation.py \
  --docs docs/prompt-injection-inoculation.md AGENTS.md llms.txt \
  --strict --format text
```

Scan synthetic JSON fixtures for suspected prompt injections:

```bash
python3 scripts/check_prompt_injection_inoculation.py \
  --records tests/fixtures/prompt_injection_cases.json \
  --format json
```

## Usage

### Glossary Compliance Checker (`scripts/check_glossary_terms.py`)

Implements Checks 1–4 from [docs/glossary-checks.md](docs/glossary-checks.md) (status: `Proposed` for `#7`):

1. **Field coverage (`field_coverage`):** verifies every declared catalog field and ruleset pointer/metric maps to a valid `concept_id` (`--mode draft` warns; `--mode strict` fails closed; unknown concepts and repeated JSON keys always fail closed).
2. **Ambiguous label detection (`ambiguous_label`):** flags unbound or misbound field names, data values (such as `"4-bit"`), bare ruleset pointers matching multiple concepts, or free-text labels shared across concepts.
3. **Unit compatibility (`unit_compatibility`):** fails closed on missing or mismatched units and keeps base-10 (`GB`/`MB`) strictly separate from base-2 (`GiB`/`MiB`) while normalizing identical spellings.
4. **Deprecated term & upper-ontology checks (`deprecated_term`):** rejects deprecated concept references (surfacing `replacement_concept`) and validates glossary relationships against the paired upper ontology.

```bash
python3 scripts/check_glossary_terms.py \
  --glossary path/to/glossary.json \
  --records path/to/records.json \
  --mode strict --json
```

### Prompt-Injection Inoculation Scanner (`scripts/check_prompt_injection_inoculation.py`)

Implements the shared inoculation policy and recursive JSON scanner documented in [docs/prompt-injection-inoculation.md](docs/prompt-injection-inoculation.md) (`#9`):

- **`--docs`:** checks `llms.txt`, `AGENTS.md`, `SKILL.md`, and markdown docs for `untrusted_data_framing`, `directive_refusal`, and `citation_discipline` (requiring both `id` and `verification_status`).
- **`--records`:** recursively scans JSON files and directories (including JSON object keys and Base64 payloads following `=`) without mutating inputs, emitting deterministic `suspected_injection` findings in `json` or `text` format.

### Repository Layout

| Path | Contents |
| --- | --- |
| `record-audit/` | Reproducible audit of research catalog proposals and second-person review worksheet ([guide](record-audit/README.md)) |
| `scripts/check_glossary_terms.py` | Fail-closed glossary coverage, ambiguity, unit, upper-ontology, duplicate-key, and deprecation checker |
| `scripts/check_prompt_injection_inoculation.py` | Advisory / `--strict` inoculation doc validator and recursive JSON injection scanner |
| `docs/glossary-checks.md` | Specification for glossary compliance Checks 1–4 (`#7`) |
| `docs/prompt-injection-inoculation.md` | Shared untrusted-data inoculation block, scanner CLI guide, agent entry points, and fixture candidates (`#9`) |
| `tests/` | Unit tests (`test_glossary_terms.py`, `test_prompt_injection_inoculation.py`) and synthetic fixtures (`tests/fixtures/`) |
| `llms.txt` & `AGENTS.md` | Curated AI-reader entry point, inoculation rules, escalation route, and Pick Your AI brand guidelines |

## Development

CI (`.github/workflows/ci.yml`) runs `python -m pytest tests`, strict inoculation doc verification across `docs/prompt-injection-inoculation.md`, `AGENTS.md`, and `llms.txt`, and strict glossary validation against the passing sample in `tests/fixtures/glossary_checks_sample.json`. `.github/workflows/brand-check.yml` checks `AGENTS.md` brand parity in `warn` mode.

## Notes

### Scope and Companion Repositories

- **In scope here:** verification records and review status, fail-closed glossary and prompt-injection checks, machine-readable compatibility rules converted from research prose, coverage tracking for all 29 component types, and benchmark measurement links.
- **Not here:** the shared data contract ([pick-your-ai-research](https://github.com/Pick-Your-AI/pick-your-ai-research) `contracts/v1`, changes via research `#40`; starting points in `catalog/proposals/`, `research/T1|T2|T3-*/rules/`, and `research/*/measurements/`), database schema design ([pick-your-ai-schema](https://github.com/Pick-Your-AI/pick-your-ai-schema)), hardware records ([pick-your-ai-hardware](https://github.com/Pick-Your-AI/pick-your-ai-hardware)), and automated catalog snapshot publishing ([pick-your-ai-catalog-pipeline](https://github.com/Pick-Your-AI/pick-your-ai-catalog-pipeline)).
- **Synthetic fixtures:** everything under `tests/fixtures/` is synthetic test data; never cite fixture entries as real catalog records.

## License

MIT License. See [LICENSE](LICENSE).
