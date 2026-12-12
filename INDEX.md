# Data Quality vocabulary index

Source map for [#10](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/issues/10), checked against main `a795427` on 2026-12-12. Main has no local catalog, source-of-truth glossary or complete domain status enum. It does contain glossary and prompt-injection validators with tests and illustrative fixtures. [README.md](README.md) defines repository scope; the [glossary](GLOSSARY.md) proposes local term mappings and the [roadmap](ROADMAP.md) records remaining acceptance gates.

| Local source | What it establishes |
| --- | --- |
| [README.md](README.md) | Second-person catalog verification, review records, compatibility rules as data, component coverage and measurement-to-catalog links; ownership boundaries and historical work counts. |
| [AGENTS.md](AGENTS.md) | Contributor instructions, evidence distinctions and treatment of external text. |
| [.github/CODEOWNERS](.github/CODEOWNERS) | Routes repository review to the Data Quality maintainer team requested on #16, with brand-check exceptions routed to its maintainers and the brand-kit owners; it does not itself enable code-owner enforcement. |
| [.github/workflows/pullfrog.yml](.github/workflows/pullfrog.yml) | Manual caller-prompt agent entry point, not a domain-vocabulary source or demonstrated catalog consumer. |
| [docs/glossary-checks.md](docs/glossary-checks.md) / [scripts/check_glossary_terms.py](scripts/check_glossary_terms.py) | Describes and implements draft/strict checks for explicit concept coverage, ambiguity, units and deprecated IDs. It does not publish a glossary or run as downstream pipeline integration. |
| [tests/fixtures/glossary_checks_sample.json](tests/fixtures/glossary_checks_sample.json) / [tests/test_glossary_terms.py](tests/test_glossary_terms.py) | Illustrative glossary and record cases plus checker tests; not production catalog data or an adopted complete dictionary. |
| [docs/prompt-injection-inoculation.md](docs/prompt-injection-inoculation.md) / [scripts/check_prompt_injection_inoculation.py](scripts/check_prompt_injection_inoculation.py) | Documents the shared text boundary and a heuristic inoculation/doc checker and advisory record scanner; not proof of consumer adoption or a complete security boundary. |
| [tests/fixtures/prompt_injection_cases.json](tests/fixtures/prompt_injection_cases.json) / [tests/test_prompt_injection_inoculation.py](tests/test_prompt_injection_inoculation.py) | Synthetic prompt-injection cases and scanner tests; these are not a production data feed. |
| [GLOSSARY.md](GLOSSARY.md) / [ROADMAP.md](ROADMAP.md) | Draft concept mappings and milestones for the paired Knowledge-Base handback. |

## External owners and canonical paths

These are external repository paths, never files in Data Quality. Follow the owning source and its revision; do not copy contracts or turn README counts into current measurements.

| External source | Responsibility |
| --- | --- |
| [Research contracts/v1](https://github.com/Pick-Your-AI/pick-your-ai-research/tree/main/contracts/v1) | Versioned contract; changes through research #40. |
| [Research catalog/proposals](https://github.com/Pick-Your-AI/pick-your-ai-research/tree/main/catalog/proposals) | Proposed catalog records; presence is not verification or publication. |
| [Research research/](https://github.com/Pick-Your-AI/pick-your-ai-research/tree/main/research) | README points to T1/T2/T3 rules and market/T2-infrastructure measurements here; resolve concrete files at a pinned revision before counting or making claims. |
| [Schema repository](https://github.com/Pick-Your-AI/pick-your-ai-schema) | Database design, not second-person evidence review. |
| [Hardware repository](https://github.com/Pick-Your-AI/pick-your-ai-hardware) | Hardware records, not locally owned Data Quality records. |
| [Catalog pipeline](https://github.com/Pick-Your-AI/pick-your-ai-catalog-pipeline) | Automated pipeline validation and its receiving/release boundaries. |
| [Knowledge-Base dictionary](https://github.com/Pick-Your-AI/Knowledge-Base/tree/2927363c509d91bd800086ca124be5f181ae9a02/dictionary) | Actual concept IDs and per-entry statuses; some meta terms are frozen, other terms/upper classes remain draft. |

The [extracted report](https://github.com/Pick-Your-AI/Knowledge-Base/issues/5#issuecomment-7499796417) correctly finds only README domain prose. Its `Process/Event` suggestions are not actual upper IDs, and only “unverified” is locally attested: no complete status enum or type/kind equivalence is defined. “124 records,” “29 types,” “10 kinds” and “about 140 files” are README starting-point counts, not a fresh audit. PRs [#2](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/pull/2), [#3](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/pull/3), [#4](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/pull/4) and [#5](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/pull/5) remain separate proposed implementations; their artifacts are not main's accepted vocabulary.
