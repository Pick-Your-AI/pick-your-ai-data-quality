"""Generate, run and check the converted compatibility rules.

    python3 compatibility-rules/tools/compat.py generate   # rulesets, coverage, needs, results
    python3 compatibility-rules/tools/compat.py check      # fail on drift or unmet expectations
    python3 compatibility-rules/tools/compat.py sources --research-root PATH
                                                   # verify pins, quotes, headings upstream

Standard library only. The frozen v1 evaluator is loaded from the vendored,
blob-pinned copy and is never modified.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import itertools
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))

from dsl import NEEDS_PREFIX, needs_tags  # noqa: E402
from needs_source import NEEDS  # noqa: E402
from rules_source import ALL_OUTCOMES, FILES  # noqa: E402

VENDOR = ROOT / "vendor" / "research"
LOCK = ROOT / "sources.lock.json"
PUBLISHED_AT = "2026-12-03T00:00:00Z"
RULESET_VERSION = "0.1.0"


def dump(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def git_blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def lock() -> dict:
    return json.loads(LOCK.read_text())


def verify_vendor() -> list[str]:
    """Vendored bytes must equal the pinned upstream blobs."""
    errors = []
    pinned = lock()["vendored"]
    on_disk = {p.relative_to(VENDOR).as_posix() for p in VENDOR.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    for path in sorted(on_disk - set(pinned)):
        errors.append(f"unpinned vendored file: {path}")
    for path, blob in sorted(pinned.items()):
        f = VENDOR / path
        if not f.is_file():
            errors.append(f"missing vendored file: {path}")
        elif git_blob_sha(f.read_bytes()) != blob:
            errors.append(f"vendored bytes differ from pinned blob: {path}")
    return errors


def frozen_evaluator():
    path = VENDOR / "contracts/v1/reference/evaluate.py"
    if git_blob_sha(path.read_bytes()) != lock()["vendored"]["contracts/v1/reference/evaluate.py"]:
        raise SystemExit("frozen evaluator does not match its pin")
    spec = importlib.util.spec_from_file_location("frozen_v1_evaluate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------------ generate
def to_v1(rule: dict) -> dict:
    return {
        "id": rule["id"], "severity": rule["severity"], "applies_when": rule["applies_when"],
        "assert": rule["assert_"], "on_unknown": rule["on_unknown"], "message": rule["message"],
        "remediation": rule["remediation"], "affected_kinds": rule["affected_kinds"],
        "owner": f"pick-your-ai-research:{rule['prose_id']}",
    }


def rulesets() -> dict[str, dict]:
    return {f["key"]: {
        "schema_version": "1.0.0", "id": f"rules.dq.{f['key']}", "version": RULESET_VERSION,
        "published_at": PUBLISHED_AT, "rules": [to_v1(r) for r in f["rules"]],
    } for f in FILES}


def coverage() -> dict:
    research = lock()["research"]
    files = []
    for f in FILES:
        rules = {r["id"]: r for r in f["rules"]}
        entries = []
        for p in f["prose_rules"]:
            e = dict(p)
            ids = e["rule_ids"]
            e["needs"] = sorted(set().union(*[needs_tags([rules[i]["applies_when"], rules[i]["assert_"]]) for i in ids])) if ids else []
            e["reachable_outcomes"] = {i: rules[i]["reach"] for i in ids}
            entries.append(e)
        files.append(dict(
            prose=f["prose"], prose_blob=research["prose"][f["prose"]], ruleset=f"rulesets/{f['key']}.ruleset.json",
            title=f["title"], prose_rules=entries))
    decisions = [dict(rule_id=r["id"], prose_id=r["prose_id"], chosen_on_unknown=r["on_unknown"],
                      reason="Prose fixes severity but states no on_unknown policy; 'review' chosen pending #40.")
                 for f in FILES for r in f["rules"] if not r["on_unknown_stated"]]
    return dict(
        research=dict(repository=research["repository"], commit=research["commit"]),
        format="frozen contracts/v1 Ruleset 1.0.0 (unchanged grammar); unknown-only branches use the needs() convention, see needs.json",
        files=files, on_unknown_decisions=decisions)


def needs_doc() -> dict:
    used = sorted(set().union(*[needs_tags([r["applies_when"], r["assert_"]]) for f in FILES for r in f["rules"]]))
    return dict(
        convention=f"A predicate eq(build pointer '{NEEDS_PREFIX}<tag>', true). The frozen build schema has additionalProperties:false "
                   "at its root, so the pointer never resolves and the frozen evaluator returns unknown. It stands for an operand that "
                   "does not exist in contracts/v1; replace it with a real operand in a reviewed vNext ruleset.",
        needs={t: dict(NEEDS[t], used_by=sorted(r["id"] for f in FILES for r in f["rules"]
                                                 if t in needs_tags([r["applies_when"], r["assert_"]]))) for t in used})


# ------------------------------------------------------------------ evaluate
def real_items() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted((VENDOR / "catalog/proposals").glob("*.json"))]


def edge_items() -> list[dict]:
    return json.loads((ROOT / "scenarios/edge-catalog.json").read_text())["items"]


def snapshot(items, sid) -> dict:
    return {"schema_version": "1.0.0", "id": sid, "revision": 1, "captured_at": PUBLISHED_AT, "items": items}


def expand(scenario: dict, catalog: dict[str, dict]) -> dict:
    selections = []
    for i, s in enumerate(scenario["selections"]):
        item = catalog[s["item"]]
        selections.append({
            "id": s.get("id", f"sel_{s.get('role', 'primary')}_{item['kind']}_{i}"), "kind": item["kind"],
            "catalog_item_id": item["id"], "catalog_item_version": s.get("version", item["version"]),
            "role": s.get("role", "primary"), "enabled": s.get("enabled", True), "settings": s.get("settings", {})})
    return {
        "schema_version": "1.0.0", "id": "build.dq." + hashlib.sha1(scenario["id"].encode()).hexdigest()[:16], "revision": 1,
        "name": scenario["id"][:160], "owner_ref": "data-quality.compatibility-rules", "lifecycle": "draft",
        "created_at": PUBLISHED_AT, "updated_at": PUBLISHED_AT,
        "objectives": {"region": "us-east-1", "currency": "USD", "data_classification": "internal",
                       **scenario.get("objectives", {})},
        "locks": {"catalog_snapshot_id": "catalog.dq.pinned", "ruleset_id": "rules.dq.all",
                  "ruleset_version": RULESET_VERSION, "dependency_graph_id": "dependencies.core.1",
                  "dependency_graph_revision": 1},
        "selections": selections, "links": []}


def sweep(scenario: dict, items: list[dict]) -> list[dict]:
    """Cartesian product over every real record of each '*' kind."""
    axes = [[i["id"] for i in items if i["kind"] == s["kind"]] if s.get("item") == "*" else [s["item"]]
            for s in scenario["selections"]]
    out = []
    for combo in itertools.product(*axes):
        sc = copy.deepcopy(scenario)
        for s, item in zip(sc["selections"], combo):
            s["item"] = item
        sc["id"] = scenario["id"] + "." + ".".join(c for c, s in zip(combo, scenario["selections"]) if s.get("item") == "*")
        out.append(sc)
    return out


def evaluate(build: dict, snap: dict, metrics=None) -> dict[str, str]:
    ev = frozen_evaluator()
    outcomes = {}
    for rs in rulesets().values():
        result = ev.Evaluator(build, snap, rs, metrics).evaluate()
        outcomes.update({f["rule_id"]: f["outcome"] for f in result["findings"]})
    return outcomes


def run_all() -> dict:
    real = real_items()
    edge = real + edge_items()
    out = {}
    for name, items in (("real-records", real), ("edge-cases", edge)):
        catalog = {i["id"]: i for i in items}
        snap = snapshot(items, f"catalog.dq.{name}")
        doc = json.loads((ROOT / f"scenarios/{name}.json").read_text())
        rows = []
        for sc in doc["scenarios"]:
            for concrete in (sweep(sc, items) if any(s.get("item") == "*" for s in sc["selections"]) else [sc]):
                build = expand(concrete, catalog)
                rows.append(dict(id=concrete["id"], description=sc["description"],
                                 selections={s["kind"]: s["catalog_item_id"] for s in build["selections"]},
                                 outcomes=evaluate(build, snap, sc.get("metrics")),
                                 expect=sc.get("expect", {}) if concrete is sc else {}))
        out[name] = rows
    return out


def field_coverage() -> dict:
    """For every catalog pointer a rule reads: how many real records carry it."""
    items = real_items()
    pointers = {}

    def walk(x, rid):
        if isinstance(x, dict):
            ref = x.get("ref")
            if isinstance(ref, dict) and ref.get("scope") == "catalog":
                pointers.setdefault((ref["kind"], ref["pointer"]), set()).add(rid)
            for v in x.values():
                walk(v, rid)
        elif isinstance(x, list):
            for v in x:
                walk(v, rid)
    for f in FILES:
        for r in f["rules"]:
            walk([r["applies_when"], r["assert_"]], r["id"])
    rows = []
    for (kind, pointer), rids in sorted(pointers.items()):
        of_kind = [i for i in items if i["kind"] == kind]
        key = pointer.strip("/").split("/")
        have = [i["id"] for i in of_kind if _has(i, key)]
        rows.append(dict(kind=kind, pointer=pointer, records_of_kind=len(of_kind), records_with_field=len(have),
                         records=have if len(have) < len(of_kind) else "all", rules=sorted(rids)))
    return dict(note="Real records = catalog/proposals at the pinned research commit, kinds read by these rules.", fields=rows)


def _has(doc, key):
    for k in key:
        if not isinstance(doc, dict) or k not in doc:
            return False
        doc = doc[k]
    return True


def summarize(results: dict) -> dict:
    seen = {}
    for rows in results.values():
        for row in rows:
            for rid, o in row["outcomes"].items():
                seen.setdefault(rid, set()).add(o)
    return {rid: sorted(v) for rid, v in sorted(seen.items())}


def serialize(results: dict) -> dict:
    """Group each scenario's outcomes by state to keep the committed file reviewable."""
    out = {}
    for name, rows in results.items():
        out[name] = []
        for row in rows:
            grouped = {state: sorted(r for r, o in row["outcomes"].items() if o == state) for state in ALL_OUTCOMES}
            out[name].append({**{k: v for k, v in row.items() if k != "outcomes"}, "outcomes": grouped})
    return out


