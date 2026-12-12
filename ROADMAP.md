# Data Quality vocabulary roadmap

Draft for [#10–14](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/issues/10), as of 2026-12-12. These milestones do not transfer work ownership or accept catalog data.

| Milestone | Status | Remaining evidence |
| --- | --- | --- |
| Review and publish the local vocabulary foundation | in_progress | Independent review/merge of INDEX, GLOSSARY, ROADMAP and agent instructions; reconcile the paired KB draft (#10, #11, #13). |
| Confirm domain concepts and owning contracts | planned | Review proposed term.data_quality meanings, resolve type/kind and record/model senses against owners' definitions, and keep #7's consumer checks separate. |
| Confirm review ownership and effective gate | planned | Review the README-lead CODEOWNERS mapping, reconcile individual/team ownership with KB, and verify required code-owner settings in both repositories (#12). |
| Converge handback and choose any freezes | planned | Receiving review, resolved concepts and owner/gate evidence before handback ready; no new freeze requested (#13). |
| Verify publication and actual consumer adoption | planned | Website/pipeline owners establish eligible release inputs and canonical endpoints; actual consumers adopt/test the rule before #9/#14 can claim hosted behavior. |

The README names `@zwright8`; the fanout issue and KB path rule name `@Pick-Your-AI/lead-maintainers-data-quality` (plus `@Pick-Your-AI/review-leads` in KB). The local CODEOWNERS mapping follows the requested Data Quality team slug to align with KB's path rule. Confirm that this team is the intended representation of the README's individual lead and verify effective required-review settings; this change does not establish either. No permissions or branch rules are changed here.

## Keep adjacent work separate

- [#7](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/issues/7): local glossary validator, tests and illustrative fixtures now cover checks 1–4 in draft/strict modes. This does not supply the adopted glossary, validate production catalog inputs, or implement issue check 5's conversational resolution; contract/schema/pipeline and interactive consumer owners retain those integrations.
- [#9](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/issues/9): the repo has a standard inoculation document, heuristic checker/scanner, and synthetic adversarial fixtures/tests. Generated public entry points and adoption by actual shared consumers remain separate; example export URLs are placeholders, not an existing Data Quality API.
- [KB #31](https://github.com/Pick-Your-AI/Knowledge-Base/pull/31): independent lifecycle regression tests for the existing dictionary gate; this handback neither adds duplicate tests nor asserts all consumer usage is checked.
- [Website #389](https://github.com/Pick-Your-AI/pick-your-ai-website/pull/389): prepared website AI-reader source, separate from eligible-release generation, live publication and consumer adoption. This repository adds no competing hosted llms endpoint.

The local [AGENTS.md](AGENTS.md) adopts the external-text boundary for coding/research work. The manual Pullfrog workflow accepts caller input; its consumption of AGENTS.md is unverified. Current synthetic fixtures cover examples at the checker boundary, not full behavior in each actual consumer. Candidate future consumer fixtures include issue/PR excerpts, vendor descriptions, quoted research, review notes and imported measurement descriptions. No hosted/runtime consumer results are claimed here.

The paired `vocab/pick-your-ai-data-quality.yaml` stays `handback: draft` and `freeze_request: []`. Existing concept statuses remain unchanged. Completion of these docs is not evidence that catalog claims are correct, records are publication-qualified, or organization-wide rollout has occurred.
