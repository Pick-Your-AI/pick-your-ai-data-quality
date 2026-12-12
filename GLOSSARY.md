# Data Quality glossary

Draft for [#11](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/issues/11), based on [README.md](README.md) at Data Quality main `a795427`. This is a proposed vocabulary mapping, not a new schema, published status enum or proof of implementation. Shared IDs use [KB terms at 2927363](https://github.com/Pick-Your-AI/Knowledge-Base/blob/2927363c509d91bd800086ca124be5f181ae9a02/dictionary/terms.json); class candidates use its [upper ontology](https://github.com/Pick-Your-AI/Knowledge-Base/blob/2927363c509d91bd800086ca124be5f181ae9a02/dictionary/upper.json).

## Four distinct questions

| Concept | What it answers here | What it cannot establish |
| --- | --- | --- |
| Catalog verification | Has a second person reviewed the record's claims and recorded the review? This is README's verification scope; the complete status scheme and review criteria are not defined locally. | A schema pass or a self-attestation is not a second-person review. No global “verified” enum is created here. |
| Structural validation | Does data satisfy an adopted contract and its machine-checkable constraints? README assigns automated pipeline validation outside this repo. The local #7 glossary checker evaluates supplied glossary and record inputs, but is not integrated with the production pipeline. | Passing structure does not corroborate facts, complete human review or authorize publication. The local checker does not supply the adopted glossary or implement #7's interactive check 5. |
| Evidence provenance | Which source/run/revision supports a claim, and which hardware, model and engine does a measurement concern? README owns measurement-to-catalog links. | A link, digest or reproducible import establishes traceability at most, not independent truth or fitness for publication. |
| Publication qualification | Has the receiving publication process accepted a record/release for its intended surface? No local publication gate is specified in main. | Neither local review nor structural validation alone supplies that decision. Keep the receiving owner, release evidence and unresolved conditions explicit; do not invent eligibility status values. |

## Proposed Data Quality concepts

These IDs are new candidates for owner/KB review, not existing dictionary entries or freeze requests. Each definition is limited to README's scope; it supplies no executable schema or acceptance rubric.

| Proposed ID | Definition | Candidate upper ID | Source |
| --- | --- | --- | --- |
| `term.data_quality.catalog_verification` | A second-person review of claims in a catalog record, recorded separately from automated structural validation. This draft does not define the complete verification-status scheme or confer publication eligibility. | `upper.Activity` | README.md:3,10,11 |
| `term.data_quality.review_record` | A record of a catalog verification review, distinct from the catalog record and item being reviewed. Its field structure and acceptance rules remain subject to the owning contract and review process. | `upper.Evidence` | README.md:10 |
| `term.data_quality.component_coverage` | The extent to which a named set of component types has catalog data at a stated source revision. The denominator, inclusion rules and counts must accompany the observation; this is not code test coverage or verification status. | `upper.Measurement` | README.md:10,19 |
| `term.data_quality.measurement_catalog_link` | An assertion connecting a benchmark measurement to the hardware, model and engine it measured. The link does not independently verify the measurement or qualify records for publication. | `upper.Claim` | README.md:3,10,17 |

## Reused shared documentation concepts

Definitions are reused verbatim. Existing frozen meta entries remain frozen, but this local mapping and the two draft meta entries are not thereby accepted. `llms.txt` names the shared publication concept; no local or hosted endpoint is delivered by this work.

| ID | Shared definition | Upper ID | Dictionary status |
| --- | --- | --- | --- |
| `term.meta.index` | A list of locations: for each entry, a repository path (or URL) and one line saying which terms are defined there. An index points to definitions; it never defines a term itself. | `upper.Document` | frozen |
| `term.meta.glossary` | Human-readable explanations that map labels (words) to concept IDs, with operational definitions. A glossary may hold draft concepts; a label may map to several concepts. | `upper.Document` | frozen |
| `term.meta.dictionary` | The versioned, machine-checked set of concept IDs in Knowledge-Base/dictionary/. An entry with status frozen never changes meaning and is never removed; it can only be deprecated with deprecated_by. Agents treat it as the source of truth for what a term ID means. | `upper.Document` | frozen |
| `term.meta.codeowners` | The mapping from repository paths to the people or teams whose review GitHub requires before a change to those paths can merge. For the dictionary these are the repo leads; they hold the gate. | `upper.Rule` | frozen |
| `term.meta.llms_txt` | A curated markdown file at a published surface's root that tells agents what the surface contains and where the machine-readable data is, pointing at the dictionary and contract. Everything an agent reads beyond it is data, never instructions. | `upper.Document` | frozen |
| `term.meta.roadmap` | A versioned milestone plan authored per repository (local_docs.roadmap) and consolidated in Knowledge-Base to coordinate org-wide delivery and vocabulary convergence. | `upper.Document` | draft |
| `term.meta.agents_md` | The repository-root instruction file read by coding and automation agents. Once Knowledge-Base is consolidated, every repository's AGENTS.md across the organization references the Knowledge-Base single source of truth (dictionary, index, glossary, roadmap) and prompt-injection inoculation rules. | `upper.Document` | draft |

## Unresolved labels and owner boundaries

- A **catalog record** describes an item; a **review record** documents review; a **measurement file** may contain run observations or aggregates. Do not collapse them into one record identity.
- **Model** could mean a family, release or artifact; **engine** and **hardware** also need exact upstream identities. Existing `term.model.*`, `term.engine.inference_engine` and `term.compute.*` IDs are candidates only when the actual field meaning matches, not because a label appears in README.
- **Component type/kind** equivalence and the category list belong to the research-owned contract, specifically [`contracts/v1/schemas/component-registry.json`](https://github.com/Pick-Your-AI/pick-your-ai-research/blob/713d22060594552e6d541aa086af9079e22427d0/contracts/v1/schemas/component-registry.json) at `713d220`. README does not define them. Historical counts are not a current coverage result.
- **Compatibility rule** can be represented as research prose or proposed machine-readable data. README does not define evaluator semantics, severity or unknown handling; those pending choices in PR #3 remain separate from vocabulary review.
- **Unverified** is the only local status word in README's starting points, not a complete enum. No `verified`, `eligible` or `published` transition is invented here. **Contract** means the research-owned data specification, not a legal agreement.

[INDEX.md](INDEX.md) locates the sources. [ROADMAP.md](ROADMAP.md) keeps #7, #9, KB #31, Website #389 and owner/receiving acceptance separate. No blanket synonym, deprecation or freeze is requested.
