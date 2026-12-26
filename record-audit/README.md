# Record audit: second-person verification worksheet

This folder has a reproducible audit of every catalog proposal in
[pick-your-ai-research](https://github.com/Pick-Your-AI/pick-your-ai-research) `catalog/proposals/`.
Each record is listed by its exact ID, with a reviewer worksheet for the second-person check.

> **Nothing here attests human verification.** The scripts are automated pre-checks.
> Every reviewer column in `out/worksheet.csv` is blank, and every row carries
> `automation_attestation = none: automated pre-check only; no human review recorded`.
> A record counts as verified only when two people fill in the reviewer columns
> and a research pull request changes the record's `verification_status`.

## Reconciling the count of 126

| Check | Result |
|---|---|
| Pinned commit | `fe54188d3116357adff7eeba27c8319e582dd3fd` (research `main`, 2026-12-20) |
| `catalog/proposals/*.json` at that commit | **126** files (plus `README.md`), 126 unique IDs |
| `catalog/proposals` tree id | `b2789190863c4bece9ac1d7bcaf73209f7be2e83` |
| Frozen `contracts/v1` catalog-item schema (`audit.py`) | 126 pass |
| `verification_status` values | 395 of 415 provenance entries are `unverified`; 20 are `verified` (3 records all-verified, 4 mixed, 119 all-unverified) |

The claim of 126 records matches the pinned commit exactly. `pin.json` records the pin, and `audit.py` exits with a `COUNT` blocker if the count changes.

## Results at the pin

Online observations are from 2026-12-22 (`out/source-checks.json`).

| Severity | Code | Count | Records |
|---|---|---:|---:|
| blocker | SRC-UNREACHABLE (HTTP 404) | 2 | 1 (`agent_framework.strands-agents-python`) |
| fix | SRC-MOVING: branch head, unversioned registry or `latest` locator | 29 | 18 |
| fix | VERSION-UNANCHORED: no locator pins the record version | 18 | 18 |
| review | PIN-UNAVAILABLE: no conventional tag/version URL resolved | 14 | 10 |
| review | SINGLE-SOURCE | 15 | 15 |
| review | NO-DESCRIPTION (optional field) | 12 | 12 |
| review | NO-RESEARCH-REF: no repo file outside proposals names the ID | 7 | 7 |
| review | DUP-NAME: same base name (variant or transport splits) | 6 | 6 |
| review | SRC-SELF: project-authored source (`cost_policy` and AMD GPU catalog refs) | 4 | 3 |
| review | ID-CONVENTION: corpus level | 1 | n/a |
| review | UNVERIFIED | 123 | 123 |

Other checks:

- **No structural problems:** no schema, tier, reference, duplicate-ID, duplicate-key or fixture-ID problems.
- **No duplicates:** there are no duplicate records. The six DUP-NAME rows are three intentional pairs:
  - OpenAI Agents JS / Python
  - GitHub issues read / write
  - GitHub MCP local / remote, the documented v1 transport split
- **Recorded digests match publisher bytes:** 94 of 94 SHA256 values recorded in provenance notes, across 22 records:
  - 63 GitHub blobs at a pinned commit, checked by git blob id and SHA256
  - 14 PyPI archive digests
  - 17 archive-member digests, read from the downloaded archive in memory; nothing is installed or run
- **Sources reachable:** 330 of 332 distinct cited sources responded. The 2 failures are the Strands docs pages above. A same-path page exists at `https://strandsagents.com/latest/documentation/docs/user-guide/concepts/tools/mcp-tools/`. It is only a candidate replacement: a reviewer must confirm that it supports the claim. [Research PR #537](https://github.com/Pick-Your-AI/pick-your-ai-research/pull/537) proposes replacement citations for Strands Agents Python and is still open upstream, so the 2-URL blocker remains until #537 merges.
- **70 records** have no exception other than `UNVERIFIED`, and **3 records** (`postgresql`, `redis-open-source`, `vector_database.pgvector`) have zero exceptions.

The full per-record list is in `out/EXCEPTIONS.md`, and in `out/exceptions.csv` for filtering.

## Files

| Path | What it is |
|---|---|
| `pin.json` | Research repo, commit, proposals tree and expected count |
| `audit.py` | Offline audit. Reads git objects only: no checkout, no network |
| `check_sources.py` | Optional online observations: reachability, candidate pinned locators, digest re-verification |
| `out/worksheet.csv` | One row per record: automated columns plus blank reviewer columns |
| `out/exceptions.csv`, `out/EXCEPTIONS.md` | Actionable exceptions, each with a suggested action |
| `out/summary.json` | Counts by kind, ID style, severity and code |
| `out/source-checks.json` | Dated online observations that `audit.py` merges |
| `tests/test_audit.py` | Unit tests plus a byte-for-byte reproduction test |

## Reproducing

```sh
# Offline, from any pick-your-ai-research clone that has the pinned commit.
# The schema check needs the research repo's pinned jsonschema/referencing.
python3 record-audit/audit.py --repo ../pick-your-ai-research \
    --source-checks record-audit/out/source-checks.json
python3 record-audit/audit.py --repo ../pick-your-ai-research --skip-schema   # without jsonschema

# Tests (standard library only). The reproduction test needs jsonschema and:
PYA_RESEARCH_REPO=../pick-your-ai-research python3 -m unittest discover -s record-audit/tests

# Refresh the online observations (about 410 read-only GETs, about 40 MB of PyPI archives)
python3 record-audit/check_sources.py --repo ../pick-your-ai-research
```

`audit.py` exits 1 while any blocker remains. Its outputs are deterministic for a given commit and `source-checks.json`.

## Worksheet columns

**Automated columns:**

| Column | Contents |
|---|---|
| `id`, `file`, `blob_sha` | Exact identity of the reviewed bytes |
| `kind` … `updated_at` | Record fields |
| `id_style` | Which of the coexisting ID conventions the record uses |
| `schema_v1` | `pass`, `fail` or `not-run` |
| `source_classes` | Per distinct source: `immutable` (commit-pinned or a PyPI file), `versioned`, `moving-pinnable`, `live-page` or `self-citation` |
| `version_anchored` | Whether any locator is fixed to `version`. `n/a-dated` covers date-versioned snapshots and the policy record |
| `digest_claims` | Recorded SHA256 count and re-verification results |
| `research_refs` | Repo files outside `catalog/proposals` that contain the exact ID, for offline traceability |
| `online_sources` | Reachable count from the dated online check |
| `exception_codes` | Exception codes for the record |
| `blockers`, `fixes`, `reviews` | Exception counts by severity |

**Reviewer columns (humans only):**

| Column | Contents |
|---|---|
| `reviewer_1`, `reviewer_1_date`, `reviewer_1_outcome`, `reviewer_1_notes` | First reviewer |
| `reviewer_2`, `reviewer_2_date`, `reviewer_2_outcome`, `reviewer_2_notes` | Second reviewer |
| `sources_rechecked_at` | When the sources were re-checked |
| `proposed_verification_status` | Status to propose in the research PR |
| `research_pr` | The research PR that applies the change |

Suggested outcomes are `verified`, `needs-change` and `reject`.

### Suggested review protocol

1. Clear every `blocker` and `fix` row for the record, or record why it does not apply. A candidate locator marked "resolved online" only means the URL exists. In monorepos the reviewer confirms that the tag belongs to the same package and version.
2. Check each `spec` field, license and status against a cited source at the pinned `blob_sha`.
3. The second reviewer must be a different person from the first reviewer and from the record's author.
4. Only then does a research PR set `provenance[].verification_status` to `verified`, a value the v1 enum already allows, and refresh `checked_at`. Data-quality never edits research records directly.

## Decisions still needed (not made here)

- **ID convention.** The 126 IDs use six styles:
  - `<kind>.<slug>` 38
  - `<slug>` 33
  - `evaluation-<slug>` 33
  - `cat.<kind>.<slug>` 18
  - `inference-<slug>` 3
  - `monitoring-<slug>` 1

  All six are valid under v1 (`^[a-z][a-z0-9._:-]{2,119}$`). Choosing one is an intake-rule or vNext decision through research #40. Renaming IDs would break pricebook references such as `cat.model.gpt54_openai`, so it needs a migration map. No ID is changed here.
- **Where reviewer identity lives.** v1 provenance has no reviewer field. Two options:
  - keep review records in this repo (this worksheet)
  - propose an item-level `x_` extension (allowed by `extensions`) or a vNext provenance field through #40

  Either way, `contracts/v1` stays frozen.
- **Whether mutable locators block `verified`.** These are `blob/main`, unversioned PyPI/npm documents and MCP registry `versions/latest`. This audit treats them as `fix`, not `blocker`.
- **Who reviews.** Choosing reviewers and assigning records is a maintainer decision.

## Limits

- Reachability and digest matches show that the cited bytes still exist. They do not show that a source supports a claim; only reviewers establish that.
- Online results are dated observations, and live pages change.
- Classification is heuristic and host-based. `live-page` sources such as vendor docs have no versioned form and need a human re-read.
