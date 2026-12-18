# Image Provenance — `Pick-Your-AI/pick-your-ai-data-quality`

Recorded per [`pick-your-ai-brand-kit/imagery.md`](https://github.com/Pick-Your-AI/pick-your-ai-brand-kit/blob/main/imagery.md) and `github-showcase-skill` Option A icon workflow.

## `assets/icon.png`

- **Used in:** `docs/images/banner.png`, `docs/images/card.svg`, `assets/social-preview.png` (and repository showcase surfaces)
- **Date (UTC):** `2026-12-18T02:06:53Z`
- **Tool:** `codex exec` (`codex-cli 0.178.0`)
- **Model:** `gpt-6.2-astra` (as reported in Codex session rollout)
- **Seed:** `not supported`
- **Requested:** 1 image per invocation × 4 serial candidate slots (round 1)
- **Selected candidate:** `r1-slot-2` — session `01a286dd-8147-7d11-a9d4-078840bf5861`, source `$CODEX_HOME/generated_images/01a286dd-8147-7d11-a9d4-078840bf5861/exec-7ccc6f6d-746d-460a-a0a9-724304c58395.png`
- **Selection rationale:** First QA survivor with bolder, clearer shield outline, check mark, boxes, and prominent amber spark at top centre (slots 1 and 3 rejected by OCR no-text; slot 4 survived with thinner lines).
- **Post-processing:** `showcase.py 1.0.0` (`ct-std-v1`) `content icon normalize --ground auto --strict --min-contrast 4.5 --ocr` (flat `#F0FDFA` background removed to transparent 1024 × 1024 RGBA, normalized inks `#0F766E` / `#B45309`, strict contrast and OCR verified)
- **Output SHA-256:** `471a4ae611352dbb50f691d6dd1a944dccae40f2a657100d36b6a9ce5f558da6`
- **Output size:** `121715 B` (118.9 KB)
- **Alt text:** Illustration: flat geometric teal shield containing a three-row checklist with a check mark and two empty boxes, plus a single amber spark dot at the top centre edge.
- **Raw candidates storage:** Local operator scratch workspace outside git (never committed)

### Candidate Evaluation (Round 1)

| Slot | Codex session ID | Source (`$CODEX_HOME`-relative) | Outcome |
| --- | --- | --- | --- |
| r1-slot-1 | `01a286dd-20d9-7323-af73-3f6910bc74ef` | `$CODEX_HOME/generated_images/01a286dd-20d9-7323-af73-3f6910bc74ef/exec-4385ad7c-9547-4ae4-ab23-0678d2805ecb.png` | Rejected (`no-text:`) |
| r1-slot-2 | `01a286dd-8147-7d11-a9d4-078840bf5861` | `$CODEX_HOME/generated_images/01a286dd-8147-7d11-a9d4-078840bf5861/exec-7ccc6f6d-746d-460a-a0a9-724304c58395.png` | **Selected** (`qa=warn`, `121715 B` normalized) |
| r1-slot-3 | `01a286dd-f8ba-70e3-9224-f477d6ae8026` | `$CODEX_HOME/generated_images/01a286dd-f8ba-70e3-9224-f477d6ae8026/exec-ec6aaa20-d32d-4abd-9c51-46a8e535c4c3.png` | Rejected (`no-text:`) |
| r1-slot-4 | `01a286de-6711-7552-9e0a-b69447127641` | `$CODEX_HOME/generated_images/01a286de-6711-7552-9e0a-b69447127641/exec-60905998-6899-4cd6-9278-7be61725400d.png` | Not selected (`qa=warn`, superseded by slot 2) |

### Verbatim Prompt

```text
NEON NIGHT REPO ICON · Pick-Your-AI/pick-your-ai-data-quality

Create one square 1024 × 1024 px image of a single repository glyph.
Use a simple geometric silhouette with a luminous outline and one accent spark.
Fill the entire background with one perfectly flat #F0FDFA colour: no vignette, texture, gradient, shadow or glow in the background. Keep the glyph inside the central 688 × 688 px square.
Size class TALL: spans close to the full 688 px height and is about 400 to 600 px wide.

GLYPH: Shield holding a three-row checklist. A tall pointed-base shield outline. Inside it, three short horizontal record rows stacked evenly, each a thin rounded bar; the top row has a simple check mark at its left end and the other two rows have small empty square boxes at their left ends. Every shape is a thin continuous outline with no writing. Flat geometric shapes, even stroke weight, nothing else.
SPARK PLACEMENT: One small filled round dot at the top centre edge of the shield.
PALETTE: outline #0F766E, glow #14B8A6; one spark in #B45309.
The spark is the only filled shape and the only element in #B45309; keep the
glyph outline in #0F766E so the spark remains distinct at small sizes.

No text, letters, numbers, words, logos, brand marks, human figures or third-party IP.

Produce one image.
The lock pass renders assets/icon.png as a flat glyph in the family's light-surface
inks, without a tile or glow. Do not render the repository name in the image.
```
