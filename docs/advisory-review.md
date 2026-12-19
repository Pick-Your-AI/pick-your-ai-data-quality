# Advisory review pilot

For a local rehearsal of issue #8, run `python3 scripts/advisory_review.py tests/fixtures/advisory_review.json`. The JSON report gives the current head, distinct reader count, three-person quorum and majority assessment. A valid transcript exits successfully regardless of quorum. No workflow or credentials are needed.

Prepare one trusted transcript per PR. Record the PR author's GitHub login and current human users with write access to the **base** repository in `eligible_humans`. Fork permissions and author association alone do not establish eligibility. Recheck eligibility when tallying. Use complete events in observed order, starting with a `head` event for the opening head SHA and including another for every push, even if the head returns to an earlier SHA. Never order votes by commit dates. Discard an incomplete or ambiguously ordered transcript.

A `created` event has a unique comment ID (string), login and plain-text body. The whole trimmed comment must match `/tribunal ai=yes|no|partial read=yes|no`, selecting one value per field. The latest valid command replaces a person's earlier ballot. An `edited` or `deleted` event supplies the original ID and revokes that comment. Submit a fresh comment to vote again. No event restores a superseded ballot. Every head event clears the ballots.

An existing comment may be edited repeatedly and then deleted once. After deletion, any later event for that ID invalidates the transcript, even across pushes.

Only eligible non-author readers with an active `read=yes` vote count. After quorum, a strict majority of those readers determines the advisory label. A tie or plurality leaves the label unset. This records reviewer judgment about authorship.

Before any live trial, have the repository owner review the collection method, permissions and fork handling. On several consenting PRs, record the head, time to three eligible readers, fraction reaching quorum, disputed or unset labels and any missed edits or pushes. Use those observations to decide whether to propose wider use. Branch protection and organization rollout require separate decisions.
