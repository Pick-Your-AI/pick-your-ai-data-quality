#!/usr/bin/env python3
"""Import the pinned research measurement trees into measurement-link tables.

Reads Git objects only (``git -C <root> show <sha>:<path>``); it never touches
the research working tree. Outputs, under ``measurements/data/``:

  inventory.json       every in-scope file, classified (denominator)
  runs.json            measurement_run rows: what was run, with catalog links
  values.json          measurement_value rows: one per repeat x metric x phase/scope
  summary_series.json  published aggregates, reconciled against member runs
  report.json          counts, exclusions, integrity, findings, #533 reconciliation

Stdlib only. Usage:

  python3 measurements/tools/import_measurements.py \
      --research-root ../pick-your-ai-research [--hardware-root ../pick-your-ai-hardware] [--check]

``--check`` regenerates in memory and fails if the committed data differ.
"""

import argparse
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MEAS = os.path.dirname(HERE)
DATA = os.path.join(MEAS, "data")

MARKET = "research/market/measurements/"
T2 = "research/T2-infrastructure/measurements/"


class ImportErrorStrict(Exception):
    """Raised when pinned inputs contradict themselves (hash or config mismatch)."""


# --------------------------------------------------------------------------- inputs


class GitSource:
    """Read-only access to one commit of a repository."""

    def __init__(self, root, commit, repository, pull_request=None):
        self.root, self.commit = root, commit
        self.repository, self.pull_request = repository, pull_request

    def _git(self, *args):
        return subprocess.run(["git", "-C", self.root] + list(args), check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout

    def read(self, path):
        return self._git("show", "%s:%s" % (self.commit, path))

    def json(self, path):
        return json.loads(self.read(path).decode("utf-8"))

    def exists(self, path):
        """Whether path is in the pinned commit. Raises if the commit itself is not available."""
        self._git("cat-file", "-e", self.commit + "^{commit}")
        return subprocess.run(["git", "-C", self.root, "cat-file", "-e", "%s:%s" % (self.commit, path)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0

    def ls(self, prefix):
        out = self._git("ls-tree", "-r", "--name-only", self.commit, "--", prefix)
        return sorted(p for p in out.decode("utf-8").splitlines() if p)

    def origin(self):
        return {"repository": self.repository, "commit": self.commit,
                "pull_request": self.pull_request}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------- inventory

# Ordered rules: first match wins. Anything unmatched is classified `unknown`
# (kept in the denominator, never silently dropped).
RULES = [
    (r"/mr09-(D\d+|GM\d+)-r\d+\.json$", "individual_run", "transformers_repeat"),
    (r"/(H1-r\d+|init-r\d+)\.json$", "individual_run", "native_init_repeat"),
    (r"^" + T2 + r"rtx-pro-4000-blackwell-sff-measurements-[^/]+\.json$", "individual_run", "contributor_scenarios"),
    (r"^" + T2 + r"ryzen-ai-max-395-llamacpp-[^/]+\.json$", "individual_run", "contributor_observations"),
    (r"/mr09-results-summary\.json$", "summary_series", "repeat_summary"),
    (r"/(comparison|qualification)-summary\.json$", "summary_series", "repeat_summary"),
    (r"^" + T2 + r"rtx-pro-4000-blackwell-sff-power-[^/]+\.json$", "summary_series", "contributor_telemetry_summary"),
    (r"-preflight[^/]*\.json$", "source_document", "capacity_preflight"),
    (r"cleanup\.json$", "source_document", "cleanup_receipt"),
    (r"execution-ledger\.json$", "source_document", "execution_ledger"),
    (r"\.md$", "source_document", "protocol_or_narrative"),
    (r"\.(py|ps1|cpp|hpp|patch)$", "source_document", "harness_or_patch_source"),
    (r"/LICENSE\.upstream$", "source_document", "upstream_license"),
    (r"/(llmfit-[^/]+|modelfit-audit|planner-observation|comparison|gguf-parser-estimate|estimator-prediction|"
     r"estimator-profile|prediction-freeze|prediction-receipt|matching-report|source-audit|"
     r"instrumentation-source-readback)\.json$", "source_document", "estimator_or_source_analysis"),
    (r"/estimator-[^/]+\.json$", "source_document", "estimator_build_receipt"),
    (r"(artifacts|source-manifest|copy-plan-v\d+|moe-plan)\.json$", "source_document", "artifact_manifest_or_plan"),
    (r"/(build|build-loader-v\d+|build-log|quota-selftest|cuda-cap-probe(-v\d+)?|cuda-versions|"
     r"validation-receipt|final-validation-receipt|receiving-validation-receipt|utf8-check|semantic-review|"
     r"preparation|setup|inventory|initial-inventory|cpu|mr09-inventory-[^/]+)\.json$",
     "source_document", "build_environment_or_review_receipt"),
    (r"^" + T2 + r"blackwell-intake-review-[^/]+\.json$", "source_document", "intake_disposition"),
    (r"^" + T2 + r"precision-reference-[^/]+\.json$", "source_document", "source_checked_note"),
]


def classify(path):
    for pattern, record_class, role in RULES:
        if re.search(pattern, path):
            return record_class, role
    return "unknown", None


# --------------------------------------------------------------------------- catalog links


def load_links():
    with open(os.path.join(MEAS, "catalog-links.json"), encoding="utf-8") as fh:
        return json.load(fh)


def link(links, kind, key):
    entry = links[kind].get(key)
    if entry is None:
        return {"catalog_ref": None, "link_status": "unmapped", "link_basis": "no entry in catalog-links.json for %r" % key,
                "candidates": []}
    return {"catalog_ref": entry.get("catalog_ref"), "link_status": entry["link_status"],
            "link_basis": entry["link_basis"], "candidates": entry.get("candidates", [])}


# --------------------------------------------------------------------------- builders


class Builder:
    def __init__(self, research, pr533, links):
        self.research, self.pr533, self.links = research, pr533, links
        self.runs, self.values, self.series = [], [], []
        self.exclusions, self.findings = [], []
        self.integrity = {}          # path -> {"status", "reference_path"}
        self.blobs = {}              # path -> bytes (main or PR)

    # -- helpers
    def blob(self, src, path):
        if path not in self.blobs:
            self.blobs[path] = src.read(path)
        return self.blobs[path]

    def doc(self, src, path):
        return json.loads(self.blob(src, path).decode("utf-8"))

    def exclude(self, path, pointer, reason):
        self.exclusions.append({"source_path": path, "pointer": pointer, "reason": reason})

    def add_value(self, run_id, repeat, metric, value, unit, scope, method, path, pointer, phase=None, bounds=None):
        self.values.append({
            "value_id": "%s/r%s/%s/%s/%s" % (run_id, repeat, phase or "-", metric, scope),
            "run_id": run_id, "repeat": repeat, "metric": metric, "phase": phase,
            "value": value, "bounds": bounds, "unit": unit, "scope": scope, "method": method,
            "source_path": path, "pointer": pointer,
        })

    def record_integrity(self, path, expected, reference_path):
        actual = sha256(self.blobs[path])
        if actual != expected:
            raise ImportErrorStrict("%s: sha256 %s != %s recorded in %s" % (path, actual, expected, reference_path))
        self.integrity[path] = {"status": "matched_in_tree_reference", "reference_path": reference_path}

    def repeat_entry(self, path, repeat, started, finished, status):
        integ = self.integrity.get(path, {"status": "no_in_tree_reference", "reference_path": None})
        return {"repeat": repeat, "source_path": path, "source_sha256": sha256(self.blobs[path]),
                "started_utc": started, "finished_utc": finished, "status": status, "integrity": integ}

    @staticmethod
    def gaps(run):
        """R4-R12 run-level controls that are unknown; they limit use, never block storage."""
        checks = [
            ("hardware.catalog_ref", run["hardware"]["catalog_ref"]),
            ("hardware.device_count", run["hardware"]["device_count"]),
            ("model.revision", run["model"]["revision"]),
            ("model.artifacts[].sha256", [a for a in run["model"]["artifacts"] if a.get("sha256")]),
            ("model.catalog_ref", run["model"]["catalog_ref"]),
            ("engine.version_or_commit", run["engine"]["version"] or run["engine"]["commit"]),
            ("engine.binary_or_distribution_sha256", run["engine"]["binary_sha256"] or run["engine"]["artifacts"]),
            ("engine.catalog_ref", run["engine"]["catalog_ref"]),
            ("settings.context_tokens", run["settings"]["context_tokens"]),
            ("settings.kv_cache_type", run["settings"]["kv_cache_type"]),
            ("settings.flash_attention", run["settings"]["flash_attention"]),
            ("workload.harness", run["workload"]["harness"]),
            ("workload.prompt_tokens", run["workload"]["prompt_tokens"]),
            ("workload.cache_state", run["workload"]["cache_state"]),
            ("system.os", run["system"]["os"]),
            ("system.kernel", run["system"]["kernel"]),
            ("system.driver", run["system"]["driver"]),
        ]
        return [name for name, val in checks if val in (None, [], "")]

    def finish_run(self, run):
        repeat_numbers = [repeat["repeat"] for repeat in run["repeats"]]
        if len(repeat_numbers) != len(set(repeat_numbers)):
            duplicates = sorted({number for number in repeat_numbers if repeat_numbers.count(number) > 1})
            raise ImportErrorStrict("duplicate repeat %s in %s" % (duplicates, run["run_id"]))
        run["gaps"] = self.gaps(run)
        pinned = (run["model"]["artifacts"] and all(a.get("sha256") for a in run["model"]["artifacts"])
                  and (run["engine"]["commit"] or run["engine"]["version"]) and run["hardware"]["observed_name"])
        all_matched = all(r["integrity"]["status"] == "matched_in_tree_reference" for r in run["repeats"])
        if run["verification"] is None:
            run["verification"] = "integrity_checked" if (pinned and all_matched) else "unverified_individual_run"
        self.runs.append(run)

    @staticmethod
    def empty_run(run_id, origin, disposition):
        return {
            "run_id": run_id, "origin": origin, "record_class": "individual_run",
            "verification": None, "review_disposition": disposition,
            "hardware": {"observed_name": None, "catalog_ref": None, "link_status": None, "link_basis": None,
                         "candidates": [], "device_count": None, "memory_kind": None,
                         "installed_memory_bytes": None, "gpu_addressable_memory_bytes": None,
                         "power_limit_w": None},
            "model": {"observed_id": None, "catalog_ref": None, "link_status": None, "link_basis": None,
                      "candidates": [], "revision": None, "format": None, "weight_dtype": None,
                      "quantization": None, "artifacts": []},
            "engine": {"name": None, "version": None, "commit": None, "binary_sha256": None, "artifacts": [],
                       "backend": None, "command": None, "catalog_ref": None, "link_status": None,
                       "link_basis": None, "candidates": []},
            "settings": {"context_tokens": None, "parallel_sequences": None, "batch": None, "ubatch": None,
                         "kv_cache_type": None, "flash_attention": None, "speculative_decoding": None,
                         "offload": None, "basis": None},
            "workload": {"harness": None, "harness_sha256": None, "protocol_sha256": None, "prompt_tokens": None,
                         "output_tokens": None, "warmup": None, "cache_state": None, "seed": None},
            "system": {"os": None, "kernel": None, "driver": None, "runtime_versions": {}},
            "repeats": [], "supersedes": None, "notes": [],
        }

    def set_link(self, section, kind, key):
        section.update(link(self.links, kind, key))

    # -- MR-09 transformers cells ---------------------------------------------------
    def mr09_transformers(self, summary_path):
        src = self.research
        summary = self.doc(src, summary_path)
        base = summary_path.rsplit("/", 1)[0] + "/"
        for item in summary["input_checksums"]:
            path = base + item["file"]
            self.blob(src, path)
            self.record_integrity(path, item["sha256"], summary_path)
        by_cell = {}
        for path in sorted(p for p in src.ls(base) if re.search(r"/mr09-[A-Z]+\d+-r\d+\.json$", p)):
            if path.rsplit("/", 1)[0] + "/" != base:
                continue
            d = self.doc(src, path)
            by_cell.setdefault(d["cell"], []).append((path, d))
        for cell, reps in sorted(by_cell.items()):
            first = reps[0][1]
            for path, d in reps[1:]:
                for key in ("configuration", "model_id", "revision", "script_sha256", "protocol_sha256", "environment"):
                    if d[key] != first[key]:
                        raise ImportErrorStrict("%s: %s differs from repeat 1 of %s" % (path, key, cell))
            run_id = "mr09-transformers-%s" % cell
            run = self.empty_run(run_id, src.origin(), first["classification"])
            hw = first["hardware"]
            smi = hw["nvidia_smi_csv"].splitlines()
            smi_row = dict(zip([h.strip() for h in smi[0].split(",")], [v.strip() for v in smi[1].split(",")]))
            run["hardware"].update({"observed_name": hw["gpu"], "device_count": hw["count"], "memory_kind": "dedicated",
                                    "gpu_addressable_memory_bytes": hw["driver_total_bytes"]})
            self.set_link(run["hardware"], "hardware", hw["gpu"])
            cfg, art = first["configuration"], first["artifact_manifest"]
            run["model"].update({"observed_id": first["model_id"], "revision": first["revision"],
                                 "format": art["model_format"], "weight_dtype": cfg["weight_dtype"],
                                 "quantization": cfg["weight_quantization"],
                                 "artifacts": [{"file": a["file"], "bytes": a["bytes"], "sha256": a["sha256"]}
                                               for a in art["artifacts"]]})
            self.set_link(run["model"], "model", first["model_id"])
            env = first["environment"]
            run["engine"].update({"name": "transformers", "version": env["packages"]["transformers"],
                                  "backend": "cuda", "command": " ".join(first["command_argv"])})
            self.set_link(run["engine"], "engine", "transformers@" + env["packages"]["transformers"])
            run["settings"].update({
                "context_tokens": None, "parallel_sequences": cfg["active_sequences"],
                "kv_cache_type": cfg["kv_cache"], "flash_attention": None, "speculative_decoding": False,
                "offload": cfg["offload"],
                "basis": "configuration object of each repeat; attention_backend=%s, graph_capture=%s, compile=%s, "
                         "tensor/pipeline parallel=%s/%s" % (cfg["attention_backend"], cfg["graph_capture"],
                                                             cfg["compile"], cfg["tensor_parallel_size"],
                                                             cfg["pipeline_parallel_size"])})
            run["workload"].update({"harness": first["command_argv"][0], "harness_sha256": first["script_sha256"],
                                    "protocol_sha256": first["protocol_sha256"],
                                    "prompt_tokens": cfg["prompt_tokens_per_sequence"],
                                    "output_tokens": first["actual_tokens"]["greedy_tokens_produced_per_sequence"],
                                    "warmup": True, "cache_state": first["warmup_reset"], "seed": cfg["seed"]})
            run["system"].update({
                "os": "Windows (inferred from MSC Python build string)", "driver": "NVIDIA " + smi_row["driver_version"],
                "runtime_versions": dict([("python", env["python"].split(" ")[0]), ("torch", env["torch"]),
                                          ("cuda_build", env["cuda_build"])] + sorted(env["packages"].items()))})
            run["notes"].append("context_tokens is null: the harness does not set a context limit; cache tokens per "
                                "sequence = %d" % first["actual_tokens"]["cache_tokens_per_sequence"])
            for path, d in reps:
                rep = d["repetition"]
                run["repeats"].append(self.repeat_entry(path, rep, d["started_utc"], d["finished_utc"], d["status"]))
                self.add_value(run_id, rep, "driver_free_bytes", hw_free(d), "bytes", "device:cuda:0",
                               "driver-reported free memory before load", path, "/hardware/initial_driver_free_bytes",
                               phase="pre_run")
                for i, ph in enumerate(d["phases"]):
                    for metric in ("current_allocated_bytes", "current_reserved_bytes", "peak_allocated_bytes",
                                   "peak_reserved_bytes"):
                        self.add_value(run_id, rep, metric, ph[metric], "bytes", "process:torch_cuda_allocator",
                                       "torch.cuda memory counter at end of phase", path,
                                       "/phases/%d/%s" % (i, metric), phase=ph["phase"])
                    self.add_value(run_id, rep, "driver_free_bytes", ph["driver_free_bytes"], "bytes", "device:cuda:0",
                                   "driver-reported free memory at end of phase", path,
                                   "/phases/%d/driver_free_bytes" % i, phase=ph["phase"])
                    self.add_value(run_id, rep, "elapsed_seconds", ph["elapsed_seconds"], "s", "phase_wall_clock",
                                   "harness timer around phase", path, "/phases/%d/elapsed_seconds" % i,
                                   phase=ph["phase"])
                    self.exclude(path, "/phases/%d/driver_total_bytes" % i, "constant device total; stored once as "
                                 "hardware.gpu_addressable_memory_bytes")
                if "native_kv_prefill_payload" in d:
                    self.add_value(run_id, rep, "kv_payload_bytes", d["native_kv_prefill_payload"]["measured_bytes"],
                                   "bytes", "kv_tensors", "native KV tensor payload only", path,
                                   "/native_kv_prefill_payload/measured_bytes", phase="prefill")
                    self.add_value(run_id, rep, "kv_payload_bytes", d["native_kv_steady_payload_bytes"], "bytes",
                                   "kv_tensors", "native KV tensor payload only", path,
                                   "/native_kv_steady_payload_bytes", phase="steady_state")
                    self.exclude(path, "/native_kv_prefill_payload/estimated_bytes",
                                 "formula estimate, not a measurement")
                if "int4_kv_prefill_payload" in d:
                    for key, phase in (("int4_kv_prefill_payload", "prefill"), ("int4_kv_steady_payload", "steady_state")):
                        self.add_value(run_id, rep, "kv_payload_bytes", d[key]["total_physical_storage_bytes"],
                                       "bytes", "kv_tensors", d[key]["method"], path,
                                       "/%s/total_physical_storage_bytes" % key, phase=phase)
                if d["error_comparisons"]:
                    self.exclude(path, "/error_comparisons", "estimator comparison, not a measurement")
            self.finish_run(run)
            self.mr09_summary_series(summary_path, summary["cells"][cell], run_id)

    def mr09_summary_series(self, path, cell, run_id):
        mine = [v for v in self.values if v["run_id"] == run_id]

        def members(metric, phase, scope=None):
            return [v["value"] for v in mine if v["metric"] == metric and v["phase"] == phase
                    and (scope is None or v["scope"] == scope)]

        for phase, metrics in cell["phases"].items():
            for metric, stat in metrics.items():
                self.add_series(path, run_id, metric, phase, "process:torch_cuda_allocator", "bytes", stat,
                                members(metric, phase), "/cells/%s/phases/%s/%s" % (run_id.rsplit("-", 1)[1], phase, metric))
        cname = run_id.rsplit("-", 1)[1]
        self.add_series(path, run_id, "driver_free_bytes", "pre_run", "device:cuda:0", "bytes",
                        cell["initial_cuda_reported_free_bytes"], members("driver_free_bytes", "pre_run"),
                        "/cells/%s/initial_cuda_reported_free_bytes" % cname)
        for key in ("native_kv_prefill_payload_bytes", "int4_kv_prefill_payload_bytes"):
            stat = cell.get(key)
            if stat is None:
                continue
            if stat["n"] == 0:
                self.exclude(path, "/cells/%s/%s" % (cname, key), "empty statistic (n=0) for a cache type not used in this cell")
                continue
            self.add_series(path, run_id, "kv_payload_bytes", "prefill", "kv_tensors", "bytes", stat,
                            members("kv_payload_bytes", "prefill"), "/cells/%s/%s" % (cname, key))

    def add_series(self, path, run_id, metric, phase, scope, unit, stat, member_values, pointer,
                   denominator=None, review="", verification=None, hardware_ref=None, src=None):
        src = src or self.research
        recon = {"status": "no_member_values_in_tree", "detail": None}
        if member_values:
            got = {"n": len(member_values), "min": min(member_values), "median": statistics.median(member_values),
                   "max": max(member_values)}
            diffs = {k: (stat.get(k), got[k]) for k in got if k in stat and stat[k] != got[k]}
            recon = {"status": "mismatch" if diffs else "matches_member_values",
                     "detail": None if not diffs else {k: {"published": a, "recomputed": b} for k, (a, b) in diffs.items()}}
            if diffs:
                self.findings.append("%s%s: published statistic differs from member runs: %s" % (path, pointer, diffs))
        self.series.append({
            "series_id": "%s#%s" % (path.rsplit("/", 2)[-2] + "/" + path.rsplit("/", 1)[1], pointer),
            "origin": src.origin(), "source_path": path, "source_sha256": sha256(self.blob(src, path)),
            "pointer": pointer, "record_class": "summary_series", "member_run_id": run_id,
            "metric": metric, "phase": phase, "scope": scope, "unit": unit,
            "statistic": {k: stat.get(k) for k in ("n", "min", "median", "mean", "max")},
            "denominator": denominator, "reconciliation": recon,
            "verification": verification or ("integrity_checked" if recon["status"] == "matches_member_values"
                                             else "unreconciled_summary"),
            "review_disposition": review or self.doc(src, path).get("classification", ""),
            "hardware_catalog_ref": hardware_ref,
        })

    # -- native llama.cpp initialization (native-qualification, H1) ------------------------
    def native_init(self, directory, summary_name, run_id, label):
        src = self.research
        summary_path = directory + summary_name
        summary = self.doc(src, summary_path)
        for obs in summary["observations"]:
            path = directory + obs["file"]
            self.blob(src, path)
            self.record_integrity(path, obs["sha256"], summary_path)
        paths = sorted(p for p in src.ls(directory) if re.search(r"/(H1|init)-r\d+\.json$", p))
        docs = [(p, self.doc(src, p)) for p in paths]
        first = docs[0][1]
        build = None
        for cand in src.ls(directory):
            if re.search(r"/build(-loader-v\d+)?\.json$", cand):
                b = self.doc(src, cand)
                if first["harness_sha256"] in b.get("executables", {}).values():
                    build = (cand, b)
        if build is None:
            raise ImportErrorStrict("%s: no build receipt lists harness %s" % (directory, first["harness_sha256"]))
        ledger_path = directory + "runtime-artifacts.json"
        ledger = self.doc(src, ledger_path)
        if sha256(self.blob(src, ledger_path)) != first["runtime_artifact_ledger_sha256"]:
            raise ImportErrorStrict("%s: runtime ledger hash differs from run record" % ledger_path)
        model_ev = self.doc(src, "evidence/mr09-smollm2-f16-gguf.json")
        if model_ev["sha256"] != first["model_sha256"]:
            raise ImportErrorStrict("model sha256 of %s not found in evidence/mr09-smollm2-f16-gguf.json" % directory)
        effective = events(first["stdout"], "effective")[0]
        run = self.empty_run(run_id, src.origin(), first["classification"])
        dev = fit_rows(first["stdout"])["device"]
        run["hardware"].update({"observed_name": "NVIDIA GeForce RTX 5070 Ti", "device_count": 1,
                                "memory_kind": "dedicated",
                                "gpu_addressable_memory_bytes": events(first["stdout"], "qualification")[0]["driver_total_bytes"]})
        if dev["description"] != "RTX 5070 Ti":
            raise ImportErrorStrict("%s: unexpected device %s" % (directory, dev["description"]))
        self.set_link(run["hardware"], "hardware", "NVIDIA GeForce RTX 5070 Ti")
        run["model"].update({"observed_id": "bartowski/SmolLM2-135M-Instruct-GGUF", "revision": model_ev["version"],
                             "format": "gguf", "weight_dtype": "f16", "quantization": "none (F16 GGUF)",
                             "artifacts": [{"file": model_ev["uri"].rsplit("/", 1)[1], "bytes": None,
                                            "sha256": model_ev["sha256"]}]})
        self.set_link(run["model"], "model", "bartowski/SmolLM2-135M-Instruct-GGUF")
        commit = build[1]["runtime_commit"]
        run["engine"].update({"name": "llama.cpp", "version": archive_tag(ledger), "commit": commit, "backend": "cuda",
                              "artifacts": [{"file": a["file"], "sha256": a["sha256"]} for a in ledger["archives"]],
                              "command": " ".join(first["argv"])})
        self.set_link(run["engine"], "engine", "llama.cpp@" + commit)
        run["settings"].update({"context_tokens": effective["context"], "parallel_sequences": effective["sequences"],
                                "batch": effective["batch"], "ubatch": effective["ubatch"], "offload": False,
                                "speculative_decoding": False,
                                "basis": "harness 'effective' event in each repeat's stdout"})
        if label == "H1":
            prof = self.doc(src, directory + "semantic-review.json")["reviewed_profile"]
            run["settings"]["kv_cache_type"] = "%s/%s" % (prof["cache_key"], prof["cache_value"])
            run["settings"]["flash_attention"] = prof["flash_attention"] == "enabled"
            run["settings"]["basis"] += "; KV types and flash attention from the reviewed declared profile in semantic-review.json"
        run["workload"].update({"harness": "native-init (" + build[0] + ")", "harness_sha256": first["harness_sha256"],
                                "prompt_tokens": 0, "output_tokens": 0, "warmup": first["warmup"],
                                "cache_state": "initialization only; no graph dispatch"})
        run["system"].update({"os": "Windows (inferred from .dll runtime paths)",
                              "driver": "NVIDIA " + parse_csv(first["driver_csv"])["driver_version"]})
        run["notes"].append("Initialization-only managed CUDA buffers; no inference, so no speed values exist.")
        for path, d in docs:
            rep = d["repetition"]
            if events(d["stdout"], "effective")[0] != effective:
                raise ImportErrorStrict("%s: effective settings differ between repeats" % path)
            run["repeats"].append(self.repeat_entry(path, rep, d["started_utc"], d["finished_utc"], d["status"]))
            caps = {e["stage"]: e for e in events(d["stdout"], "cap")}
            self.add_value(run_id, rep, "managed_device_live_bytes", caps["before_capture"]["live_bytes"], "bytes",
                           "device:CUDA0 managed buffers", "harness admission ledger (cap event before_capture)",
                           path, "/stdout mr09_event=cap stage=before_capture live_bytes", phase="initialized")
            self.add_value(run_id, rep, "peak_admitted_bytes", caps["after_cleanup"]["peak_admitted_bytes"], "bytes",
                           "device:CUDA0 managed buffers", "harness admission ledger peak (cap event after_cleanup)",
                           path, "/stdout mr09_event=cap stage=after_cleanup peak_admitted_bytes", phase="initialized")
            self.add_value(run_id, rep, "managed_device_live_bytes", caps["after_cleanup"]["live_bytes"], "bytes",
                           "device:CUDA0 managed buffers", "harness admission ledger after free",
                           path, "/stdout mr09_event=cap stage=after_cleanup live_bytes", phase="after_cleanup")
            rows = fit_rows(d["stdout"])
            for kind in ("device", "host"):
                for metric in ("self", "model", "context", "compute"):
                    self.add_value(run_id, rep, "fit_breakdown_%s_mib" % metric, rows[kind][metric], "MiB",
                                   "%s:%s" % (kind, rows[kind]["name"]),
                                   "llama.cpp fit_memory_breakdown row, integer MiB as printed",
                                   path, "/stdout type=fit_memory_breakdown kind=%s %s" % (kind, metric),
                                   phase="initialized")
            self.exclude(path, "/stdout type=fit_memory_breakdown kind=device free,unaccounted",
                         "device-wide counters that include other processes; not attributable to this run")
            if "native_validation" in d:
                self.exclude(path, "/native_validation", "derived duplicate of stdout counters (self interval is a "
                             "rounding interval of the printed MiB value)")
        self.finish_run(run)
        # summary series of the published summary file
        live = [v["value"] for v in self.values if v["run_id"] == run_id and v["metric"] == "managed_device_live_bytes"
                and v["phase"] == "initialized"]
        published = [o["exact_admitted_live_buffer_bytes"] for o in summary["observations"]]
        stat = {"n": len(published), "min": min(published), "median": statistics.median(published), "max": max(published)}
        self.add_series(summary_path, run_id, "managed_device_live_bytes", "initialized", "device:CUDA0 managed buffers",
                        "bytes", stat, live, "/observations[*]/exact_admitted_live_buffer_bytes")
        if "native_device_row" in summary["observations"][0]:
            for metric in ("self", "model", "context", "compute"):
                vals = [o["native_device_row"][metric] for o in summary["observations"]]
                mine = [v["value"] for v in self.values if v["run_id"] == run_id
                        and v["metric"] == "fit_breakdown_%s_mib" % metric and v["scope"].startswith("device:")]
                self.add_series(summary_path, run_id, "fit_breakdown_%s_mib" % metric, "initialized", "device:CUDA0",
                                "MiB", {"n": len(vals), "min": min(vals), "median": statistics.median(vals),
                                        "max": max(vals)}, mine,
                                "/observations[*]/native_device_row/%s" % metric)
        for key in ("predicted_managed_device_bytes",):
            if key in summary:
                self.exclude(summary_path, "/" + key, "estimator prediction, not a measurement")

    # -- T2 contributor scenarios (RTX PRO 4000 Blackwell SFF) ------------------------------
    def t2_sff_scenarios(self, path, intake_path):
        src = self.research
        d = self.doc(src, path)
        intake = self.doc(src, intake_path)
        rep = intake["reported_observations"]
        if rep["path"] != path:
            raise ImportErrorStrict("intake review points at %s" % rep["path"])
        self.record_integrity(path, rep["sha256"], intake_path)
        card, eng = d["card"], d["engine"]
        for name, sc in sorted(d["scenarios"].items()):
            run_id = "t2-sff-" + name
            run = self.empty_run(run_id, src.origin(), rep["evidence_disposition"])
            run["verification"] = "unverified_contributor_report"
            devices = re.search(r"--dev ([\d,]+)", sc["knobs"])
            count = len(devices.group(1).split(",")) if devices else 1
            run["hardware"].update({"observed_name": card["name"], "device_count": count, "memory_kind": "dedicated",
                                    "installed_memory_bytes": None, "power_limit_w": card["board_power_w"]})
            run["notes"].append("card.vram_mib=%d per device is a reported total, not converted here" % card["vram_mib"])
            self.set_link(run["hardware"], "hardware", card["name"])
            run["model"].update({"observed_id": sc["model"], "format": "gguf", "quantization": sc["quant"]})
            self.set_link(run["model"], "model", sc["model"])
            run["engine"].update({"name": "llama.cpp", "backend": "cuda",
                                  "command": "%s %s %s" % (eng["binary"], eng["flags"], sc["knobs"])})
            self.set_link(run["engine"], "engine", "llama.cpp@unknown")
            ctx = re.search(r"--ctx-size (\d+)", sc["knobs"])
            run["settings"].update({"context_tokens": int(ctx.group(1)) if ctx else None, "parallel_sequences": 1,
                                    "kv_cache_type": "f16", "flash_attention": False,
                                    "offload": "--cpu-moe" in sc["knobs"],
                                    "basis": "engine.flags and scenario knobs strings; parallel_sequences=1 assumes "
                                             "one request (fixed completion prompt)"})
            run["workload"].update({"harness": "contributor script (unpublished)", "prompt_tokens": None,
                                    "output_tokens": None, "cache_state": None})
            run["notes"].append("workload as reported: " + eng["prompt"])
            run["system"]["driver"] = "NVIDIA " + card["driver"]
            run["repeats"].append(self.repeat_entry(path, 1, d["observed_utc"], None, d["status"]))
            obs = sc["observed"]
            base = "/scenarios/%s/observed/" % name
            spec = [("vram_loaded_mib", "vram_used_mib", "loaded", "MiB", "process:per-PID summed over used devices"),
                    ("vram_gen_mib", "vram_used_mib", "generation", "MiB", "process:per-PID summed over used devices"),
                    ("ttft_s", "time_to_first_token_s", "generation", "s", "request"),
                    ("itl_s", "inter_token_latency_s", "generation", "s", "request"),
                    ("tokens_per_second", "decode_tokens_per_second", "generation", "tokens/s", "request"),
                    ("load_s", "load_time_s", "loading", "s", "process"),
                    ("host_ram_delta_gb", "host_ram_delta_gb", "loaded", "GB", "host:RSS/page-cache delta")]
            for key, metric, phase, unit, scope in spec:
                if key in obs:
                    self.add_value(run_id, 1, metric, obs[key], unit, scope,
                                   "contributor-reported; nvidia-smi per-PID for memory" if "mib" in key
                                   else "contributor-reported", path, base + key, phase=phase)
            for dev, mib in sorted(obs.get("vram_per_gpu_mib", {}).items()):
                self.add_value(run_id, 1, "vram_used_mib", mib, "MiB", "process:per-PID device:%s" % dev,
                               "contributor-reported nvidia-smi --query-compute-apps", path,
                               base + "vram_per_gpu_mib/" + dev, phase="generation")
            for key in sorted(obs):
                if key.endswith("decimal_gb") or key in ("host_ram_note", "split_ratio", "vram_peak_per_device_mib"):
                    self.exclude(path, base + key, "unit conversion, note or restatement of another stored value")
            self.exclude(path, "/raw_per_pid_nvidia_smi/%s" % name,
                         "raw per-PID samples restate observed vram_*; kept in source only")
            self.finish_run(run)

    # -- T2 power summary ------------------------------------------------------------------------
    def t2_power(self, path):
        src = self.research
        d = self.doc(src, path)
        hw = link(self.links, "hardware", d["card"]["name"])["catalog_ref"]
        review = d["evidence_disposition"]
        idle = d["idle"]
        pw = idle["power_draw_w"]
        self.add_series(path, None, "board_power_draw_w", "low_activity", "device:%s %s" % (
            idle["device"]["index"], idle["device"]["pci_bus_id"]), "W",
            {"n": idle["samples"], "min": pw["min"], "mean": pw["mean"], "median": pw["median"], "max": pw["max"]},
            [], "/idle/power_draw_w",
            denominator={"samples_total": idle["samples"] + idle["excluded_rows"]["count"],
                         "samples_used": idle["samples"], "samples_excluded": idle["excluded_rows"]["count"],
                         "exclusion_rule": idle["excluded_rows"]["rule"]},
            review=review, verification="unverified_contributor_report", hardware_ref=hw)
        for name, s in sorted(d["load"]["series"].items()):
            self.add_series(path, None, "board_power_draw_w", "high_utilization", "device:%s %s %s" % (
                s["device"]["index"], s["device"]["pci_bus_id"], s["source_file"]), "W",
                {"n": s["samples_used"], "min": s["min_w"], "mean": s["mean_w"], "max": s["max_w"]}, [],
                "/load/series/%s" % name,
                denominator={"samples_total": s["samples_total"], "samples_used": s["samples_used"],
                             "samples_excluded": s["samples_excluded_below_80pct"],
                             "exclusion_rule": d["load"]["qualifying_rows_rule"]},
                review=review, verification="unverified_contributor_report", hardware_ref=hw)
        self.exclude(path, "/load/range_of_series_means_w", "range across series; derived, not pooled")
        self.findings.append("%s: power series have no pinned model, engine or workload (workload_pinned=false); "
                             "stored as summary_series only, not linked to any run" % path)

    # -- PR #533 Strix Halo ------------------------------------------------------------------------
    def import_pr533(self, path):
        src = self.pr533
        d = self.doc(src, path)
        # The record's sha256 map must agree with the PR's evidence manifests.
        for ev_id, digest in sorted(d["sha256"].items()):
            manifest = self.doc(src, "evidence/%s.json" % ev_id)
            if manifest["sha256"] != digest:
                raise ImportErrorStrict("%s: sha256 for %s differs from evidence manifest" % (path, ev_id))
        dev, bb = d["device"], d["batched_decode"]
        hw_key = "%s (%s)" % (dev["system"], dev["processor"])
        commit = re.search(r"commit ([0-9a-f]{7,40})", bb["engine"]).group(1)
        build_no = re.search(r"build number (\d+)", bb["engine"]).group(1)
        flags = bb["flags"]

        def flag(name):
            m = re.search(r"%s (\S+)" % re.escape(name), flags)
            return m.group(1) if m else None

        def base_run(run_id):
            run = self.empty_run(run_id, src.origin(), d["evidence_disposition"])
            run["verification"] = "unverified_contributor_report"
            run["hardware"].update({"observed_name": hw_key, "device_count": 1, "memory_kind": "unified",
                                    "installed_memory_bytes": None})
            run["notes"].append("installed memory '128 GB' is a contributor statement with no stated unit basis "
                                "(GB or GiB), so installed_memory_bytes is left null; GPU-addressable memory unknown")
            self.set_link(run["hardware"], "hardware", hw_key)
            return run

        sweep = [int(x) for x in flag("-npl").split(",")]
        model_rev = re.search(r"at ([0-9a-f]{40})", bb["model_source"]).group(1)
        for npl in sweep:
            run_id = "pr533-strix-bb-npl%d" % npl
            run = base_run(run_id)
            run["model"].update({"observed_id": bb["model"], "revision": model_rev, "format": "gguf",
                                 "quantization": "IQ3_S",
                                 "artifacts": []})
            run["notes"].append("shard hashes exist only in external evidence read after the run (%s)" % bb["hash_scope"])
            self.set_link(run["model"], "model", bb["model"])
            run["engine"].update({"name": "llama.cpp", "version": "build " + build_no, "commit": commit,
                                  "backend": "vulkan", "command": "llama-batched-bench " + flags})
            self.set_link(run["engine"], "engine", "llama.cpp@" + commit)
            run["settings"].update({"context_tokens": int(flag("-c")), "parallel_sequences": npl,
                                    "kv_cache_type": None, "flash_attention": flag("-fa") == "on",
                                    "speculative_decoding": False, "offload": False,
                                    "basis": "flags string; -kvu (unified KV buffer) set, KV types not stated"})
            run["workload"].update({"harness": "llama-batched-bench", "prompt_tokens": int(flag("-npp")),
                                    "output_tokens": int(flag("-ntg")), "cache_state": None})
            for rep_name, series in sorted(bb["repeats"].items()):
                rep = int(rep_name.split("-")[1])
                entry = self.repeat_entry_ext(path, rep, bb["started_utc"] if rep == 1 else None, src)
                run["repeats"].append(entry)
                self.add_value(run_id, rep, "decode_tokens_per_second", series[str(npl)], "tokens/s",
                               "aggregate over %d sequences" % npl, "contributor-parsed llama-batched-bench output",
                               path, "/batched_decode/repeats/%s/%d" % (rep_name, npl), phase="generation")
            self.finish_run(run)
        # invocation-level reading (one per repeat, spans the whole sweep)
        run_id = "pr533-strix-bb-sweep"
        run = base_run(run_id)
        run["model"].update({"observed_id": bb["model"], "revision": model_rev, "format": "gguf", "quantization": "IQ3_S"})
        self.set_link(run["model"], "model", bb["model"])
        run["engine"].update({"name": "llama.cpp", "version": "build " + build_no, "commit": commit, "backend": "vulkan",
                              "command": "llama-batched-bench " + flags})
        self.set_link(run["engine"], "engine", "llama.cpp@" + commit)
        run["settings"].update({"context_tokens": int(flag("-c")), "parallel_sequences": None,
                                "flash_attention": flag("-fa") == "on",
                                "basis": "whole -npl sweep %s in one invocation" % flag("-npl")})
        run["workload"].update({"harness": "llama-batched-bench", "prompt_tokens": int(flag("-npp")),
                                "output_tokens": int(flag("-ntg"))})
        for rep_name, gib in sorted(bb["lowest_mem_available_gib"].items()):
            rep = int(rep_name.split("-")[1])
            run["repeats"].append(self.repeat_entry_ext(path, rep, bb["started_utc"] if rep == 1 else None, src))
            self.add_value(run_id, rep, "lowest_mem_available_gib", gib, "GiB", "system:/proc/meminfo MemAvailable",
                           "runner log minimum over the invocation; counts page cache as available", path,
                           "/batched_decode/lowest_mem_available_gib/" + rep_name, phase="invocation")
        self.finish_run(run)
        # resident memory readings
        rm = d["resident_memory"]
        readings = rm["readings"]
        for i, r in enumerate(readings):
            m = re.match(r"(.+) loaded$", r["state"])
            if not m or r["state"] == "no model loaded":
                continue
            model = m.group(1)
            run_id = "pr533-strix-mem-" + re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")
            run = base_run(run_id)
            run["model"].update({"observed_id": model, "format": "gguf"})
            self.set_link(run["model"], "model", model)
            eng_commit = re.search(r"commit ([0-9a-f]{7,40})", rm["engine"]).group(1)
            run["engine"].update({"name": "llama.cpp", "version": "build " + re.search(r"build (\d+)", rm["engine"]).group(1),
                                  "commit": eng_commit, "backend": "vulkan"})
            run["notes"].append("engine build is a contributor statement, not in the capture")
            self.set_link(run["engine"], "engine", "llama.cpp@" + eng_commit)
            run["settings"]["basis"] = "context, slot and KV settings not recorded"
            run["workload"].update({"harness": "system counters after load", "cache_state": None})
            run["repeats"].append(self.repeat_entry_ext(path, 1, r["utc"], src))
            for key, metric, scope in (("gtt_used_gib", "gtt_used_gib", "system:amdgpu GTT"),
                                       ("mem_available_gib", "mem_available_gib", "system:/proc/meminfo MemAvailable")):
                self.add_value(run_id, 1, metric, r[key], "GiB", scope, rm["method"], path,
                               "/resident_memory/readings/%d/%s" % (i, key), phase="after_load")
                nxt = readings[i + 1] if i + 1 < len(readings) else None
                if nxt and nxt["state"] == model + " unloaded":
                    self.add_value(run_id, 1, metric, nxt[key], "GiB", scope, rm["method"], path,
                                   "/resident_memory/readings/%d/%s" % (i + 1, key), phase="after_unload")
            self.finish_run(run)
        for i, r in enumerate(readings):
            if r["state"] != "no model loaded" and (r["state"].endswith(" loaded") or r["state"].endswith(" unloaded")):
                continue
            self.exclude(path, "/resident_memory/readings/%d" % i,
                         "state %r has no identifiable model; kept in source only" % r["state"])

    def repeat_entry_ext(self, path, repeat, started, src):
        self.blob(src, path)
        return {"repeat": repeat, "source_path": path, "source_sha256": sha256(self.blobs[path]),
                "started_utc": started, "finished_utc": None, "status": "contributor_reported_execution",
                "integrity": {"status": "external_evidence_unfetched", "reference_path": "evidence/ (PR #533 manifests)"}}


# --------------------------------------------------------------------------- small parsers


def hw_free(d):
    return d["hardware"]["initial_driver_free_bytes"]


def events(stdout, name):
    out = []
    for line in stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            obj = json.loads(line)
            if obj.get("mr09_event") == name:
                out.append(obj)
    return out


def fit_rows(stdout):
    for line in stdout.splitlines():
        line = line.strip()
        if line.startswith("{") and '"fit_memory_breakdown"' in line:
            rows = json.loads(line)["data"]["rows"]
            return {r["kind"]: r for r in rows}
    raise ImportErrorStrict("no fit_memory_breakdown line")


def parse_csv(text):
    lines = text.strip().splitlines()
    return dict(zip([h.strip() for h in lines[0].split(",")], [v.strip() for v in lines[1].split(",")]))


def archive_tag(ledger):
    tags = {re.search(r"/download/([^/]+)/", a["source_url"]).group(1) for a in ledger["archives"]}
    if len(tags) != 1:
        raise ImportErrorStrict("runtime ledger mixes release tags %s" % tags)
    return tags.pop()


# --------------------------------------------------------------------------- orchestration


def build_all(research, pr533, links, pr533_paths, hardware=None):
    b = Builder(research, pr533, links)
    files = research.ls(MARKET) + research.ls(T2)
    pr_files = [p for p in pr533.ls(T2) if p not in files]
    inventory = []
    for origin, src, paths in (("main", research, files), ("pr533", pr533, pr_files)):
        for path in paths:
            data = b.blob(src, path) if origin == "main" else src.read(path)
            if origin == "pr533":
                b.blobs[path] = data
            record_class, role = classify(path)
            inventory.append({"source_path": path, "origin": src.origin(), "bytes": len(data), "sha256": sha256(data),
                              "record_class": record_class, "role": role, "consumed_by": []})

    b.mr09_transformers(MARKET + "mr09-results-summary.json")
    b.mr09_transformers(MARKET + "granite31-2026-10-18/mr09-results-summary.json")
    b.native_init(MARKET + "native-qualification-2026-10-18/", "qualification-summary.json",
                  "mr09-llamacpp-native-init", "init")
    b.native_init(MARKET + "local-comparison-2026-10-19/", "comparison-summary.json",
                  "mr09-llamacpp-H1", "H1")
    b.t2_sff_scenarios(T2 + "rtx-pro-4000-blackwell-sff-measurements-2026-10-18.json",
                       T2 + "blackwell-intake-review-2026-10-18.json")
    b.t2_power(T2 + "rtx-pro-4000-blackwell-sff-power-2026-10-19.json")
    for p in pr533_paths:
        b.import_pr533(p)

    consumed = {}
    for run in b.runs:
        for r in run["repeats"]:
            consumed.setdefault(r["source_path"], set()).add(run["run_id"])
    for s in b.series:
        consumed.setdefault(s["source_path"], set()).add(s["series_id"].split("#")[0])
    for row in inventory:
        row["consumed_by"] = sorted(consumed.get(row["source_path"], []))
        row["integrity"] = b.integrity.get(row["source_path"])
        if row["record_class"] in ("individual_run", "summary_series") and not row["consumed_by"]:
            b.findings.append("%s classified %s but not imported" % (row["source_path"], row["record_class"]))

    # Ledger coverage: execution ledgers vs. repeat files.
    for ledger in (MARKET + "mr09-bf16-execution-ledger.json", MARKET + "mr09-int4-execution-ledger.json"):
        rows = b.doc(research, ledger)
        listed = {(r["Cell"], r["Repetition"]) for r in rows}
        cache = rows[0]["Cache"]
        for run in b.runs:
            if run["run_id"].startswith("mr09-transformers-D") and run["settings"]["kv_cache_type"] == cache:
                cell = run["run_id"].rsplit("-", 1)[1]
                missing = [r["repeat"] for r in run["repeats"] if (cell, r["repeat"]) not in listed]
                if missing:
                    b.findings.append("%s does not list %s repeats %s although their run files exist "
                                      "(summary hashes match); ledger coverage gap, runs kept" % (ledger, cell, missing))

    unexecuted = []
    for path in files:
        if path.endswith(".json") and classify(path)[1] in ("capacity_preflight", "artifact_manifest_or_plan"):
            d = b.doc(research, path)
            if isinstance(d, dict):
                if d.get("status") == "unexecuted" or d.get("classification") == "selected_offline_design_not_executed":
                    cells = [c["id"] for c in d.get("cells", [])] if isinstance(d.get("cells"), list) else []
                    unexecuted.append({"source_path": path, "status": d.get("status") or d.get("classification"),
                                       "planned_cells": cells})

    catalog_check = check_catalog_refs(research, hardware, links)
    report = make_report(b, inventory, unexecuted, catalog_check)
    b.runs.sort(key=lambda r: r["run_id"])
    b.values.sort(key=lambda v: v["value_id"])
    b.series.sort(key=lambda s: s["series_id"])
    inventory.sort(key=lambda r: (r["origin"]["commit"], r["source_path"]))
    return {"inventory.json": inventory, "runs.json": b.runs, "values.json": b.values,
            "summary_series.json": b.series, "report.json": report}


def check_catalog_refs(research, hardware, links):
    """Every catalog_ref/candidate must exist in the pinned catalog it names."""
    out, seen = [], set()
    for kind, table in sorted(links.items()):
        if kind.startswith("_"):
            continue
        for key, entry in sorted(table.items()):
            refs = ([entry["catalog_ref"]] if entry.get("catalog_ref") else []) + entry.get("candidates", [])
            for ref in refs:
                if ref in seen:
                    continue
                seen.add(ref)
                repo, path = ref.split(":", 1)
                src = {"research": research, "hardware": hardware}.get(repo)
                if src is None:
                    out.append({"ref": ref, "status": "not_checked_root_missing"})
                    continue
                rec = None
                if not src.exists(path):
                    status = "missing"
                else:
                    try:
                        rec = src.json(path)
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        status = "malformed_json"
                    else:
                        ok = path.endswith(".json") and isinstance(rec, dict) and rec.get("id")
                        status = "present" if ok else "missing_id"
                out.append({"ref": ref, "status": status, "catalog_id": rec.get("id") if status == "present" else None,
                            "commit": src.commit})
    return out


def make_report(b, inventory, unexecuted, catalog_check):
    def count(rows, key):
        out = {}
        for r in rows:
            out[r[key]] = out.get(r[key], 0) + 1
        return dict(sorted(out.items()))

    links = {}
    for run in b.runs:
        for part in ("hardware", "model", "engine"):
            status = run[part]["link_status"]
            links.setdefault(part, {}).setdefault(status, 0)
            links[part][status] += 1
    metrics = {}
    for v in b.values:
        fam = ("speed" if v["unit"] in ("s", "tokens/s") else "power" if v["unit"] == "W" else "memory")
        metrics[fam] = metrics.get(fam, 0) + 1
    return {
        "denominator": {
            "files_in_scope": len(inventory),
            "files_by_origin": count([{"o": "pr533" if r["origin"]["pull_request"] else "main"} for r in inventory], "o"),
            "files_by_class": count(inventory, "record_class"),
            "files_by_role": count([dict(r, role=r["role"] or "unknown") for r in inventory], "role"),
            "run_files_imported": sum(1 for r in inventory if r["record_class"] == "individual_run" and r["consumed_by"]),
            "summary_files_imported": sum(1 for r in inventory if r["record_class"] == "summary_series" and r["consumed_by"]),
            "source_documents_not_imported_as_values": sum(1 for r in inventory if r["record_class"] == "source_document"),
            "unknown_files": [r["source_path"] for r in inventory if r["record_class"] == "unknown"],
        },
        "runs": {"count": len(b.runs), "by_verification": count(b.runs, "verification"),
                 "repeats": sum(len(r["repeats"]) for r in b.runs),
                 "runs_with_speed_values": sorted({v["run_id"] for v in b.values if v["unit"] in ("tokens/s",)
                                                   or v["metric"] in ("time_to_first_token_s", "elapsed_seconds")}),
                 "catalog_link_status": links},
        "values": {"count": len(b.values), "by_family": dict(sorted(metrics.items()))},
        "summary_series": {"count": len(b.series), "by_reconciliation": count(
            [{"s": s["reconciliation"]["status"]} for s in b.series], "s"),
            "by_verification": count(b.series, "verification")},
        "exclusions": {"count": len(b.exclusions), "by_reason": count(b.exclusions, "reason"), "rows": b.exclusions},
        "unexecuted_plans": unexecuted,
        "catalog_ref_check": catalog_check,
        "findings": b.findings,
    }


def dump(obj):
    return json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=False) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--research-root", required=True)
    ap.add_argument("--hardware-root", default=None)
    ap.add_argument("--check", action="store_true", help="fail if committed data differ from a fresh import")
    ap.add_argument("--out", default=DATA)
    args = ap.parse_args(argv)
    with open(os.path.join(MEAS, "sources.json"), encoding="utf-8") as fh:
        pins = json.load(fh)
    rp, pr, hp = pins["research"], pins["research_pr_533"], pins["hardware_pr_2"]
    research = GitSource(args.research_root, rp["commit"], rp["repository"])
    pr533 = GitSource(args.research_root, pr["head"], rp["repository"], pr["url"])
    hardware = GitSource(args.hardware_root, hp["head"], hp["repository"], hp["url"]) if args.hardware_root else None
    outputs = build_all(research, pr533, load_links(), pr["measurement_records"], hardware)
    status = 0
    os.makedirs(args.out, exist_ok=True)
    for name, obj in outputs.items():
        target = os.path.join(args.out, name)
        text = dump(obj)
        if args.check:
            try:
                with open(target, encoding="utf-8") as fh:
                    same = fh.read() == text
            except FileNotFoundError:
                same = False
            if not same:
                print("stale: " + target, file=sys.stderr)
                status = 1
        else:
            with open(target, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
    rep = outputs["report.json"]
    print(json.dumps({"files": rep["denominator"]["files_in_scope"], "runs": rep["runs"]["count"],
                      "repeats": rep["runs"]["repeats"], "values": rep["values"]["count"],
                      "series": rep["summary_series"]["count"], "unknown": len(rep["denominator"]["unknown_files"]),
                      "findings": len(rep["findings"])}))
    return status


if __name__ == "__main__":
    sys.exit(main())
