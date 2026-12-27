"""Unit tests for scripts/check_glossary_terms.py."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "check_glossary_terms.py"
FIXTURE_PATH = REPO_ROOT / "tests" / "fixtures" / "glossary_checks_sample.json"

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import check_glossary_terms as cgt  # noqa: E402


class GlossaryChecksTestCase(unittest.TestCase):
    """Tests for Checks 1-4, edge cases, CLI behavior, and determinism."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        cls.glossary = cls.fixture["glossary"]
        cls.cases = cls.fixture["cases"]

    def _run_cli(
        self,
        glossary_obj: object,
        records_obj: object,
        *,
        upper_ontology_obj: object | None = None,
        mode: str = "draft",
        as_json: bool = True,
        raw_glossary: str | None = None,
        raw_records: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            g_path = tmp / "glossary.json"
            r_path = tmp / "records.json"
            g_path.write_text(
                raw_glossary if raw_glossary is not None else json.dumps(glossary_obj),
                encoding="utf-8",
            )
            r_path.write_text(
                raw_records if raw_records is not None else json.dumps(records_obj),
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                str(SCRIPT_PATH),
                "--glossary",
                str(g_path),
                "--records",
                str(r_path),
                "--mode",
                mode,
            ]
            if upper_ontology_obj is not None:
                upper_path = tmp / "upper.json"
                upper_path.write_text(json.dumps(upper_ontology_obj), encoding="utf-8")
                cmd.extend(["--upper-ontology", str(upper_path)])
            if as_json:
                cmd.append("--json")
            return subprocess.run(cmd, capture_output=True, text=True, check=False)

    def test_pass_case_draft_and_strict(self) -> None:
        for mode in ("draft", "strict"):
            report = cgt.check_records(self.glossary, self.cases["pass"], mode=mode)
            self.assertTrue(report["ok"], msg=report)
            self.assertEqual(report["status"], "pass")
            self.assertEqual(report["error_count"], 0)
            self.assertEqual(report["warning_count"], 0)
            cov = report["checks"]["field_coverage"]
            self.assertEqual(cov["mapped"], 6)
            self.assertEqual(cov["total"], 6)

    def test_unmapped_field_warns_in_draft_and_errors_in_strict(self) -> None:
        draft_report = cgt.check_records(self.glossary, self.cases["unmapped_field"], mode="draft")
        self.assertTrue(draft_report["ok"])
        self.assertEqual(draft_report["status"], "warn")
        self.assertEqual(draft_report["error_count"], 0)
        self.assertEqual(draft_report["warning_count"], 2)
        self.assertEqual(
            {w["field"] for w in draft_report["warnings"]},
            {"catalog:model:/spec/unmapped_custom_flag", "metric:unmapped.custom_score"},
        )

        strict_report = cgt.check_records(self.glossary, self.cases["unmapped_field"], mode="strict")
        self.assertFalse(strict_report["ok"])
        self.assertEqual(strict_report["status"], "fail")
        self.assertEqual(strict_report["error_count"], 2)
        self.assertEqual(strict_report["warning_count"], 0)
        self.assertEqual(strict_report["checks"]["field_coverage"]["error_count"], 2)

    def test_ambiguous_label_detection_across_surfaces(self) -> None:
        report = cgt.check_records(self.glossary, self.cases["ambiguous_label"], mode="draft")
        self.assertFalse(report["ok"])
        self.assertEqual(report["status"], "fail")
        amb_errors = [e for e in report["errors"] if e["check"] == "ambiguous_label"]
        self.assertEqual(len(amb_errors), 4)

        by_label = {(e["surface"], e["label"]): e["candidate_concepts"] for e in amb_errors}
        self.assertEqual(
            by_label[("value", "4-bit")],
            ["term.precision.bits_per_weight", "term.precision.weight"],
        )
        self.assertEqual(
            by_label[("field_name", "vram")],
            ["term.memory.device_vram_gb", "term.memory.unified_gb"],
        )
        self.assertEqual(
            by_label[("free_text_label", "context")],
            ["term.context.requested_tokens", "term.context.window_tokens"],
        )
        self.assertEqual(
            by_label[("free_text_label", "model")],
            ["term.model.artifact", "term.model.release"],
        )

    def test_explicit_ambiguous_labels_table_is_honored(self) -> None:
        glossary = copy.deepcopy(self.glossary)
        glossary["ambiguous_labels"]["custom_ambig"] = [
            "term.model.release",
            "term.model.artifact",
        ]
        unbound_records = {
            "fields": [
                {
                    "field": "catalog:model:/spec/tag",
                    "unit": None,
                    "label": "custom_ambig",
                    "value": "ok",
                }
            ]
        }
        report = cgt.check_records(glossary, unbound_records, mode="draft")
        self.assertFalse(report["ok"])
        self.assertEqual(report["checks"]["ambiguous_labels"]["error_count"], 1)
        self.assertEqual(
            report["errors"][0]["candidate_concepts"],
            ["term.model.artifact", "term.model.release"],
        )

        bound_records = {
            "fields": [
                {
                    "field": "catalog:model:/spec/tag",
                    "concept_id": "term.model.release",
                    "unit": None,
                    "label": "custom_ambig",
                    "value": "ok",
                }
            ]
        }
        ok_report = cgt.check_records(glossary, bound_records, mode="strict")
        self.assertTrue(ok_report["ok"], msg=ok_report)
        self.assertEqual(ok_report["status"], "pass")

    def test_bound_shared_field_label_passes_and_misbound_fails(self) -> None:
        bound_ok = {
            "fields": [
                {
                    "field": "VRAM",
                    "concept_id": "term.memory.device_vram_gb",
                    "unit": "GB",
                    "value": 24,
                }
            ]
        }
        ok_report = cgt.check_records(self.glossary, bound_ok, mode="strict")
        self.assertTrue(ok_report["ok"], msg=ok_report)
        self.assertEqual(ok_report["status"], "pass")

        misbound = {
            "fields": [
                {
                    "field": "VRAM",
                    "concept_id": "term.context.window_tokens",
                    "unit": "tokens",
                    "value": 1024,
                }
            ]
        }
        bad_report = cgt.check_records(self.glossary, misbound, mode="strict")
        self.assertFalse(bad_report["ok"])
        self.assertEqual(bad_report["checks"]["ambiguous_labels"]["error_count"], 1)
        self.assertEqual(bad_report["errors"][0]["surface"], "field_name")

    def test_ambiguous_metric_name_requires_a_matching_concept(self) -> None:
        entries = [
            {
                "metric": "context",
                "concept_id": "term.memory.device_vram_gb",
                "unit": "GB",
                "value": 24,
            },
            {
                "metric": "context",
                "concept_id": "term.context.window_tokens",
                "unit": "tokens",
                "value": 8192,
            },
        ]
        for key in ("metrics", "ruleset_pointers"):
            for mode in ("draft", "strict"):
                with self.subTest(key=key, mode=mode):
                    report = cgt.check_records(self.glossary, {key: entries}, mode=mode)
                    self.assertEqual(report["error_count"], 1, msg=report)
                    error = report["errors"][0]
                    self.assertEqual(error["check"], "ambiguous_label")
                    self.assertEqual(error["location"], f"{key}[0]")
                    self.assertEqual(
                        error["candidate_concepts"],
                        ["term.context.requested_tokens", "term.context.window_tokens"],
                    )

    def test_bound_ambiguous_value_passes_strict_and_misbound_fails(self) -> None:
        bound_ok = {
            "fields": [
                {
                    "field": "catalog:inference_engine:/spec/supported_precisions",
                    "concept_id": "term.precision.weight",
                    "unit": None,
                    "value": "4-bit",
                }
            ]
        }
        ok_report = cgt.check_records(self.glossary, bound_ok, mode="strict")
        self.assertTrue(ok_report["ok"], msg=ok_report)
        self.assertEqual(ok_report["status"], "pass")

        misbound = {
            "fields": [
                {
                    "field": "catalog:inference_engine:/spec/supported_precisions",
                    "concept_id": "term.context.window_tokens",
                    "unit": "tokens",
                    "value": "4-bit",
                }
            ]
        }
        bad_report = cgt.check_records(self.glossary, misbound, mode="strict")
        self.assertFalse(bad_report["ok"])
        self.assertEqual(bad_report["checks"]["ambiguous_labels"]["error_count"], 1)
        self.assertEqual(bad_report["errors"][0]["surface"], "value")
        self.assertEqual(bad_report["errors"][0]["label"], "4-bit")

    def test_bound_ambiguous_exact_label_passes_strict_and_misbound_fails(self) -> None:
        bound_ok = {
            "fields": [
                {
                    "field": "catalog:model:/id",
                    "concept_id": "term.model.release",
                    "unit": None,
                    "label": "model",
                    "value": "sample-model-32b",
                }
            ]
        }
        ok_report = cgt.check_records(self.glossary, bound_ok, mode="strict")
        self.assertTrue(ok_report["ok"], msg=ok_report)
        self.assertEqual(ok_report["status"], "pass")

        misbound = {
            "fields": [
                {
                    "field": "catalog:model:/id",
                    "concept_id": "term.context.window_tokens",
                    "unit": "tokens",
                    "label": "model",
                    "value": 1024,
                }
            ]
        }
        bad_report = cgt.check_records(self.glossary, misbound, mode="strict")
        self.assertFalse(bad_report["ok"])
        self.assertEqual(bad_report["checks"]["ambiguous_labels"]["error_count"], 1)
        self.assertEqual(bad_report["errors"][0]["surface"], "free_text_label")
        self.assertEqual(bad_report["errors"][0]["label"], "model")

    def test_free_text_label_consistency_and_binding(self) -> None:
        for text in ("4-bit", "4-bit (quant)", "a 4-bit precision"):
            unbound = {
                "fields": [
                    {
                        "field": "catalog:inference_engine:/spec/supported_precisions",
                        "unit": None,
                        "free_text": text,
                    }
                ]
            }
            report = cgt.check_records(self.glossary, unbound, mode="draft")
            self.assertFalse(report["ok"], msg=text)
            self.assertEqual(report["checks"]["ambiguous_labels"]["error_count"], 1, msg=text)
            self.assertEqual(report["errors"][0]["surface"], "free_text_label", msg=text)
            self.assertEqual(report["errors"][0]["label"], "4-bit", msg=text)

        # Exact match in free_text must not short-circuit before word-boundary regexes.
        glossary = copy.deepcopy(self.glossary)
        glossary["ambiguous_labels"]["4"] = [
            "term.precision.weight",
            "term.precision.bits_per_weight",
        ]
        for text in ("4-bit", "4-bit (quant)"):
            unbound_multi = {
                "fields": [
                    {
                        "field": "catalog:inference_engine:/spec/supported_precisions",
                        "unit": None,
                        "free_text": text,
                    }
                ]
            }
            multi_report = cgt.check_records(glossary, unbound_multi, mode="draft")
            self.assertFalse(multi_report["ok"], msg=text)
            matched = {(e["surface"], e["label"]) for e in multi_report["errors"]}
            self.assertEqual(
                matched,
                {("free_text_label", "4-bit"), ("free_text_label", "4")},
                msg=text,
            )

        bound_ok = {
            "fields": [
                {
                    "field": "catalog:inference_engine:/spec/supported_precisions",
                    "concept_id": "term.precision.weight",
                    "unit": None,
                    "free_text": "4-bit (quant)",
                }
            ]
        }
        ok_report = cgt.check_records(self.glossary, bound_ok, mode="strict")
        self.assertTrue(ok_report["ok"], msg=ok_report)
        self.assertEqual(ok_report["status"], "pass")

        misbound = {
            "fields": [
                {
                    "field": "catalog:inference_engine:/spec/supported_precisions",
                    "concept_id": "term.context.window_tokens",
                    "unit": "tokens",
                    "free_text": "4-bit (quant)",
                }
            ]
        }
        bad_report = cgt.check_records(self.glossary, misbound, mode="strict")
        self.assertFalse(bad_report["ok"])
        self.assertEqual(bad_report["checks"]["ambiguous_labels"]["error_count"], 1)
        self.assertEqual(bad_report["errors"][0]["surface"], "free_text_label")
        self.assertEqual(bad_report["errors"][0]["label"], "4-bit")

    def test_ambiguous_labels_table_validation_fails_closed(self) -> None:
        bad_unknown = copy.deepcopy(self.glossary)
        bad_unknown["ambiguous_labels"]["typo_label"] = [
            "term.memory.device_vram_gb",
            "term.memory.does_not_exist",
        ]
        with self.assertRaises(cgt.GlossaryValidationError):
            cgt.check_records(bad_unknown, {}, mode="draft")

        bad_single = copy.deepcopy(self.glossary)
        bad_single["ambiguous_labels"]["single_label"] = ["term.memory.device_vram_gb"]
        with self.assertRaises(cgt.GlossaryValidationError):
            cgt.check_records(bad_single, {}, mode="draft")

    def test_unit_mismatch_gb_vs_gib(self) -> None:
        report = cgt.check_records(self.glossary, self.cases["unit_mismatch"], mode="draft")
        self.assertFalse(report["ok"])
        self.assertEqual(report["checks"]["unit_compatibility"]["error_count"], 1)
        err = report["errors"][0]
        self.assertEqual(err["check"], "unit_mismatch")
        self.assertEqual(err["expected_unit"], "GB")
        self.assertEqual(err["actual_unit"], "GiB")

    def test_unit_compatibility_missing_unit_and_unexpected_unit(self) -> None:
        missing_unit_records = {
            "fields": [
                {
                    "field": "catalog:model:/spec/context_window_tokens",
                    "concept_id": "term.context.window_tokens",
                    "value": 8192,
                }
            ]
        }
        report_missing = cgt.check_records(self.glossary, missing_unit_records, mode="draft")
        self.assertFalse(report_missing["ok"])
        self.assertEqual(report_missing["errors"][0]["check"], "unit_mismatch")
        self.assertEqual(report_missing["errors"][0]["expected_unit"], "tokens")
        self.assertIsNone(report_missing["errors"][0]["actual_unit"])

        unexpected_unit_records = {
            "fields": [
                {
                    "field": "catalog:model:/id",
                    "concept_id": "term.model.release",
                    "unit": "tokens",
                    "value": "sample-model-32b",
                }
            ]
        }
        report_unexpected = cgt.check_records(
            self.glossary, unexpected_unit_records, mode="strict"
        )
        self.assertFalse(report_unexpected["ok"])
        self.assertEqual(report_unexpected["errors"][0]["check"], "unit_mismatch")
        self.assertIsNone(report_unexpected["errors"][0]["expected_unit"])
        self.assertEqual(report_unexpected["errors"][0]["actual_unit"], "tokens")

    def test_unit_alias_for_decimal_gb_note_keeps_gib_rejected(self) -> None:
        glossary = copy.deepcopy(self.glossary)
        for c in glossary["concepts"]:
            if c["id"] == "term.memory.device_vram_gb":
                c["unit"] = "GB (10^9 bytes)"
        ok_records = {
            "fields": [
                {
                    "field": "catalog:accelerator:/spec/memory_gb",
                    "concept_id": "term.memory.device_vram_gb",
                    "unit": "GB",
                    "value": 24,
                }
            ]
        }
        self.assertTrue(cgt.check_records(glossary, ok_records, mode="strict")["ok"])

        bad_records = {
            "fields": [
                {
                    "field": "catalog:accelerator:/spec/memory_gb",
                    "concept_id": "term.memory.device_vram_gb",
                    "unit": "GiB",
                    "value": 24,
                }
            ]
        }
        bad_report = cgt.check_records(glossary, bad_records, mode="strict")
        self.assertFalse(bad_report["ok"])
        self.assertEqual(bad_report["errors"][0]["expected_unit"], "GB")
        self.assertEqual(bad_report["errors"][0]["actual_unit"], "GiB")

    def test_deprecated_term_rejected_with_replacement(self) -> None:
        report = cgt.check_records(self.glossary, self.cases["deprecated_term"], mode="draft")
        self.assertFalse(report["ok"])
        self.assertEqual(report["checks"]["deprecated_terms"]["error_count"], 1)
        err = report["errors"][0]
        self.assertEqual(err["check"], "deprecated_term")
        self.assertEqual(err["concept_id"], "term.memory.legacy_vram_mb")
        self.assertEqual(err["replacement_concept_id"], "term.memory.device_vram_gb")
        self.assertIn("term.memory.device_vram_gb", err["message"])

    def test_deprecated_status_without_replacement_still_rejected(self) -> None:
        glossary = copy.deepcopy(self.glossary)
        glossary["concepts"].append(
            {
                "id": "term.memory.obsolete_field",
                "pref_label": "obsolete field",
                "alt_labels": [],
                "unit": None,
                "contract_refs": [],
                "status": "deprecated",
            }
        )
        records = {
            "fields": [
                {
                    "field": "catalog:accelerator:/spec/obsolete",
                    "concept_id": "term.memory.obsolete_field",
                    "unit": None,
                }
            ]
        }
        report = cgt.check_records(glossary, records, mode="draft")
        self.assertFalse(report["ok"])
        self.assertEqual(report["errors"][0]["check"], "deprecated_term")
        self.assertIsNone(report["errors"][0]["replacement_concept_id"])

    def test_empty_records_pass_and_empty_glossary_fails_closed(self) -> None:
        for empty_records in ({}, [], {"records": [], "fields": [], "ruleset_pointers": []}):
            report = cgt.check_records(self.glossary, empty_records, mode="strict")
            self.assertTrue(report["ok"])
            self.assertEqual(report["status"], "pass")
            self.assertEqual(report["checks"]["field_coverage"]["total"], 0)

        with self.assertRaises(cgt.GlossaryValidationError):
            cgt.check_records({"concepts": []}, {}, mode="draft")

    def test_bare_pointer_suffix_shared_by_two_concepts_is_ambiguous(self) -> None:
        glossary = {
            "concepts": [
                {
                    "id": "term.bench_a.tps",
                    "pref_label": "bench a throughput",
                    "unit": None,
                    "contract_refs": ["research:bench-a:tps"],
                },
                {
                    "id": "term.bench_b.tps",
                    "pref_label": "bench b throughput",
                    "unit": None,
                    "contract_refs": ["research:bench-b:tps"],
                },
            ]
        }
        candidates = ["term.bench_a.tps", "term.bench_b.tps"]
        for records in (
            {"ruleset_pointers": ["tps"]},
            {"metrics": [{"metric": "tps"}]},
        ):
            for mode in ("draft", "strict"):
                report = cgt.check_records(glossary, records, mode=mode)
                self.assertFalse(report["ok"], msg=report)
                self.assertEqual(report["status"], "fail")
                amb = [e for e in report["errors"] if e["check"] == "ambiguous_label"]
                self.assertEqual(len(amb), 1, msg=report)
                self.assertEqual(amb[0]["field"], "tps")
                self.assertEqual(amb[0]["candidate_concepts"], candidates)
                self.assertEqual(report["checks"]["field_coverage"]["mapped"], 0)

        # A full contract ref and an explicit concept_id still resolve uniquely.
        for records in (
            {"ruleset_pointers": ["research:bench-a:tps"]},
            {"metrics": [{"metric": "tps", "concept_id": "term.bench_b.tps"}]},
        ):
            report = cgt.check_records(glossary, records, mode="strict")
            self.assertTrue(report["ok"], msg=report)
            self.assertEqual(report["checks"]["field_coverage"]["mapped"], 1)

        # A mappings entry also resolves the ambiguous suffix.
        report = cgt.check_records(
            glossary,
            {"ruleset_pointers": ["tps"], "mappings": {"tps": "term.bench_a.tps"}},
            mode="strict",
        )
        self.assertTrue(report["ok"], msg=report)
        self.assertEqual(report["checks"]["field_coverage"]["mapped"], 1)

    def test_exact_contract_ref_shared_by_two_concepts_is_not_ambiguous(self) -> None:
        # The sample glossary deliberately gives rule.model.context.fit to two
        # concepts; an exact ref is checked against each concept, not flagged.
        glossary = self.fixture["glossary"]
        for records in (
            {"ruleset_pointers": ["rule.model.context.fit"]},
            {"metrics": [{"metric": "rule.model.context.fit"}]},
        ):
            for mode in ("draft", "strict"):
                report = cgt.check_records(glossary, records, mode=mode)
                self.assertTrue(report["ok"], msg=report)
                self.assertEqual(report["checks"]["field_coverage"]["mapped"], 1)
                self.assertEqual(
                    [e for e in report["errors"] if e["check"] == "ambiguous_label"], []
                )

    def test_exact_contract_ref_wins_over_bare_suffix(self) -> None:
        glossary = {
            "concepts": [
                {
                    "id": "term.plain.tps",
                    "pref_label": "plain throughput",
                    "unit": None,
                    "contract_refs": ["tps"],
                },
                {
                    "id": "term.bench.tps",
                    "pref_label": "bench throughput",
                    "unit": None,
                    "contract_refs": ["research:bench:tps"],
                },
            ]
        }
        report = cgt.check_records(glossary, {"ruleset_pointers": ["tps"]}, mode="strict")
        self.assertTrue(report["ok"], msg=report)
        self.assertEqual(report["checks"]["field_coverage"]["mapped"], 1)

    def test_coverage_excludes_unknown_field_and_pointer_bindings(self) -> None:
        glossary = {"concepts": [
            {"id": "term.a", "contract_refs": ["bench:a:tps"]},
            {"id": "term.b", "contract_refs": ["bench:b:tps"]},
        ]}
        records = {
            "fields": [{"field": "rate", "concept_id": "term.missing"}],
            "ruleset_pointers": ["tps", "bench:a:tps"],
            "metrics": [{"metric": "speed", "concept_id": "term.missing"}],
            "mappings": {"tps": "term.missing"},
        }
        for mode in ("draft", "strict"):
            with self.subTest(mode=mode):
                result = self._run_cli(glossary, records, mode=mode)
                self.assertEqual(result.returncode, 1, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual([e["check"] for e in report["errors"]], ["unknown_concept"] * 3)
                coverage = report["checks"]["field_coverage"]
                self.assertEqual((coverage["mapped"], coverage["total"]), (1, 4))

    def test_unknown_concept_id_fails_closed(self) -> None:
        records = {
            "fields": [
                {
                    "field": "catalog:model:/spec/mystery",
                    "concept_id": "term.does.not_exist",
                    "unit": "tokens",
                }
            ]
        }
        report = cgt.check_records(self.glossary, records, mode="draft")
        self.assertFalse(report["ok"])
        self.assertEqual(report["errors"][0]["check"], "unknown_concept")

    def test_opt_in_upper_ontology_accepts_kb_term_broader_links(self) -> None:
        terms = {
            "dictionary_version": "0.1.0-draft",
            "status": "draft",
            "concepts": [
                {
                    "id": "term.test.quantity",
                    "pref_label": "quantity",
                    "definition": "A measured quantity.",
                    "unit": "tokens",
                    "contract_refs": ["catalog:test:/quantity"],
                    "broader": "upper.Measurement",
                    "not_to_confuse_with": ["term.test.old_quantity"],
                    "status": "draft",
                },
                {
                    "id": "term.test.old_quantity",
                    "pref_label": "old quantity",
                    "definition": "A superseded quantity.",
                    "unit": "tokens",
                    "contract_refs": [],
                    "deprecated_by": "term.test.quantity",
                    "status": "deprecated",
                },
            ],
        }
        upper = {
            "dictionary_version": "0.1.0-draft",
            "concepts": [
                {
                    "id": "upper.Measurement",
                    "pref_label": "Measurement",
                    "definition": "An observed quantity or event.",
                    "status": "draft",
                }
            ],
        }
        records = {
            "fields": [
                {
                    "field": "catalog:test:/quantity",
                    "concept_id": "term.test.quantity",
                    "unit": "tokens",
                    "value": 128,
                }
            ]
        }

        report = cgt.check_records(terms, records, mode="strict", upper_ontology=upper)
        self.assertTrue(report["ok"], msg=report)
        self.assertEqual(report["glossary_version"], "0.1.0-draft")
        self.assertEqual(report["glossary_status"], "draft")
        self.assertEqual(report["checks"]["field_coverage"]["mapped"], 1)

        # Without the explicit matching upper ontology, external broader links fail closed.
        with self.assertRaisesRegex(cgt.GlossaryValidationError, "unknown concept upper.Measurement"):
            cgt.check_records(terms, records, mode="strict")

        cli = self._run_cli(
            terms,
            records,
            upper_ontology_obj=upper,
            mode="strict",
        )
        self.assertEqual(cli.returncode, 0, msg=cli.stderr)
        self.assertTrue(json.loads(cli.stdout)["ok"])
        self.assertEqual(json.loads(cli.stdout)["glossary_status"], "draft")

    def test_opt_in_upper_ontology_fails_closed_for_bad_relationships(self) -> None:
        terms = {
            "concepts": [
                {
                    "id": "term.test.quantity",
                    "pref_label": "quantity",
                    "unit": None,
                    "contract_refs": [],
                    "broader": "upper.Measurement",
                    "status": "draft",
                },
                {
                    "id": "term.test.old_quantity",
                    "pref_label": "old quantity",
                    "unit": None,
                    "contract_refs": [],
                    "status": "deprecated",
                    "deprecated_by": "term.test.quantity",
                },
            ]
        }
        upper = {
            "concepts": [
                {"id": "upper.Measurement", "pref_label": "Measurement"}
            ]
        }
        records = {"ruleset_pointers": []}
        bad_cases = (
            ("unknown upper target", {"broader": "upper.Missing"}, upper, "unknown concept upper.Missing"),
            ("empty broader target", {"broader": " "}, upper, "must not contain empty relationship IDs"),
            ("unknown replacement", {"deprecated_by": "term.missing"}, upper, "unknown concept term.missing"),
            (
                "duplicate broader relationship",
                {"broader": ["upper.Measurement", "upper.Measurement"]},
                upper,
                "duplicate relationship IDs",
            ),
            (
                "duplicate upper id",
                {},
                {"concepts": upper["concepts"] * 2},
                "duplicate upper concept id",
            ),
            (
                "duplicate term id",
                {},
                upper,
                "duplicate concept id: term.test.quantity",
            ),
            (
                "cross-layer duplicate id",
                {},
                {"concepts": [{"id": "term.test.quantity"}]},
                "duplicate concept id across terms and upper ontology",
            ),
            (
                "missing upper concept list",
                {},
                {"concepts": []},
                "upper ontology must contain a non-empty 'concepts' list",
            ),
            (
                "missing upper concept id",
                {},
                {"concepts": [{"pref_label": "Measurement"}]},
                "missing a non-empty string 'id'",
            ),
        )
        for name, mutation, upper_payload, message in bad_cases:
            with self.subTest(name=name):
                bad_terms = copy.deepcopy(terms)
                if mutation:
                    if "deprecated_by" in mutation:
                        bad_terms["concepts"][1].update(mutation)
                    else:
                        bad_terms["concepts"][0].update(mutation)
                if name == "duplicate term id":
                    bad_terms["concepts"].append(copy.deepcopy(bad_terms["concepts"][0]))
                with self.assertRaisesRegex(cgt.GlossaryValidationError, message):
                    cgt.check_records(
                        bad_terms,
                        records,
                        mode="strict",
                        upper_ontology=upper_payload,
                    )

    def test_paired_ontology_checks_versions_and_upper_references(self) -> None:
        terms = {"dictionary_version": "1.0", "concepts": [{"id": "term.test.quantity"}]}
        upper = {"dictionary_version": "1.0", "concepts": [{"id": "upper.Measurement"}]}
        for change, message in [
            ({"dictionary_version": "0.9"}, "dictionary versions differ"),
            ({"concepts": [{"id": "term.test.other"}]}, "invalid upper concept id"),
            ({"concepts": [{"id": "upper.Measurement", "broader": "upper.Missing"}]}, "unknown concept"),
            ({"concepts": [{"id": "upper.Measurement", "broader": "upper.Measurement"}]}, "cannot reference itself"),
        ]:
            with self.subTest(change=change), self.assertRaisesRegex(cgt.GlossaryValidationError, message):
                cgt.build_glossary_index(terms, upper_ontology={**upper, **change})

    def test_pair_versions_are_both_omitted_or_matching_nonblank_strings(self) -> None:
        terms = {"concepts": [{"id": "term.test.quantity"}]}
        upper = {"concepts": [{"id": "upper.Measurement"}]}
        cgt.build_glossary_index(terms, upper_ontology=upper)
        for left, right in [
            ({"dictionary_version": "1"}, {}),
            ({"glossary_version": "1"}, {"dictionary_version": "1"}),
            ({}, {"dictionary_version": 2}),
            ({"dictionary_version": None}, {"dictionary_version": None}),
            ({"dictionary_version": " "}, {"dictionary_version": " "}),
        ]:
            with self.subTest(left=left, right=right), self.assertRaises(cgt.GlossaryValidationError):
                cgt.build_glossary_index({**terms, **left}, upper_ontology={**upper, **right})

    def test_paired_replacements_and_upper_parents_stay_in_layer(self) -> None:
        term = {"id": "term.test.quantity", "broader": "upper.Measurement"}
        category = {"id": "upper.Measurement"}
        for lower_fields, upper_fields in [
            ({"deprecated_by": "upper.Measurement"}, {}),
            ({}, {"deprecated_by": "term.test.quantity"}),
            ({}, {"broader": ["term.test.quantity"]}),
        ]:
            with self.subTest(lower=lower_fields, upper=upper_fields), self.assertRaisesRegex(
                cgt.GlossaryValidationError, "same layer"
            ):
                cgt.build_glossary_index(
                    {"concepts": [{**term, **lower_fields}]},
                    upper_ontology={"concepts": [{**category, **upper_fields}]},
                )
        cgt.build_glossary_index(
            {"concepts": [term]},
            upper_ontology={"concepts": [
                category,
                {"id": "upper.Other", "broader": "upper.Measurement", "deprecated_by": "upper.Measurement"},
            ]},
        )

    def test_single_glossary_preserves_legacy_relationship_shape(self) -> None:
        concepts = [{"id": "a", "not_to_confuse_with": ["b", "b"]}, {"id": "b"}]
        self.assertEqual(set(cgt.build_glossary_index({"concepts": concepts}).concepts_by_id), {"a", "b"})
        for invalid in (None, "b"):
            concepts[0]["not_to_confuse_with"] = invalid
            with self.assertRaises(cgt.GlossaryValidationError):
                cgt.build_glossary_index({"concepts": concepts})

    def test_cli_rejects_repeated_json_keys_before_values_are_overwritten(self) -> None:
        records = (
            '{"fields":[{"field":"memory_gb","concept_id":"term.memory.device_vram_gb",'
            '"unit":"GiB","unit":"GB"}]}'
        )
        glossary = r'{"concepts": [], "\u0063oncepts": [{"id": "term.test"}]}'
        for filename, key, inputs in (
            ("records.json", "unit", {"raw_records": records}),
            ("glossary.json", "concepts", {"raw_glossary": glossary}),
        ):
            for mode in ("draft", "strict"):
                with self.subTest(filename=filename, mode=mode):
                    result = self._run_cli(self.glossary, {}, mode=mode, **inputs)
                    self.assertEqual(result.returncode, 1, msg=result.stderr)
                    error = json.loads(result.stdout)["errors"][0]
                    self.assertEqual(error["check"], "input_validation")
                    self.assertIn(f"duplicate JSON key {key!r}", error["message"])
                    self.assertIn(filename, error["message"])

    def test_cli_exit_codes_and_invalid_json_fail_closed(self) -> None:
        res_pass = self._run_cli(self.glossary, self.cases["pass"], mode="strict")
        self.assertEqual(res_pass.returncode, 0, msg=res_pass.stderr)
        self.assertTrue(json.loads(res_pass.stdout)["ok"])

        res_draft = self._run_cli(self.glossary, self.cases["unmapped_field"], mode="draft")
        self.assertEqual(res_draft.returncode, 0)
        draft_json = json.loads(res_draft.stdout)
        self.assertEqual(draft_json["status"], "warn")
        self.assertEqual(draft_json["warning_count"], 2)

        res_strict = self._run_cli(self.glossary, self.cases["unmapped_field"], mode="strict")
        self.assertEqual(res_strict.returncode, 1)
        strict_json = json.loads(res_strict.stdout)
        self.assertEqual(strict_json["status"], "fail")
        self.assertEqual(strict_json["error_count"], 2)

        res_bad_json = self._run_cli(self.glossary, {}, raw_records="{not valid json", mode="draft")
        self.assertEqual(res_bad_json.returncode, 1)
        bad_payload = json.loads(res_bad_json.stdout)
        self.assertFalse(bad_payload["ok"])
        self.assertEqual(bad_payload["errors"][0]["check"], "input_validation")

        res_human = self._run_cli(
            self.glossary, self.cases["unit_mismatch"], mode="draft", as_json=False
        )
        self.assertEqual(res_human.returncode, 1)
        self.assertIn("unit_mismatch", res_human.stdout)

    def test_deterministic_json_output(self) -> None:
        glossary_reversed = copy.deepcopy(self.glossary)
        glossary_reversed["concepts"] = list(reversed(glossary_reversed["concepts"]))

        ambig_reversed = copy.deepcopy(self.cases["ambiguous_label"])
        ambig_reversed["records"][0]["fields"] = list(
            reversed(ambig_reversed["records"][0]["fields"])
        )

        r1 = self._run_cli(self.glossary, self.cases["ambiguous_label"], mode="strict")
        r2 = self._run_cli(self.glossary, self.cases["ambiguous_label"], mode="strict")
        self.assertEqual(r1.stdout, r2.stdout)

        # Reordering glossary concepts preserves ambiguous label output identically.
        r3 = self._run_cli(glossary_reversed, self.cases["ambiguous_label"], mode="strict")
        self.assertEqual(r1.stdout, r3.stdout)

        # Reordering record fields preserves finding set and summary counts deterministically.
        j1 = json.loads(r1.stdout)
        j_rev = json.loads(
            self._run_cli(glossary_reversed, ambig_reversed, mode="strict").stdout
        )
        self.assertEqual(j1["checks"], j_rev["checks"])
        self.assertEqual(j1["ambiguous_labels"], j_rev["ambiguous_labels"])


if __name__ == "__main__":
    unittest.main()
