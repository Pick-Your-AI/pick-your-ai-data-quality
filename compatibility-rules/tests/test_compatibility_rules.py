"""Run: python3 -m unittest discover -s compatibility-rules/tests -v

Schema tests need ``jsonschema`` (skipped without it). Upstream source checks
need a pick-your-ai-research checkout: set PYA_RESEARCH_ROOT.
"""
import json
import os
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import compat  # noqa: E402
from dsl import NEEDS_PREFIX  # noqa: E402

SCHEMAS = compat.VENDOR / "contracts/v1/schemas"

try:
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource
except ImportError:  # pragma: no cover - depends on environment
    Draft202012Validator = None


def validator(name):
    resources = []
    for p in SCHEMAS.glob("*.schema.json"):
        doc = json.loads(p.read_text())
        resources += [(doc["$id"], Resource.from_contents(doc)), (p.name, Resource.from_contents(doc))]
    registry = Registry().with_resources(resources)
    return Draft202012Validator(json.loads((SCHEMAS / name).read_text()), registry=registry)


class GeneratedArtifacts(unittest.TestCase):
    def test_vendor_pins_drift_expectations_reachability_and_mapping(self):
        self.assertEqual(compat.check(), [])

    def test_every_needs_tag_is_unresolvable_in_a_valid_build(self):
        build = json.loads((SCHEMAS / "build.schema.json").read_text())
        self.assertIs(build["additionalProperties"], False)
        self.assertNotIn(NEEDS_PREFIX.strip("/").split("/")[0], build["properties"])

    def test_eight_prose_files_have_one_ruleset_each(self):
        cov = json.loads((ROOT / "coverage.json").read_text())
        self.assertEqual(len(cov["files"]), 8)
        for f in cov["files"]:
            self.assertTrue((ROOT / f["ruleset"]).is_file())

    def test_real_record_results_use_only_real_records(self):
        res = json.loads((ROOT / "results/evaluation.json").read_text())
        real = {i["id"] for i in compat.real_items()}
        for row in res["scenarios"]["real-records"]:
            self.assertLessEqual(set(row["selections"].values()), real, row["id"])

    def test_frozen_evaluator_outcomes_cover_all_four_states(self):
        res = json.loads((ROOT / "results/evaluation.json").read_text())
        seen = {o for v in res["observed_outcomes"].values() for o in v}
        self.assertEqual(seen, {"pass", "fail", "unknown", "skipped"})


@unittest.skipIf(Draft202012Validator is None, "jsonschema not installed")
class FrozenSchemas(unittest.TestCase):
    def test_rulesets_validate_against_frozen_v1_schema(self):
        v = validator("ruleset.schema.json")
        for p in sorted((ROOT / "rulesets").glob("*.json")):
            errors = [e.message for e in v.iter_errors(json.loads(p.read_text()))]
            self.assertEqual(errors, [], p.name)

    def test_catalog_items_and_snapshots_validate(self):
        v = validator("catalog-snapshot.schema.json")
        for name, items in (("real", compat.real_items()), ("edge", compat.real_items() + compat.edge_items())):
            errors = [e.message for e in v.iter_errors(compat.snapshot(items, f"catalog.dq.{name}"))]
            self.assertEqual(errors, [], name)

    def test_scenario_builds_validate(self):
        v = validator("build.schema.json")
        items = compat.real_items() + compat.edge_items()
        catalog = {i["id"]: i for i in items}
        for name in ("real-records", "edge-cases"):
            for sc in json.loads((ROOT / f"scenarios/{name}.json").read_text())["scenarios"]:
                for concrete in compat.sweep(sc, items) if any(s.get("item") == "*" for s in sc["selections"]) else [sc]:
                    errors = [e.message for e in v.iter_errors(compat.expand(concrete, catalog))]
                    self.assertEqual(errors, [], concrete["id"])


@unittest.skipUnless(os.environ.get("PYA_RESEARCH_ROOT"), "PYA_RESEARCH_ROOT not set")
class UpstreamSources(unittest.TestCase):
    def test_pins_quotes_and_heading_coverage(self):
        self.assertEqual(compat.sources(Path(os.environ["PYA_RESEARCH_ROOT"])), [])


if __name__ == "__main__":
    unittest.main()
