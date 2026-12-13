import unittest

from scripts.check_process_vocabulary import Lint, process_dictionary


class ProcessVocabularyTests(unittest.TestCase):
    def setUp(self):
        concepts = [
            dict(id="term.meta." + label, pref_label=label, status=status,
                 definition=definition, broader="upper.Document")
            for label, status, definition in [
                ("index", "draft", "Lists sources."), ("dictionary", "frozen", "Versioned concepts.")
            ]
        ]
        self.lint = Lint(process_dictionary({"concepts": concepts}))
        self.row = {"id": "term.meta.index", "definition": "Lists sources.", "label": "index"}

    def check(self, row, *levels):
        self.lint.vocab({"terms": [row]}, "fixture.yaml")
        self.assertEqual([item["level"] for item in self.lint.findings], list(levels))

    def test_valid_canonical_draft(self):
        self.check(dict(self.row, status="draft", upper="upper.Document"))

    def test_domain_index(self):
        self.check(dict(self.row, id="term.database.index", definition="Database lookup."))

    def test_wrong_status(self):
        self.check(dict(self.row, status="frozen"), "error")

    def test_swapped_definition_and_label(self):
        self.check(dict(self.row, definition="Versioned concepts.", label="dictionary"), "error", "error")

    def test_paraphrase_requests_review(self):
        self.check(dict(self.row, definition="Lists paths to definitions."), "review")

    def test_issue_body_and_comments(self):
        self.lint.issue({"body": "term.meta.unknown is a draft.", "comments": [{"body": "Draft dictionary?"}]}, "issue")
        self.assertEqual([f["level"] for f in self.lint.findings], ["error", "review", "review"])

    def test_prose_in_index_milestones_and_domain_meanings(self):
        self.lint.vocab({
            "terms": [dict(self.row, id="term.database.key", definition="See term.meta.missing.")],
            "index": [{"what": "Use a draft dictionary."}],
            "roadmap": [{"milestone": "Freeze term.meta.unknown."}],
        }, "v")
        self.assertEqual(
            [(f["level"], f["location"]) for f in self.lint.findings],
            [("error", "v:terms[0].definition:1"), ("review", "v:terms[0].definition:1"),
             ("review", "v:index[0].what:1"), ("error", "v:roadmap[0].milestone:1"),
             ("review", "v:roadmap[0].milestone:1")])

    def test_reference_containers_reject_scalars_and_non_string_members(self):
        for bad in ["term.meta.index", {"id": "term.meta.index"}, [123], None]:
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, "freeze_request"):
                    self.lint.vocab({"terms": [], "freeze_request": bad}, "v")
                with self.assertRaisesRegex(ValueError, "not_to_confuse_with"):
                    self.lint.vocab({"terms": [dict(self.row, not_to_confuse_with=bad)]}, "v")

    def test_explicit_draft_can_propose_new_process_id(self):
        self.check(dict(self.row, id="term.meta.visibility", status="draft"), "review")

    def test_unknown_reference_from_domain_entry(self):
        self.check(dict(self.row, id="term.database.index", not_to_confuse_with=["term.meta.ix"]), "error")
