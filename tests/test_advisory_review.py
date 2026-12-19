import json
import unittest
from pathlib import Path

from scripts.advisory_review import tally


class AdvisoryReviewTests(unittest.TestCase):
    def setUp(self):
        self.sample = json.loads((Path(__file__).parent / "fixtures/advisory_review.json").read_text())
        self.events = self.sample["events"]

    def vote(self, who, answer="ai=yes read=yes"):
        self.events.append({"type": "created", "id": str(len(self.events)), "login": who,
                            "body": "/tribunal " + answer})

    def check(self, readers, label=None):
        result = tally(self.sample)
        self.assertEqual((result["readers"], result["quorum_met"], result["advisory_label"]),
                         (readers, readers >= 3, label))

    def test_majority(self):
        self.check(3, "AI-assisted")
        self.vote("ONE", "ai=no read=yes")
        self.check(3, "human-authored")
        self.vote("two")
        self.vote("three")
        self.check(3, "AI-generated")

    def test_author_fork_writer_and_quoted_text(self):
        self.events.pop()
        self.vote("author")
        self.vote("fork-owner")
        self.vote("three", "ai=yes read=yes\nextra")
        self.check(2)

    def test_edits_and_deletions(self):
        self.vote("one", "ai=yes read=no")
        self.check(2)
        self.events.append({"type": "edited", "id": "4"})
        self.check(2)
        self.vote("one")
        self.check(3)
        self.events.append({"type": "deleted", "id": "2"})
        self.check(2)

    def test_push_and_return_to_previous_sha(self):
        self.events += [{"type": "head", "sha": "b" * 40}, self.events[0]]
        self.events.append({"type": "edited", "id": "1"})
        self.check(0)
        self.vote("one")
        self.check(1)

    def test_deleted_comment_cannot_change_or_be_recreated(self):
        self.events.append({"type": "deleted", "id": "1"})
        self.check(2)
        for event in ({"type": "edited", "id": "1"},
                      {"type": "deleted", "id": "1"}, self.events[1]):
            with self.subTest(kind=event["type"]), self.assertRaises(ValueError):
                tally({**self.sample, "events": [*self.events, event]})
        self.events.extend([{"type": "head", "sha": "b" * 40},
                            {"type": "edited", "id": "1"}])
        with self.assertRaises(ValueError):
            tally(self.sample)

    def test_repeated_edits_then_deletion_leave_replacement_vote_intact(self):
        self.vote("one", "ai=no read=yes")
        for kind in ("edited", "edited", "deleted"):
            self.events.append({"type": kind, "id": "1"})
            self.check(3, "human-authored")

    def test_logins_are_canonical_across_author_acl_and_ballots(self):
        self.sample["author"] = " ONE "
        self.sample["eligible_humans"] += ["two "]
        self.vote(" TWO ")
        self.check(2)
        self.sample["author"] = "other"
        self.sample["eligible_humans"] = ["one", "two", "two "]
        self.check(2)

    def test_incomplete_events(self):
        self.events.append({"type": "deleted", "id": "missing"})
        with self.assertRaises(ValueError):
            tally(self.sample)