def outputs() -> dict[str, str]:
    results = run_all()
    files = {f"rulesets/{k}.ruleset.json": dump(v) for k, v in rulesets().items()}
    files["coverage.json"] = dump(coverage())
    files["needs.json"] = dump(needs_doc())
    files["results/evaluation.json"] = dump(dict(
        evaluator="vendored frozen contracts/v1/reference/evaluate.py (pinned blob)",
        observed_outcomes=summarize(results), scenarios=serialize(results)))
    files["results/record-field-coverage.json"] = dump(field_coverage())
    return files


# --------------------------------------------------------------------- check
def check() -> list[str]:
    errors = verify_vendor()
    if errors:
        return errors
    files = outputs()
    for rel, text in files.items():
        p = ROOT / rel
        if not p.is_file() or p.read_text() != text:
            errors.append(f"generated file out of date: {rel} (run: compat.py generate)")
    results = json.loads(files["results/evaluation.json"])
    for rows in results["scenarios"].values():
        for row in rows:
            row["outcomes"] = {r: state for state, ids in row["outcomes"].items() for r in ids}
        for row in rows:
            for rid, want in row["expect"].items():
                got = row["outcomes"].get(rid)
                if got != want:
                    errors.append(f"{row['id']}: {rid} expected {want}, got {got}")
    observed = results["observed_outcomes"]
    for f in FILES:
        for r in f["rules"]:
            got = set(observed.get(r["id"], []))
            if got != set(r["reach"]):
                errors.append(f"{r['id']}: declared reachable {r['reach']} but observed {sorted(got)}")
    ids = [r["id"] for f in FILES for r in f["rules"]]
    if len(ids) != len(set(ids)):
        errors.append("duplicate rule id across rulesets")
    for f in FILES:
        mapped = {i for p in f["prose_rules"] for i in p["rule_ids"]}
        for r in f["rules"]:
            if r["id"] not in mapped:
                errors.append(f"{r['id']} is not mapped from any prose rule")
            if set(r["reach"]) - set(ALL_OUTCOMES):
                errors.append(f"{r['id']}: bad reach")
        for p in f["prose_rules"]:
            if not p["rule_ids"] and not (p.get("covered_by") or p.get("owner") or p["disposition"] == "non_rule_section"):
                errors.append(f"{p['prose_id']} has neither rules nor a documented reason")
            for c in p.get("covered_by", []):
                if c not in ids:
                    errors.append(f"{p['prose_id']} covered_by unknown rule {c}")
    used = set(json.loads(files["needs.json"])["needs"])
    for t in set(NEEDS) - used:
        errors.append(f"needs tag defined but unused: {t}")
    return errors


