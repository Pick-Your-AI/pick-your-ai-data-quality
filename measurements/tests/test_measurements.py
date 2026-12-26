"""Tests for the measurement-link importer and its committed output.

Run from the repository root:

  python3 -m unittest discover -s measurements/tests -v

Tests that read the pinned research objects need a local clone with the pinned
commits fetched. Point PYA_RESEARCH_ROOT (and optionally PYA_HARDWARE_ROOT) at
it; otherwise ../pick-your-ai-research and ../pick-your-ai-hardware next to
this repository are tried, and those tests are skipped if neither exists.
"""

import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MEAS = os.path.dirname(HERE)
REPO = os.path.dirname(MEAS)
sys.path.insert(0, os.path.join(MEAS, "tools"))

import import_measurements as im  # noqa: E402
import minischema  # noqa: E402


def load(*parts):
    with open(os.path.join(MEAS, *parts), encoding="utf-8") as fh:
        return json.load(fh)


PINS = load("sources.json")
DATA = {name: load("data", name + ".json") for name in ("inventory", "runs", "values", "summary_series", "report")}
SCHEMAS = {name: load("schema", name + ".schema.json")
           for name in ("measurement-run", "measurement-value", "summary-series", "inventory-entry")}


def has_commit(root, commit):
    if not root or not os.path.isdir(root):
        return False
    return subprocess.run(["git", "-C", root, "cat-file", "-e", commit + "^{commit}"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def find_root(env, sibling, commit):
    for cand in (os.environ.get(env), os.path.join(os.path.dirname(REPO), sibling)):
        if has_commit(cand, commit):
            return cand
    return None


RESEARCH_ROOT = find_root("PYA_RESEARCH_ROOT", "pick-your-ai-research", PINS["research"]["commit"])
HARDWARE_ROOT = find_root("PYA_HARDWARE_ROOT", "pick-your-ai-hardware", PINS["hardware_pr_2"]["head"])
needs_research = unittest.skipUnless(
    RESEARCH_ROOT and has_commit(RESEARCH_ROOT, PINS["research_pr_533"]["head"]),
    "pinned research commits not available locally")


def sources():
    rp, pr = PINS["research"], PINS["research_pr_533"]
    research = im.GitSource(RESEARCH_ROOT, rp["commit"], rp["repository"])
    pr533 = im.GitSource(RESEARCH_ROOT, pr["head"], rp["repository"], pr["url"])
    hw = PINS["hardware_pr_2"]
    hardware = im.GitSource(HARDWARE_ROOT, hw["head"], hw["repository"], hw["url"]) if HARDWARE_ROOT else None
    return research, pr533, hardware


class Patched(im.GitSource):
    """A GitSource whose selected paths return replacement bytes (tamper tests)."""

    def __init__(self, base, overrides):
        super().__init__(base.root, base.commit, base.repository, base.pull_request)
        self.overrides = overrides

    def read(self, path):
        if path in self.overrides:
            return self.overrides[path]
        return super().read(path)


class SchemaTests(unittest.TestCase):
    def check(self, rows, schema):
        for row in rows:
            errors = minischema.validate(row, schema)
            self.assertEqual(errors, [], row.get("run_id") or row.get("value_id") or row.get("source_path"))

    def test_committed_data_matches_schemas(self):
        self.check(DATA["runs"], SCHEMAS["measurement-run"])
        self.check(DATA["values"], SCHEMAS["measurement-value"])
        self.check(DATA["summary_series"], SCHEMAS["summary-series"])
        self.check(DATA["inventory"], SCHEMAS["inventory-entry"])

    def test_optional_reference_validator_agrees(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema not installed; minischema covers the subset used")
        for name, rows in (("measurement-run", DATA["runs"]), ("measurement-value", DATA["values"]),
                           ("summary-series", DATA["summary_series"]), ("inventory-entry", DATA["inventory"])):
            jsonschema.Draft202012Validator.check_schema(SCHEMAS[name])
            validator = jsonschema.Draft202012Validator(SCHEMAS[name])
            for row in rows:
                validator.validate(row)

    def test_schema_rejects_upgraded_or_incomplete_rows(self):
        run = copy.deepcopy(DATA["runs"][0])
        run["verification"] = "accepted"
        self.assertTrue(minischema.validate(run, SCHEMAS["measurement-run"]))
        run = copy.deepcopy(DATA["runs"][0])
        del run["hardware"]["memory_kind"]
        self.assertTrue(minischema.validate(run, SCHEMAS["measurement-run"]))
        run = copy.deepcopy(DATA["runs"][0])
        run["repeats"] = []
        self.assertTrue(minischema.validate(run, SCHEMAS["measurement-run"]))
        value = copy.deepcopy(DATA["values"][0])
        value["unit"] = "GiB/s"
        self.assertTrue(minischema.validate(value, SCHEMAS["measurement-value"]))

    def test_unknown_stays_null_and_is_valid(self):
        run = copy.deepcopy(next(r for r in DATA["runs"] if r["verification"] == "unverified_contributor_report"))
        run["hardware"]["catalog_ref"] = None
        run["model"]["revision"] = None
        run["engine"]["commit"] = None
        self.assertEqual(minischema.validate(run, SCHEMAS["measurement-run"]), [])


class CommittedDataInvariants(unittest.TestCase):
    def test_denominator_is_complete(self):
        rep = DATA["report"]["denominator"]
        self.assertEqual(rep["files_in_scope"], len(DATA["inventory"]))
        self.assertEqual(rep["files_by_origin"], {"main": 143, "pr533": 1})
        self.assertEqual(rep["unknown_files"], [])
        self.assertEqual(sum(rep["files_by_class"].values()), rep["files_in_scope"])
        for row in DATA["inventory"]:
            if row["record_class"] in ("individual_run", "summary_series"):
                self.assertTrue(row["consumed_by"], row["source_path"])

    def test_values_belong_to_declared_repeats(self):
        repeats = {(r["run_id"], rep["repeat"]) for r in DATA["runs"] for rep in r["repeats"]}
        ids = [v["value_id"] for v in DATA["values"]]
        self.assertEqual(len(ids), len(set(ids)))
        for v in DATA["values"]:
            self.assertIn((v["run_id"], v["repeat"]), repeats, v["value_id"])
        for run in DATA["runs"]:
            self.assertTrue(any(v["run_id"] == run["run_id"] for v in DATA["values"]), run["run_id"])

    def test_verification_never_exceeds_evidence(self):
        for run in DATA["runs"]:
            matched = all(r["integrity"]["status"] == "matched_in_tree_reference" for r in run["repeats"])
            if run["verification"] == "integrity_checked":
                self.assertTrue(matched, run["run_id"])
                self.assertTrue(run["model"]["artifacts"] and all(a["sha256"] for a in run["model"]["artifacts"]))
            if "contributor" in run["review_disposition"]:
                self.assertEqual(run["verification"], "unverified_contributor_report", run["run_id"])
        for s in DATA["summary_series"]:
            if s["verification"] == "integrity_checked":
                self.assertEqual(s["reconciliation"]["status"], "matches_member_values")

    def test_expected_runs_and_links(self):
        runs = {r["run_id"]: r for r in DATA["runs"]}
        self.assertEqual(sorted(k for k, r in runs.items() if r["verification"] == "integrity_checked"),
                         ["mr09-llamacpp-H1", "mr09-llamacpp-native-init"] +
                         ["mr09-transformers-%s" % c for c in ("D1", "D2", "D3", "D4", "D5", "GM1")])
        self.assertEqual(runs["mr09-llamacpp-H1"]["engine"]["link_status"], "exact_commit")
        self.assertEqual(runs["mr09-transformers-D1"]["hardware"]["catalog_ref"],
                         "research:catalog/proposals/t2-compute-nvidia-geforce-rtx-5070-ti-2026-10-18.json")
        strix = runs["pr533-strix-bb-npl8"]
        self.assertEqual(strix["hardware"]["link_status"], "ambiguous")
        self.assertIsNone(strix["hardware"]["catalog_ref"])
        self.assertEqual(strix["hardware"]["memory_kind"], "unified")
        self.assertEqual(strix["engine"]["backend"], "vulkan")
        self.assertEqual(runs["t2-sff-M3_multigpu"]["hardware"]["device_count"], 2)
        for ref in DATA["report"]["catalog_ref_check"]:
            self.assertIn(ref["status"], ("present", "not_checked_root_missing"), ref)

    def test_repeats_are_kept_not_averaged(self):
        vals = [v for v in DATA["values"] if v["run_id"] == "pr533-strix-bb-npl8"]
        self.assertEqual(sorted((v["repeat"], v["value"]) for v in vals), [(1, 78.29), (2, 78.2), (3, 78.23)])
        d1 = [v for v in DATA["values"] if v["run_id"] == "mr09-transformers-D1"
              and v["metric"] == "peak_allocated_bytes" and v["phase"] == "prefill"]
        self.assertEqual(sorted(v["repeat"] for v in d1), [1, 2, 3])

    def test_power_series_keep_denominators(self):
        power = [s for s in DATA["summary_series"] if s["unit"] == "W"]
        self.assertEqual(len(power), 4)
        for s in power:
            d = s["denominator"]
            self.assertEqual(d["samples_used"] + d["samples_excluded"], d["samples_total"])
            self.assertEqual(s["statistic"]["n"], d["samples_used"])
            self.assertIsNone(s["member_run_id"])


@needs_research
class PinnedInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.research, cls.pr533, cls.hardware = sources()
        cls.links = im.load_links()

    def build(self, research=None, pr533=None):
        return im.build_all(research or self.research, pr533 or self.pr533, self.links,
                            PINS["research_pr_533"]["measurement_records"], self.hardware)

    def test_regeneration_is_byte_identical(self):
        out = self.build()
        for name, obj in out.items():
            path = os.path.join(MEAS, "data", name)
            with open(path, encoding="utf-8") as fh:
                committed = fh.read()
            if self.hardware is None and name == "report.json":
                # catalog_ref_check needs the hardware root; compare everything else
                committed_obj = json.loads(committed)
                committed_obj.pop("catalog_ref_check")
                fresh = dict(obj)
                fresh.pop("catalog_ref_check")
                self.assertEqual(committed_obj, fresh, name)
                continue
            self.assertEqual(committed, im.dump(obj), name)

    def test_tree_listing_matches_inventory(self):
        listed = self.research.ls(im.MARKET) + self.research.ls(im.T2)
        self.assertEqual(len(listed), 143)
        self.assertEqual(sorted(listed), sorted(r["source_path"] for r in DATA["inventory"]
                                                if r["origin"]["pull_request"] is None))

    def test_tampered_run_file_fails_hash_check(self):
        path = im.MARKET + "mr09-D2-r2.json"
        data = self.research.read(path).replace(b'"repetition": 2', b'"repetition": 2 ', 1)
        with self.assertRaises(im.ImportErrorStrict) as ctx:
            self.build(research=Patched(self.research, {path: data}))
        self.assertIn("sha256", str(ctx.exception))

    def test_duplicate_repeat_identity_is_rejected(self):
        path = im.MARKET + "mr09-D1-r2.json"
        doc = json.loads(self.research.read(path))
        doc["repetition"] = 1
        data = json.dumps(doc, indent=2).encode("utf-8")
        summary_path = im.MARKET + "mr09-results-summary.json"
        summary = json.loads(self.research.read(summary_path))
        for item in summary["input_checksums"]:
            if item["file"] == "mr09-D1-r2.json":
                item["sha256"] = hashlib.sha256(data).hexdigest()
        patched = Patched(self.research, {path: data, summary_path: json.dumps(summary).encode("utf-8")})
        with self.assertRaises(im.ImportErrorStrict) as ctx:
            self.build(research=patched)
        self.assertIn("duplicate repeat", str(ctx.exception))

    def test_pr533_adjacent_duplicate_repeat_identity_is_rejected(self):
        path = PINS["research_pr_533"]["measurement_records"][0]
        doc = json.loads(self.pr533.read(path))
        doc["batched_decode"]["repeats"]["bb-01"] = copy.deepcopy(doc["batched_decode"]["repeats"]["bb-1"])
        patched = Patched(self.pr533, {path: json.dumps(doc).encode("utf-8")})
        with self.assertRaises(im.ImportErrorStrict) as ctx:
            self.build(pr533=patched)
        self.assertIn("duplicate repeat [1] in pr533-strix-bb-npl1", str(ctx.exception))

    def test_repeat_configuration_drift_is_rejected(self):
        path = im.MARKET + "mr09-D3-r3.json"
        doc = json.loads(self.research.read(path))
        doc["configuration"]["seed"] = 1
        data = json.dumps(doc, indent=2).encode("utf-8")
        summary_path = im.MARKET + "mr09-results-summary.json"
        summary = json.loads(self.research.read(summary_path))
        for item in summary["input_checksums"]:
            if item["file"] == "mr09-D3-r3.json":
                item["sha256"] = hashlib.sha256(data).hexdigest()
        patched = Patched(self.research, {path: data, summary_path: json.dumps(summary).encode("utf-8")})
        with self.assertRaises(im.ImportErrorStrict) as ctx:
            self.build(research=patched)
        self.assertIn("configuration differs", str(ctx.exception))

    def test_summary_drift_is_reported_not_hidden(self):
        summary_path = im.MARKET + "granite31-2026-10-18/mr09-results-summary.json"
        summary = json.loads(self.research.read(summary_path))
        summary["cells"]["GM1"]["phases"]["decode"]["peak_allocated_bytes"]["max"] += 1
        out = self.build(research=Patched(self.research, {summary_path: json.dumps(summary).encode("utf-8")}))
        bad = [s for s in out["summary_series.json"] if s["reconciliation"]["status"] == "mismatch"]
        self.assertEqual(len(bad), 1)
        self.assertEqual(bad[0]["verification"], "unreconciled_summary")
        self.assertTrue(any("differs from member runs" in f for f in out["report.json"]["findings"]))

    def test_pr533_evidence_hash_disagreement_fails(self):
        manifest = "evidence/strix-halo-batched-bench-stdout-2.json"
        doc = json.loads(self.pr533.read(manifest))
        doc["sha256"] = "0" * 64
        with self.assertRaisesRegex(im.ImportErrorStrict, "differs from evidence manifest"):
            self.build(pr533=Patched(self.pr533, {manifest: json.dumps(doc).encode("utf-8")}))

    def test_pr533_values_match_its_markdown_table(self):
        md = self.pr533.read("research/T2-infrastructure/strix-halo-contributor-observations.md").decode("utf-8")
        for line in md.splitlines():
            if line.startswith("| bb-"):
                cells = [c.strip() for c in line.strip("|").split("|")]
                rep = int(cells[0].split(",")[0].split("-")[1])
                for npl, text in zip((1, 4, 8, 9, 12, 16), cells[1:]):
                    v = [x for x in DATA["values"] if x["run_id"] == "pr533-strix-bb-npl%d" % npl
                         and x["repeat"] == rep]
                    self.assertEqual(len(v), 1)
                    self.assertAlmostEqual(v[0]["value"], float(text), places=2)


class UnitTests(unittest.TestCase):
    @staticmethod
    def run_with_repeats(run_id, repeat_numbers):
        origin = {"repository": "r", "commit": "0" * 40, "pull_request": None}
        run = im.Builder.empty_run(run_id, origin, "")
        run["repeats"] = [
            {"repeat": number, "integrity": {"status": "no_in_tree_reference"}}
            for number in repeat_numbers
        ]
        return run

    def test_finish_run_rejects_duplicate_repeat_numbers_without_pinned_sources(self):
        builder = im.Builder(None, None, {})
        run = self.run_with_repeats("duplicate", [1, 1])
        with self.assertRaisesRegex(im.ImportErrorStrict, r"duplicate repeat \[1\] in duplicate"):
            builder.finish_run(run)
        self.assertEqual(builder.runs, [])

    def test_finish_run_allows_same_repeat_number_in_different_runs(self):
        builder = im.Builder(None, None, {})
        builder.finish_run(self.run_with_repeats("first", [1]))
        builder.finish_run(self.run_with_repeats("second", [1]))
        self.assertEqual([run["run_id"] for run in builder.runs], ["first", "second"])

    def test_catalog_ref_check_distinguishes_missing_malformed_and_present(self):
        class FakeSource:
            commit = "0" * 40

            def __init__(self, files):
                self.files = files

            def exists(self, path):
                return path in self.files

            def json(self, path):
                return json.loads(self.files[path])

        links = {"hardware": {"a": {"catalog_ref": "hardware:ok.json", "candidates": [
            "hardware:gone.json", "hardware:bad.json", "hardware:list.json", "hardware:noid.json"]}}}
        hardware = FakeSource({"ok.json": '{"id": "x"}', "bad.json": "{not json",
                               "list.json": "[1, 2]", "noid.json": "{}"})
        got = {r["ref"]: r["status"] for r in im.check_catalog_refs(None, hardware, links)}
        self.assertEqual(got, {"hardware:ok.json": "present", "hardware:gone.json": "missing",
                               "hardware:bad.json": "malformed_json", "hardware:list.json": "missing_id",
                               "hardware:noid.json": "missing_id"})

    def test_catalog_ref_check_raises_when_the_pinned_commit_is_unavailable(self):
        with tempfile.TemporaryDirectory() as root:
            subprocess.run(["git", "init", "-q", root], check=True)
            src = im.GitSource(root, "0" * 40, "r")
            links = {"hardware": {"a": {"catalog_ref": "hardware:x.json"}}}
            with self.assertRaises(subprocess.CalledProcessError):
                im.check_catalog_refs(None, src, links)

    def test_strix_halo_installed_memory_is_not_guessed(self):
        for run in DATA["runs"]:
            if run["run_id"].startswith("pr533-strix-"):
                self.assertIsNone(run["hardware"]["installed_memory_bytes"], run["run_id"])

    def test_unrecognised_file_is_unknown(self):
        self.assertEqual(im.classify(im.MARKET + "new-thing-2026-12-01/whatever.json"), ("unknown", None))
        self.assertEqual(im.classify(im.MARKET + "mr09-D9-r4.json"), ("individual_run", "transformers_repeat"))
        self.assertEqual(im.classify(im.T2 + "foo-preflight.json"), ("source_document", "capacity_preflight"))

    def test_unmapped_identity_links_to_nothing(self):
        got = im.link(im.load_links(), "hardware", "Some Future GPU")
        self.assertEqual((got["catalog_ref"], got["link_status"]), (None, "unmapped"))

    def test_gaps_list_unknown_controls(self):
        run = im.Builder.empty_run("x", {"repository": "r", "commit": "0" * 40, "pull_request": None}, "")
        gaps = im.Builder.gaps(run)
        self.assertIn("engine.version_or_commit", gaps)
        self.assertIn("system.kernel", gaps)


if __name__ == "__main__":
    unittest.main()
