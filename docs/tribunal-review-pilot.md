# Advisory Tribunal review pilot

[Data Quality issue #8](https://github.com/Pick-Your-AI/pick-your-ai-data-quality/issues/8) proposes an advisory trial of three-person PR review. The pilot measures whether three eligible humans can read the same PR revision and whether recording an AI-authorship assessment helps reviewers.

## Record the pilot

1. Agree on a small set of Data Quality PRs and identify at least three human reviewers with write access for each PR. Exclude the PR author from voting.
2. Record the full PR head SHA with each reviewer's latest ballot. The upstream ballot format is `/tribunal ai=partial read=yes`, with AI choices `yes`, `no`, and `partial` and read choices `yes` and `no`. A `read=yes` ballot attests that the reviewer read that revision.
3. Record read quorum when three distinct eligible reviewers attest that they read the current head. Recount after an edit or withdrawal. Start a new tally whenever the head SHA changes.
4. Record the three AI vote counts. Assign an authorship verdict only when one choice has more than half the eligible ballots. Record an undetermined verdict if no choice has a majority.
5. Record how many PR revisions reach quorum, how long it takes to receive the third attestation, and whether the vote summary helps reviewers. Keep the trial advisory. Review the results before proposing adoption in other repositories.

## Offline findings

Synthetic tests ran the tally from the pinned [Tribunal workflow](https://github.com/verdantbloom/tribunal-review/blob/cd4afe1147d681584e93e0adefa539ab9e34ed8e/.github/workflows/tribunal.yml). Three eligible readers set `tribunal/certified` to success on the synthetic head. Editing or removing one vote restored pending status. A new head with a later committer timestamp started at zero.

The workflow assigned `tribunal:ai-generated` on a three-way split and when two of four ballots said `ai=yes`. Resolve the majority rule before using its authorship labels. The tally uses the commit's committer timestamp to filter comments. Verify that each attestation belongs to the current head SHA before relying on automatic vote reset.

The Data Quality lead maintainer can select the pilot PRs and confirm which eligible reviewers will participate. Evaluate fork PR handling and the workflow's write permissions for PRs, issues, and commit statuses before enabling automation.