def sources(research_root: Path) -> list[str]:
    """Verify pins, quotes and heading coverage against the pinned upstream commit."""
    lk = lock()
    commit = lk["research"]["commit"]

    def show(path):
        return subprocess.run(["git", "-C", str(research_root), "show", f"{commit}:{path}"],
                              capture_output=True, check=True).stdout

    def blob(path):
        return subprocess.run(["git", "-C", str(research_root), "rev-parse", f"{commit}:{path}"],
                              capture_output=True, text=True, check=True).stdout.strip()
    errors = []
    for path, b in {**lk["vendored"], **lk["research"]["prose"]}.items():
        if blob(path) != b:
            errors.append(f"pin mismatch upstream: {path}")
    listed = subprocess.run(["git", "-C", str(research_root), "ls-tree", "-r", "--name-only", commit, "research/"],
                            capture_output=True, text=True, check=True).stdout.split()
    prose_files = sorted(p for p in listed if re.match(r"research/T[123][^/]*/rules/[^/]+\.md$", p))
    if prose_files != sorted(f["prose"] for f in FILES):
        errors.append(f"prose rule files upstream differ from converted set: {prose_files}")
    for f in FILES:
        text = show(f["prose"]).decode()
        headings = set(re.findall(r"^## (.*)$", text, re.M))
        mapped = {p["heading"] for p in f["prose_rules"]}
        for h in sorted(headings - mapped):
            errors.append(f"{f['prose']}: unmapped heading {h!r}")
        for h in sorted(mapped - headings):
            errors.append(f"{f['prose']}: mapped heading not found {h!r}")
    for tag, n in NEEDS.items():
        for e in n["evidence"]:
            if "quote" in e and e["quote"] not in show(e["file"]).decode():
                errors.append(f"needs {tag}: quote not found in {e['file']}")
    schema = json.loads(show("contracts/v1/schemas/ruleset.schema.json"))
    ops = set()
    for alt in schema["$defs"]["expression"]["oneOf"]:
        o = alt["properties"]["op"]
        ops |= set(o.get("enum", [o.get("const")]))
    if ops & {"add", "sub", "mul", "div", "sum", "product"}:
        errors.append("ruleset grammar gained arithmetic; revisit NO_ARITHMETIC needs")
    return errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["generate", "check", "sources"])
    ap.add_argument("--research-root", type=Path)
    a = ap.parse_args()
    if a.command == "generate":
        errs = verify_vendor()
        if errs:
            raise SystemExit("\n".join(errs))
        for rel, text in outputs().items():
            p = ROOT / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        errs = check()
    elif a.command == "check":
        errs = check()
    else:
        if not a.research_root:
            raise SystemExit("--research-root is required")
        errs = sources(a.research_root)
    for e in errs:
        print("ERROR:", e)
    print("ok" if not errs else f"{len(errs)} error(s)")
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
