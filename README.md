# Pick Your AI: Data Quality

Keeping the Pick Your AI catalog trustworthy: second-person verification of records, compatibility rules written as data, coverage of every component type, and benchmark measurements tied to the hardware, model and engine they measured.

**Lead maintainer:** zwright (@zwright8)
**Team:** casualsmoker (@Mattycodes69), CompleteTech (@CompleteDotTech)

## Scope

- **Here:** verification status and review records, machine-readable compatibility rules converted from the research prose, coverage tracking for all 29 component types, and the measurement-to-catalog links.
- **Not here:** the contract itself ([pick-your-ai-research](https://github.com/Pick-Your-AI/pick-your-ai-research) `contracts/v1`, changes via research #40), the database design ([pick-your-ai-schema](https://github.com/Pick-Your-AI/pick-your-ai-schema)), hardware records ([pick-your-ai-hardware](https://github.com/Pick-Your-AI/pick-your-ai-hardware)), and automated pipeline validation ([pick-your-ai-catalog-pipeline](https://github.com/Pick-Your-AI/pick-your-ai-catalog-pipeline)).

## Open work

Tracked in internal-discussion:

- #49 Link benchmark measurements to catalog items
- #50 Turn the prose compatibility rules into machine-readable rules
- #51 Fill the 10 component kinds that have no data
- #52 Verify the 124 catalog records

Starting points in research: `catalog/proposals/` (124 unverified records), `research/T1|T2|T3-*/rules/` (prose rules), `research/market/measurements/` and `research/T2-infrastructure/measurements/` (about 140 measurement files).

## Vocabulary foundation

See [INDEX.md](INDEX.md), [GLOSSARY.md](GLOSSARY.md), [ROADMAP.md](ROADMAP.md) and [AGENTS.md](AGENTS.md). The paired Knowledge-Base handback remains a draft pending concept, owner and receiving review.
