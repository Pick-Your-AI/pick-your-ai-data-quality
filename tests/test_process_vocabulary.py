import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts.check_process_vocabulary import Lint, main, process_dictionary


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
        self.check(dict(self.row, id="term.meta.visibility", status="draft",
                        label="visibility", definition="Classifies a page's readership."), "review")

    def test_draft_requires_its_own_definition(self):
        proposal = {"id": "term.meta.visibility", "status": "draft", "label": "visibility"}
        for fields in ({}, {"definition": None}, {"definition": "  "},
                       {"definition": "Lists sources."}, {"definition": " Versioned  concepts. "}):
            with self.subTest(fields=fields):
                self.lint.findings.clear()
                self.lint.vocab({"terms": [{**proposal, **fields}]}, "v")
                self.assertTrue(any(item["level"] == "error" for item in self.lint.findings))

    def test_process_definitions_check_references_including_drafts(self):
        for term_id in ("term.meta.index", "term.meta.visibility"):
            with self.subTest(term_id=term_id):
                self.lint.findings.clear()
                row = dict(self.row, id=term_id, status="draft", definition="First line.\nSee term.meta.absent.")
                self.lint.vocab({"terms": [row]}, "v")
                self.assertEqual([f["location"] for f in self.lint.findings if f["level"] == "error"],
                                 ["v:terms[0].definition:2"])

    def test_unknown_declaration_and_embedded_reference_are_both_reported(self):
        self.lint.vocab({"terms": [{"id": "term.meta.typo", "definition": "See term.meta.absent."}]}, "v")
        self.assertCountEqual([f["location"] for f in self.lint.findings if f["level"] == "error"],
                              ["v:terms[0]", "v:terms[0].definition:1"])

    def test_null_body_and_blank_optional_sections_do_not_hide_later_findings(self):
        self.lint.vocab({"terms": [], "notes": None, "index": None, "roadmap": None}, "v")
        self.lint.issue({"body": None, "comments": [{"body": "See term.meta.absent."}]}, "i")
        self.assertEqual(self.lint.findings[0]["location"], "i:comments[0]:1")
        self.assertEqual(self.lint.findings[0]["level"], "error")

    def test_repeated_flags_keep_all_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            dictionary = base / "dictionary.json"
            dictionary.write_text(json.dumps({"concepts": list(self.lint.terms.values())}))
            bad, good = base / "bad.json", base / "good.json"
            bad.write_text(json.dumps({"body": "term.meta.absent", "terms": [dict(self.row, status="frozen")]}))
            good.write_text(json.dumps({"body": "", "terms": []}))
            for flag in ("--issue", "--vocab"):
                argv = ["lint", "--dictionary", str(dictionary), flag, str(bad), str(good), flag, str(good)]
                output = io.StringIO()
                with self.subTest(flag=flag), patch("sys.argv", argv), redirect_stdout(output), patch(
                    "scripts.check_process_vocabulary.load_vocab", side_effect=lambda p: json.loads(p.read_text())
                ):
                    self.assertEqual(main(), 1)
                    errors = [f for f in json.loads(output.getvalue()) if f["level"] == "error"]
                    self.assertEqual(len(errors), 1)
                    self.assertTrue(errors[0]["location"].startswith(str(bad) + ":"))

    def test_unknown_reference_from_domain_entry(self):
        self.check(dict(self.row, id="term.database.index", not_to_confuse_with=["term.meta.ix"]), "error")
