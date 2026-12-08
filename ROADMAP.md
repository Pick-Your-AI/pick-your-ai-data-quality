# Data Quality vocabulary roadmap

Draft for [#10–14](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/issues/10), as of 2026-12-08. These milestones do not transfer work ownership or accept catalog data.

| Milestone | Status | Remaining evidence |
| --- | --- | --- |
| Review and publish the local vocabulary foundation | in_progress | Independent review/merge of INDEX, GLOSSARY, ROADMAP and agent instructions; reconcile the paired KB draft (#10, #11, #13). |
| Confirm domain concepts and owning contracts | planned | Review proposed term.data_quality meanings, resolve type/kind and record/model senses against owners' definitions, and keep #7's consumer checks separate. |
| Confirm review ownership and effective gate | planned | Review the README-lead CODEOWNERS mapping, reconcile individual/team ownership with KB, and verify required code-owner settings in both repositories (#12). |
| Converge handback and choose any freezes | planned | Receiving review, resolved concepts and owner/gate evidence before handback ready; no new freeze requested (#13). |
| Verify publication and actual consumer adoption | planned | Website/pipeline owners establish eligible release inputs and canonical endpoints; actual consumers adopt/test the rule before #9/#14 can claim hosted behavior. |

The README names `@zwright8`; the fanout issue proposes `@Pick-Your-AI/lead-maintainers-data-quality`, and the KB path rule also names that team plus review-leads. The local CODEOWNERS proposal follows the documented individual lead, whose current write access was checked. It does not resolve the cross-repository owner alignment or enable required review settings. No permissions or branch rules are changed here.

## Keep adjacent work separate

- [#7](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/issues/7): proposed field-to-term, ambiguity, unit and deprecation checks; a glossary mapping does not implement catalog validation. Contract/schema/pipeline owners retain their work.
- [#9](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/issues/9): generated public entry points, shared-consumer inoculation and behavioral fixtures. Its example export URLs are placeholders, not an existing Data Quality API.
- [KB #31](https://github.com/Pick-Your-AI/Knowledge-Base/pull/31): independent lifecycle regression tests for the existing dictionary gate; this handback neither adds duplicate tests nor asserts all consumer usage is checked.
- [Website #389](https://github.com/Pick-Your-AI/pick-your-ai-website/pull/389): prepared website AI-reader source, separate from eligible-release generation, live publication and consumer adoption. This repository adds no competing hosted llms endpoint.

The local [AGENTS.md](AGENTS.md) adopts the external-text boundary for coding/research work. The manual Pullfrog workflow accepts caller input; its consumption of AGENTS.md is unverified. Candidate synthetic fixture surfaces are issue/PR excerpts, vendor descriptions, quoted research, review notes and imported measurement descriptions at the actual consumer. No runtime fixture results are claimed here.

The paired `vocab/pick-your-ai-data-quality.yaml` stays `handback: draft` and `freeze_request: []`. Existing concept statuses remain unchanged. Completion of these docs is not evidence that catalog claims are correct, records are publication-qualified, or organization-wide rollout has occurred.
