"""Source of truth for the converted compatibility rules.

``generate.py`` turns this module into ``rulesets/*.ruleset.json`` (frozen v1
Ruleset documents) and ``coverage.json`` (the prose-to-rule map). Edit here,
then regenerate; the tests fail on drift.

Conventions
-----------
* Rule IDs reuse the prose IDs, lower-cased (``CTX-01`` -> ``ctx-01.*``). The
  T2 three-clause IDs (``compute-01.constraint`` ...) and hosting IDs are
  used verbatim.
* Severity is fixed per rule, exactly as the prose states.
* ``on_unknown`` is taken from the prose; where the prose is silent the
  value is ``review`` and the rule is listed under ``decisions`` in
  coverage.json (a #40 decision, not invented policy).
* ``reach`` lists the outcomes the frozen evaluator can produce for the rule
  from schema-valid v1 inputs. The tests check every listed outcome is
  observed in a scenario and no unlisted outcome ever is.
"""

from dsl import (TRUE, all_, any_, build, cat, contains, eq, exists, gt,
                 implies, intersects, isin, known_bool, known_number, lit,
                 lte, member, metric, ne, needs, not_, sel, selected)

PASS, FAIL, UNKNOWN, SKIPPED = "pass", "fail", "unknown", "skipped"
ALL_OUTCOMES = (PASS, FAIL, UNKNOWN, SKIPPED)

# Catalog records whose context budget is documented as one shared window
# (context-window.md route table: GPT-5.4 "combined 1,050,000" CW01/CW02;
# Claude Sonnet 5.5 "Input shares the window" CW03/CW04).
SHARED_WINDOW_MODELS = ["cat.model.gpt54_openai", "cat.model.sonnet55_anthropic"]
# CW04: "1M long context uses standard pricing" for Sonnet 5.5 -> proven flat.
FLAT_PRICE_MODELS = ["cat.model.sonnet55_anthropic"]
# CW01: GPT-5.4 ">272,000 input" full-session multiplier.
THRESHOLD_PRICE_MODELS = ["cat.model.gpt54_openai"]

TOTAL = metric("context.total_requested_tokens")

# Shared T2 component applicability (compute-capacity.md "Shared
# applicability"): a user-visible local allocation makes the local checks
# applicable; an API-only model (no "weights" access mode) with no
# allocation is provider-operated and skipped; anything else is unknown
# because v1 has no per-component operator/capacity object.
LOCAL = all_(
    selected("model"),
    any_(
        any_(selected("accelerator"), selected("compute_profile")),
        all_(contains(cat("model", "/spec/access_modes"), lit("weights")),
             needs("deploy.component-operator")),
    ),
)
LOCAL_ENGINE = all_(LOCAL, selected("inference_engine"))

PEAK = metric("inference.estimated_peak_per_device_vram_gb")
MIN_DEVICE = metric("compute.min_selected_device_vram_gb")

# Engine record whose loader-format list the prose marks complete:
# engine-compatibility.md ENGINE-01, E13 "a complete GGUF-only direct-loader
# format list for llama.cpp v0.7.0". All other lists stay unmarked.
COMPLETE_FORMAT_ENGINE = all_(eq(cat("inference_engine", "/id"), lit("inference-llama-cpp")),
                              eq(cat("inference_engine", "/version"), lit("v0.7.0")))

VECTOR_PATH = all_(
    selected("embedding_model"), selected("vector_database"),
    implies(selected("rag_pipeline"),
            isin(cat("rag_pipeline", "/spec/retrieval_mode"), lit(["dense", "hybrid"]))),
)
RAG = selected("rag_pipeline")


def rule(rid, prose_id, severity, on_unknown, applies, assertion, message,
         remediation, kinds, reach, on_unknown_stated=True):
    return dict(id=rid, prose_id=prose_id, severity=severity,
                on_unknown=on_unknown, on_unknown_stated=on_unknown_stated,
                applies_when=applies, assert_=assertion, message=message,
                remediation=remediation, affected_kinds=kinds,
                reach=sorted(reach))


def clauses(prefix, prose_id, scope, constraint, evidence, kinds, reach_c,
            reach_e, reach_a, message, remediation, evidence_msg):
    """The T2 constraint / evidence / applicability split (fixed severities)."""
    return [
        rule(f"{prefix}.constraint" if not prefix.startswith("t2-") else prefix,
             prose_id, "error", "review", scope, constraint, message,
             remediation, kinds, reach_c),
        rule(f"{prefix}.evidence" if not prefix.startswith("t2-") else f"{prefix}-evidence",
             prose_id, "warning", "review", scope, evidence, evidence_msg,
             "Record eligible, version-scoped claim-level evidence for the selected tuple.",
             kinds, reach_e),
        rule(f"{prefix}.applicability" if not prefix.startswith("t2-") else f"{prefix}-applicability",
             prose_id, "info", "defer", scope, TRUE,
             f"{prose_id} applicability could not be established for this component.",
             "Record whether the component is customer-operated (in scope) or provider-operated (skipped).",
             kinds, reach_a),
    ]


# ---------------------------------------------------------------- T1 context
CONTEXT_FIT = [
    rule("ctx-01.shared-window", "CTX-01", "error", "review",
         all_(selected("model"), selected("context_policy"),
              any_(isin(cat("model", "/id"), lit(SHARED_WINDOW_MODELS)),
                   needs("ctx.budget-semantics"))),
         lte(TOTAL, cat("model", "/spec/context_window_tokens")),
         "Requested input plus reserved output exceeds, or cannot be checked against, the route's shared context window.",
         "Reduce input or output reservation, or select another evidenced route; do not truncate silently.",
         ["model", "context_policy"], ALL_OUTCOMES, on_unknown_stated=False),
    rule("ctx-01.output-cap", "CTX-01", "error", "review",
         all_(selected("model"), selected("context_policy")),
         lte(sel("context_policy", "/settings/reserved_output_tokens"),
             cat("model", "/spec/max_output_tokens")),
         "Reserved output exceeds, or cannot be checked against, the model's output cap.",
         "Lower reserved_output_tokens to the evidenced output cap or select another route.",
         ["model", "context_policy"], ALL_OUTCOMES, on_unknown_stated=False),
    rule("ctx-01.policy-ceiling", "CTX-01", "error", "review",
         all_(selected("context_policy"), exists(cat("context_policy", "/spec/max_allowed_tokens"))),
         lte(TOTAL, cat("context_policy", "/spec/max_allowed_tokens")),
         "Requested input plus reserved output exceeds the selected context policy ceiling (proposed P+O semantics, pending #40).",
         "Reduce the request or choose a context policy with a sufficient evidenced ceiling.",
         ["context_policy"], [PASS, FAIL, SKIPPED], on_unknown_stated=False),
    rule("ctx-01.separate-budget", "CTX-01", "error", "review",
         all_(selected("model"), selected("context_policy"),
              not_(isin(cat("model", "/id"), lit(SHARED_WINDOW_MODELS)))),
         needs("ctx.separate-input-limit"),
         "Route budget semantics are not evidenced as a shared window; the independent input limit cannot be checked in v1.",
         "Evidence the route's budget semantics and input cap through a reviewed contract version.",
         ["model", "context_policy"], [UNKNOWN, SKIPPED], on_unknown_stated=False),
    rule("ctx-02.native-runtime-limit", "CTX-02", "error", "review",
         all_(selected("model"), selected("context_policy"), selected("inference_engine")),
         all_(lte(TOTAL, cat("model", "/spec/context_window_tokens")),
              needs("ctx.native-runtime-limit")),
         "Self-hosted context request exceeds the model's advertised window, or its native/runtime limit is not evidenced.",
         "Provide the pinned runtime configuration (native vs extended limit) or reduce the budget; never enable YaRN silently.",
         ["model", "context_policy", "inference_engine"], [FAIL, UNKNOWN, SKIPPED]),
]

CONTEXT_WARNINGS = [
    rule("ctx-03.strategy-support", "CTX-03", "warning", "review",
         exists(sel("context_policy", "/settings/truncation_strategy")),
         member(sel("context_policy", "/settings/truncation_strategy"),
                cat("context_policy", "/spec/supported_truncation")),
         "Selected truncation strategy is not evidenced as supported by the context policy.",
         "Choose an evidenced strategy or record complete strategy-support evidence.",
         ["context_policy"], [PASS, UNKNOWN, SKIPPED], on_unknown_stated=False),
    rule("ctx-03.recount", "CTX-03", "warning", "review",
         all_(exists(sel("context_policy", "/settings/truncation_strategy")),
              ne(sel("context_policy", "/settings/truncation_strategy"), lit("reject"))),
         needs("ctx.recount-provenance"),
         "A transforming context strategy needs a recount of its actual output before fit and cost are reused.",
         "Recount the transformed request with the generation tokenizer and re-evaluate CTX-01.",
         ["context_policy", "model"], [UNKNOWN, SKIPPED], on_unknown_stated=False),
    rule("ctx-04.price-classification", "CTX-04", "warning", "review",
         all_(selected("model"),
              not_(isin(cat("model", "/id"), lit(FLAT_PRICE_MODELS))),
              any_(isin(cat("model", "/id"), lit(THRESHOLD_PRICE_MODELS)),
                   needs("price.rate-condition"))),
         needs("price.rate-condition"),
         "Context-dependent price tier cannot be classified from v1 Pricebook data.",
         "State comparator, meter, scope and tier; present conditional scenarios and budget on the higher tier.",
         ["model", "context_policy", "cost_policy"], [UNKNOWN, SKIPPED], on_unknown_stated=False),
]

MODEL_OFFERING = [
    rule("t1-o1", "T1-O1", "error", "review",
         all_(selected("model"), selected("model_provider")),
         eq(cat("model", "/spec/provider_ref"), sel("model_provider", "/catalog_item_id")),
         "The model record does not resolve to the selected serving/source provider.",
         "Select the provider-specific release; keep publisher identity separate from the serving route.",
         ["model", "model_provider"], ALL_OUTCOMES, on_unknown_stated=False),
    rule("t1-o2", "T1-O2", "error", "review",
         all_(selected("model"),
              any_(selected("fine_tuned_model"), selected("training_framework"))),
         all_(ne(cat("model", "/spec/supports_fine_tuning"), lit(False)),
              ne(cat("model_provider", "/spec/supports_fine_tuning"), lit(False)),
              eq(cat("model", "/spec/supports_fine_tuning"), lit(True)),
              eq(cat("model_provider", "/spec/supports_fine_tuning"), lit(True))),
         "Fine-tuning is selected but the model or provider explicitly does not support it, or support is not recorded.",
         "Choose an offering that supports fine-tuning or obtain scoped capability evidence; a licence answer cannot override this.",
         ["model", "model_provider", "fine_tuned_model", "training_framework"],
         ALL_OUTCOMES, on_unknown_stated=False),
]

# ---------------------------------------------------------------- T2 compute
COMPUTE_01_SCOPE = LOCAL
COMPUTE_02_SCOPE = LOCAL_ENGINE
COMPUTE_03_SCOPE = all_(LOCAL, needs("kv.attention-architecture"))
COMPUTE_04_SCOPE = all_(LOCAL, any_(
    gt(sel("accelerator", "/settings/device_count"), lit(1)),
    gt(sel("compute_profile", "/settings/instances"), lit(1)),
    gt(cat("compute_profile", "/spec/accelerator_count"), lit(1))))

COMPUTE = (
    clauses("compute-01", "COMPUTE-01", COMPUTE_01_SCOPE,
            all_(implies(exists(cat("model", "/spec/min_weights_vram_gb")),
                         lte(cat("model", "/spec/min_weights_vram_gb"),
                             metric("compute.total_selected_vram_gb"))),
                 lte(PEAK, MIN_DEVICE)),
            known_number(PEAK),
            ["model", "accelerator", "context_policy", "inference_engine", "compute_profile"],
            ALL_OUTCOMES, [PASS, UNKNOWN, SKIPPED], [PASS, UNKNOWN, SKIPPED],
            "Per-device memory does not fit, or no eligible ResourceEstimate decides fit (screen, not measured OOM).",
            "Reduce context/concurrency, choose a larger allocation or supported quantization, or supply an eligible estimate.",
            "No ResourceEstimate meeting the build's min_resource_confidence covers this per-device peak.")
    + clauses("compute-02", "COMPUTE-02", COMPUTE_02_SCOPE,
              needs("support.joint-tuple"), needs("support.joint-tuple"),
              ["model", "accelerator", "inference_engine"],
              [UNKNOWN, SKIPPED], [UNKNOWN, SKIPPED], [PASS, UNKNOWN, SKIPPED],
              "Joint model/engine/backend/precision support for the exact tuple is not evidenced.",
              "Choose a documented artifact/engine/backend tuple or obtain reproducible scoped evidence.",
              "No eligible versioned joint-support evidence for the selected tuple.")
    + clauses("compute-03", "COMPUTE-03", COMPUTE_03_SCOPE,
              needs("kv.geometry"), needs("kv.geometry"),
              ["model", "context_policy", "workload", "inference_engine", "accelerator"],
              [UNKNOWN, SKIPPED], [UNKNOWN, SKIPPED], [UNKNOWN, SKIPPED],
              "KV-cache demand cannot be derived: cache geometry, dtype and admission are not v1 operands.",
              "Provide pinned cache geometry, cache dtype/layout and admission limit, then re-estimate.",
              "No eligible cache-geometry evidence for the selected artifact/runtime.")
    + clauses("compute-04", "COMPUTE-04", COMPUTE_04_SCOPE,
              all_(implies(all_(selected("accelerator"), selected("compute_profile")),
                           eq(cat("compute_profile", "/spec/accelerator_ref"),
                              sel("accelerator", "/catalog_item_id"))),
                   implies(eq(sel("compute_profile", "/settings/instances"), lit(1)),
                           eq(sel("accelerator", "/settings/device_count"),
                              cat("compute_profile", "/spec/accelerator_count"))),
                   implies(gt(sel("compute_profile", "/settings/instances"), lit(1)),
                           needs("inventory.replica-arithmetic")),
                   lte(PEAK, MIN_DEVICE)),
              known_number(PEAK),
              ["accelerator", "compute_profile", "inference_engine", "model"],
              ALL_OUTCOMES, [PASS, UNKNOWN, SKIPPED], [PASS, UNKNOWN, SKIPPED],
              "Provisioned device inventory does not match the selected plan, or per-rank fit is undecided.",
              "Reconcile device_count with the profile's accelerator_count per instance and supply a per-rank estimate.",
              "No eligible per-rank ResourceEstimate for the multi-device plan.")
)

# ----------------------------------------------------------------- T2 engine
ENGINE = (
    clauses("engine-01", "ENGINE-01", LOCAL_ENGINE,
            all_(any_(intersects(cat("model", "/spec/model_formats"),
                                 cat("inference_engine", "/spec/model_formats")),
                      not_(COMPLETE_FORMAT_ENGINE)),
                 needs("engine.loader-architecture")),
            needs("engine.loader-architecture"),
            ["model", "inference_engine", "fine_tuned_model"],
            [FAIL, UNKNOWN, SKIPPED], [UNKNOWN, SKIPPED], [PASS, UNKNOWN, SKIPPED],
            "The engine release has no evidenced loader/architecture path for the selected artifact.",
            "Choose an evidenced loader/plugin, or convert and validate the artifact with immutable lineage.",
            "No eligible release-scoped loader/architecture evidence.")
    + clauses("engine-03", "ENGINE-03",
              all_(LOCAL_ENGINE, selected("fine_tuned_model"),
                   eq(cat("fine_tuned_model", "/spec/adapter_only"), lit(True))),
              all_(eq(cat("fine_tuned_model", "/spec/base_model_ref"), sel("model", "/catalog_item_id")),
                   needs("adapter.lineage-loading")),
              needs("adapter.lineage-loading"),
              ["fine_tuned_model", "model", "inference_engine"],
              [FAIL, UNKNOWN, SKIPPED], [UNKNOWN, SKIPPED], [PASS, UNKNOWN, SKIPPED],
              "Unmerged adapter does not bind to the selected base, or engine adapter loading is not evidenced.",
              "Pin the adapter to the selected immutable base/tokenizer and evidence the engine's loading mode.",
              "No eligible adapter lineage / engine loading evidence.")
    + clauses("engine-04", "ENGINE-04",
              all_(LOCAL_ENGINE, any_(selected("tool"), selected("mcp_server"),
                                      needs("consumer.request-contract"))),
              all_(implies(any_(selected("tool"), selected("mcp_server")),
                           ne(cat("inference_engine", "/spec/supports_tool_calling"), lit(False))),
                   needs("consumer.request-contract")),
              needs("consumer.request-contract"),
              ["inference_engine", "tool", "mcp_server", "agent_framework", "rag_pipeline"],
              [FAIL, UNKNOWN, SKIPPED], [UNKNOWN, SKIPPED], [PASS, UNKNOWN, SKIPPED],
              "Required API feature/request contract is unsupported or not evidenced for the engine release.",
              "Use a release-supported request contract or obtain consumer acceptance evidence.",
              "No eligible request-contract evidence for the selected release.")
)

# ---------------------------------------------------------------- T2 hosting
PRIVATE_SCOPE = all_(selected("hosting_platform"),
                     any_(eq(sel("hosting_platform", "/settings/network_isolation"), lit("private")),
                          needs("workload.network-requirement")))
MOUNT_SCOPE = all_(selected("storage"), selected("compute_profile"), needs("storage.mount-relation"))
OFFERING_SCOPE = all_(selected("hosting_platform"),
                      any_(exists(sel("hosting_platform", "/settings/region")),
                           selected("compute_profile"), needs("offering.scope")))
HOST_REGIONS = cat("hosting_platform", "/spec/regions")
OFFERING_PRESENCE = all_(
    implies(exists(sel("hosting_platform", "/settings/region")),
            member(sel("hosting_platform", "/settings/region"), HOST_REGIONS)),
    implies(selected("compute_profile"), member(cat("compute_profile", "/spec/region"), HOST_REGIONS)),
)

HOSTING = (
    clauses("t2-hosting-private-networking", "t2-hosting-private-networking", PRIVATE_SCOPE,
            eq(cat("hosting_platform", "/spec/supports_private_networking"), lit(True)),
            known_bool(cat("hosting_platform", "/spec/supports_private_networking")),
            ["hosting_platform", "workload", "deployment_mode"],
            ALL_OUTCOMES, [PASS, UNKNOWN, SKIPPED], [PASS, UNKNOWN, SKIPPED],
            "Private networking is requested but the host does not document, or explicitly lacks, private-network capability.",
            "Choose an evidenced private-capable host or obtain a deployment/network review.",
            "The host record carries no explicit private-networking capability value.")
    + clauses("t2-hosting-mounted-storage-locality", "t2-hosting-mounted-storage-locality", MOUNT_SCOPE,
              all_(implies(eq(cat("storage", "/spec/hosting_ref"), cat("compute_profile", "/spec/hosting_ref")),
                           eq(cat("storage", "/spec/region"), cat("compute_profile", "/spec/region"))),
                   implies(ne(cat("storage", "/spec/hosting_ref"), cat("compute_profile", "/spec/hosting_ref")),
                           needs("location.provider-mapping"))),
              needs("storage.mount-relation"),
              ["storage", "compute_profile", "hosting_platform"],
              [UNKNOWN, SKIPPED], [UNKNOWN, SKIPPED], [UNKNOWN, SKIPPED],
              "A directly mounted volume and its compute placement are not evidenced as co-located.",
              "Co-locate compute and storage, use an evidenced attachment strategy, or choose separate storage.",
              "Mount-versus-fetch relation and placement are not evidenced.")
    + clauses("t2-hosting-offering-membership", "t2-hosting-offering-membership", OFFERING_SCOPE,
              all_(OFFERING_PRESENCE,
                   implies(selected("compute_profile"),
                           eq(cat("compute_profile", "/spec/hosting_ref"), sel("hosting_platform", "/catalog_item_id"))),
                   implies(all_(selected("compute_profile"), selected("accelerator")),
                           eq(cat("compute_profile", "/spec/accelerator_ref"), sel("accelerator", "/catalog_item_id")))),
              OFFERING_PRESENCE,
              ["hosting_platform", "compute_profile", "accelerator"],
              ALL_OUTCOMES, [PASS, UNKNOWN, SKIPPED], [PASS, UNKNOWN, SKIPPED],
              "The requested region/device offering is not evidenced for the selected host (presence only; not quota or stock).",
              "Obtain current scoped offer evidence or select an evidenced host/region/profile.",
              "Offering presence for the requested location is not in the host's (unmarked) region list.")
)

# ---------------------------------------------------------------- T3
EMBEDDING = [
    rule("emb-01", "EMB-01", "error", "review", VECTOR_PATH,
         all_(implies(exists(sel("embedding_model", "/settings/output_dimensions")),
                      eq(sel("embedding_model", "/settings/output_dimensions"),
                         sel("vector_database", "/settings/index_dimension"))),
              implies(not_(exists(sel("embedding_model", "/settings/output_dimensions"))),
                      needs("emb.selected-width"))),
         "Selected embedding width and index field width differ, or the selected width is not recorded.",
         "Select equal supported widths and re-encode the population if needed; check VDB-01 capacity separately.",
         ["embedding_model", "vector_database", "rag_pipeline", "memory_store"], ALL_OUTCOMES),
    rule("emb-02", "EMB-02", "error", "review", VECTOR_PATH, needs("emb.generation-pair"),
         "Query profile and the index generation's document profile are not evidenced as a compatible pair.",
         "Bind the query profile to the generation that produced the index, or rebuild under a migration plan.",
         ["embedding_model", "vector_database", "knowledge_base", "rag_pipeline", "memory_store"],
         [UNKNOWN, SKIPPED]),
    rule("emb-03", "EMB-03", "error", "review", VECTOR_PATH, needs("emb.scoring-contract"),
         "Index operator, normalization and ordering are not evidenced against the encoder's scoring contract.",
         "Record the actual operator, normalization location and ordering; use an evidenced equivalent.",
         ["embedding_model", "vector_database"], [UNKNOWN, SKIPPED]),
    rule("emb-04", "EMB-04", "error", "review", selected("embedding_model"), needs("emb.input-accounting"),
         "Embedding input accounting (tokenizer, prefixes, limits, content policy) is not evidenced.",
         "Count with the embedding tokenizer, re-chunk or obtain an explicit lossy-policy decision.",
         ["embedding_model", "knowledge_base"], [UNKNOWN, SKIPPED]),
]

RETRIEVAL = [
    rule("rag-01", "RAG-01", "error", "block", all_(RAG, selected("context_policy")),
         all_(lte(sel("knowledge_base", "/settings/chunk_size_tokens"),
                  sel("context_policy", "/settings/requested_context_tokens")),
              lte(sel("rag_pipeline", "/settings/max_chunks"),
                  sel("context_policy", "/settings/requested_context_tokens")),
              needs("rag.payload-bound")),
         "Retrieved upper bound (max_chunks x chunk size + overhead) exceeds, or cannot be checked against, the input allowance.",
         "Lower max_chunks or chunk size, or raise the allowance after CTX-01 passes; never truncate silently.",
         ["rag_pipeline", "knowledge_base", "context_policy"], [FAIL, UNKNOWN, SKIPPED]),
    rule("rag-02", "RAG-02", "error", "block",
         all_(RAG, any_(eq(cat("knowledge_base", "/spec/supports_acl"), lit(True)),
                        isin(build("/objectives/data_classification"), lit(["restricted", "confidential"])))),
         all_(eq(sel("knowledge_base", "/settings/acl_enforced"), lit(True)),
              needs("rag.authorization-binding")),
         "Caller authorization is not enforced, or not evidenced, before model/tool exposure.",
         "Bind the authenticated caller, enforce mandatory scope before reranking/model/tool exposure, and test revocation.",
         ["rag_pipeline", "knowledge_base", "workload", "guardrail"], [FAIL, UNKNOWN, SKIPPED]),
    rule("rag-03", "RAG-03", "warning", "review",
         all_(RAG, eq(sel("rag_pipeline", "/settings/rerank_enabled"), lit(True))),
         all_(ne(cat("rag_pipeline", "/spec/supports_rerank"), lit(False)), needs("rag.reranker-limits")),
         "Reranking is enabled but unsupported, or the reranker identity/limits are not evidenced.",
         "Identify the reranker and its joint input limit; rechunk or obtain an explicit content-loss decision.",
         ["rag_pipeline", "model"], [FAIL, UNKNOWN, SKIPPED]),
    rule("rag-04", "RAG-04", "warning", "review",
         all_(RAG, eq(cat("rag_pipeline", "/spec/retrieval_mode"), lit("hybrid"))),
         all_(ne(cat("vector_database", "/spec/supports_hybrid_search"), lit(False)), needs("rag.hybrid-operation")),
         "Hybrid retrieval is requested but the backend explicitly lacks it, or the exact operation is not evidenced.",
         "Pin the operation/store and resolve conflicting evidence, or select a qualified plan.",
         ["rag_pipeline", "vector_database"], [FAIL, UNKNOWN, SKIPPED]),
    rule("rag-05", "RAG-05", "warning", "review",
         all_(RAG, isin(cat("rag_pipeline", "/spec/retrieval_mode"), lit(["dense", "hybrid"])),
              needs("rag.filtered-search-method")),
         needs("rag.filtered-search-method"),
         "Filtered approximate search may return fewer than k results; mitigation is not evidenced.",
         "Configure an applicable prefilter, iterative scan or partitioned plan and measure shortfall under #36.",
         ["rag_pipeline", "vector_database", "knowledge_base"], [UNKNOWN, SKIPPED]),
    rule("rag-06", "RAG-06", "warning", "review",
         all_(RAG, needs("rag.citation-requirement")), needs("rag.citation-requirement"),
         "Citation requirement and request-composition support are not v1 operands.",
         "Select a qualified model/route/input/output composition and preserve source revision identities.",
         ["rag_pipeline", "model", "workload"], [UNKNOWN, SKIPPED]),
]

# ------------------------------------------------------------ prose -> rules
R = "research/"
FILES = [
    dict(key="t1-context-fit", prose=R + "T1-model-selection/rules/context-fit.md",
         title="T1 context fit and route constraints (research #7)", rules=CONTEXT_FIT,
         prose_rules=[
             dict(prose_id="CTX-01", heading="CTX-01: request fits the selected route", disposition="partial",
                  rule_ids=["ctx-01.shared-window", "ctx-01.output-cap", "ctx-01.policy-ceiling", "ctx-01.separate-budget"],
                  notes="Shared-window sum, output cap and the proposed policy ceiling are decided from v1 operands. "
                        "Separate-budget input caps, route overrides (CW09 vs CW10) and bounded estimates [Plo,Phi] with the "
                        "'may not fit' flag need operands v1 lacks; those branches return unknown, never pass."),
             dict(prose_id="CTX-02", heading="CTX-02: long-context runtime configuration is evidenced", disposition="partial",
                  rule_ids=["ctx-02.native-runtime-limit"],
                  notes="A request above the advertised window fails (the native limit can only be lower). Native vs "
                        "extended limit and runtime ceilings are not v1 operands, so a pass is not reachable."),
             dict(prose_id="CD-11", heading="Executable synthetic cases (CD-11)", disposition="non_rule_section", rule_ids=[],
                  notes="Describes research test prototypes for CTX-01/CTX-02; no additional rule."),
         ]),
    dict(key="t1-context-warnings", prose=R + "T1-model-selection/rules/context-warnings.md",
         title="T1 context transformation and price warnings (research #7)", rules=CONTEXT_WARNINGS,
         prose_rules=[
             dict(prose_id="CTX-03", heading="CTX-03: selected transformations are supported and recounted", disposition="partial",
                  rule_ids=["ctx-03.strategy-support", "ctx-03.recount"],
                  notes="Strategy membership passes when listed; omission stays unknown because v1 cannot mark a supported "
                        "list complete. Recount after transformation needs provenance operands."),
             dict(prose_id="CTX-04", heading="CTX-04: context-dependent price classification is complete", disposition="applicability_only",
                  rule_ids=["ctx-04.price-classification"],
                  notes="Proven flat-rate route (Sonnet 5.5, CW04) skips; GPT-5.4 threshold route (CW01) and unknown routes "
                        "return unknown until rate-condition operands exist."),
             dict(prose_id="W-R10", heading="CTX-03: selected transformations are supported and recounted", disposition="referenced_external",
                  rule_ids=[], owner="research/T0-configuration/workload-use-case.md",
                  notes="Quality-target check is owned by #81's W-R10, outside the eight files; not duplicated here."),
         ]),
    dict(key="t1-model-offering", prose=R + "T1-model-selection/rules/model-offering.md",
         title="T1 model and offering rules (research #5/#6)", rules=MODEL_OFFERING,
         prose_rules=[
             dict(prose_id="T1-O1", heading="T1-O1: route and model identity", disposition="encoded",
                  rule_ids=["t1-o1"],
                  notes="v1 provider_ref comparison. Route-specific endpoint/alias/region keys (#81, CD-6/CD-7) and the "
                        "build-link 'provided_by' relation are not addressable by the v1 DSL (links are positional)."),
             dict(prose_id="T1-JOINT", heading="Joint-support family: T1 inputs to COMPUTE-02 / ENGINE-02 / D-R3",
                  disposition="retired_into", rule_ids=[], covered_by=["compute-02.constraint", "compute-02.evidence", "compute-02.applicability"],
                  notes="The prose forbids a duplicate T1 rule ID; covered by the joint-support family."),
             dict(prose_id="T1-MEMORY", heading="Memory-fit family: T1 inputs to COMPUTE-01 / W-R6",
                  disposition="retired_into", rule_ids=[], covered_by=["compute-01.constraint", "compute-01.evidence", "compute-01.applicability"],
                  notes="The prose forbids a duplicate T1 rule ID; covered by COMPUTE-01."),
             dict(prose_id="T1-O2", heading="T1-O2 narrowed: offering fine-tuning capability", disposition="encoded",
                  rule_ids=["t1-o2"], notes="Capability operands exist in v1, as the prose states."),
             dict(prose_id="D-R2a/D-R2b", heading="License conditions: T1 inputs to D-R2a / D-R2b", disposition="referenced_external",
                  rule_ids=[], owner="research/T0-configuration/deployment-mode.md",
                  notes="Owned by #81; license_conditions/licence_answers are explicitly 'not v1 fields'. Not duplicated."),
         ]),
    dict(key="t2-compute-capacity", prose=R + "T2-infrastructure/rules/compute-capacity.md",
         title="T2 GPU / compute compatibility (research #10)", rules=COMPUTE,
         prose_rules=[
             dict(prose_id="COMPUTE-05", heading="Shared applicability (formerly COMPUTE-05)", disposition="retired_into",
                  rule_ids=[], covered_by=["compute-01.applicability", "compute-02.applicability", "compute-03.applicability", "compute-04.applicability"],
                  notes="Retired by the prose; encoded as the shared LOCAL scope used by every COMPUTE/ENGINE clause."),
             dict(prose_id="COMPUTE-01", heading="COMPUTE-01: per-device memory feasibility", disposition="encoded",
                  rule_ids=["compute-01.constraint", "compute-01.evidence", "compute-01.applicability"],
                  notes="Uses the frozen ResourceEstimate metrics. Research admits zero ResourceEstimate records, so real "
                        "builds stay unknown; interval upper bounds need CD-2/CD-3."),
             dict(prose_id="COMPUTE-02", heading="COMPUTE-02: model, engine and accelerator backend intersection",
                  disposition="applicability_only",
                  rule_ids=["compute-02.constraint", "compute-02.evidence", "compute-02.applicability"],
                  notes="Joint-support family (with ENGINE-02 and D-R3). Flat list intersections are necessary, not "
                        "sufficient, and lists are unmarked, so the constraint is unknown when applicable."),
             dict(prose_id="COMPUTE-03", heading="COMPUTE-03: KV memory demand", disposition="applicability_only",
                  rule_ids=["compute-03.constraint", "compute-03.evidence", "compute-03.applicability"],
                  notes="Cache geometry/dtype/admission and attention architecture are not v1 operands."),
             dict(prose_id="COMPUTE-04", heading="COMPUTE-04: multi-GPU allocation and count consistency", disposition="partial",
                  rule_ids=["compute-04.constraint", "compute-04.evidence", "compute-04.applicability"],
                  notes="Profile/accelerator identity and single-instance device count decide fail; multi-instance inventory "
                        "needs multiplication the v1 DSL lacks; per-rank fit needs a ResourceEstimate."),
         ]),
    dict(key="t2-engine-compatibility", prose=R + "T2-infrastructure/rules/engine-compatibility.md",
         title="T2 release-scoped inference-engine rules (research #11)", rules=ENGINE,
         prose_rules=[
             dict(prose_id="ENGINE-01", heading="ENGINE-01: exact artifact loader and architecture", disposition="partial",
                  rule_ids=["engine-01.constraint", "engine-01.evidence", "engine-01.applicability"],
                  notes="E13's complete GGUF-only llama.cpp v0.7.0 loader list decides fail on a non-GGUF artifact; all "
                        "other lists are unmarked; loader/architecture evidence keeps passes unreachable."),
             dict(prose_id="ENGINE-02", heading="ENGINE-02: joint backend and precision case of the shared support family",
                  disposition="retired_into", rule_ids=[],
                  covered_by=["compute-02.constraint", "compute-02.evidence", "compute-02.applicability"],
                  notes="Prose: one joint-support family with COMPUTE-02, not duplicate final IDs."),
             dict(prose_id="ENGINE-03", heading="ENGINE-03: adapter lineage and loading semantics", disposition="partial",
                  rule_ids=["engine-03.constraint", "engine-03.evidence", "engine-03.applicability"],
                  notes="adapter_only true applies, false skips, absent is unknown; an explicit different base fails."),
             dict(prose_id="ENGINE-04", heading="ENGINE-04: required API feature and request contract", disposition="partial",
                  rule_ids=["engine-04.constraint", "engine-04.evidence", "engine-04.applicability"],
                  notes="Explicit supports_tool_calling=false with a selected tool fails; W-R1 structured-output inputs are "
                        "not v1 fields, so requirement scope stays unknown without tools."),
         ]),
    dict(key="t2-hosting-rules", prose=R + "T2-infrastructure/rules/hosting-rules.md",
         title="T2 hosting compatibility (research #9)", rules=HOSTING,
         prose_rules=[
             dict(prose_id="t2-hosting-private-networking", heading="t2-hosting-private-networking", disposition="encoded",
                  rule_ids=["t2-hosting-private-networking", "t2-hosting-private-networking-evidence", "t2-hosting-private-networking-applicability"],
                  notes="'existing v1 pointers suffice for this narrow assertion'; the workload network requirement (#81 W-R8) "
                        "is not v1, so a non-private host request stays unknown rather than skipped."),
             dict(prose_id="t2-hosting-mounted-storage-locality", heading="t2-hosting-mounted-storage-locality",
                  disposition="applicability_only",
                  rule_ids=["t2-hosting-mounted-storage-locality", "t2-hosting-mounted-storage-locality-evidence", "t2-hosting-mounted-storage-locality-applicability"],
                  notes="Mount-vs-fetch (CD-6) and provider-location mapping (CD-9) are not v1 operands."),
             dict(prose_id="t2-hosting-offering-membership", heading="t2-hosting-offering-membership", disposition="partial",
                  rule_ids=["t2-hosting-offering-membership", "t2-hosting-offering-membership-evidence", "t2-hosting-offering-membership-applicability"],
                  notes="Positive presence passes; absence from unmarked region lists is unknown; explicit profile/host or "
                        "profile/accelerator identity contradictions fail."),
         ]),
    dict(key="t3-embedding-rules", prose=R + "T3-knowledge-retrieval/rules/embedding-rules.md",
         title="T3 embedding rules (research #14)", rules=EMBEDDING,
         prose_rules=[
             dict(prose_id="EMB-COMMON", heading="Common identity, evidence and path scope", disposition="partial",
                  rule_ids=["emb-01", "emb-02", "emb-03", "emb-04"],
                  notes="Encoded as the VECTOR_PATH scope over primary selections. Per-path quantification (non-primary "
                        "RAG/memory/tool paths, query vs document roles) needs #40 path binding; the frozen evaluator "
                        "resolves exactly one selection per kind/role."),
             dict(prose_id="EMB-01", heading="EMB-01: selected dense widths match", disposition="encoded", rule_ids=["emb-01"],
                  notes="Selected output width vs selected index width; absent selected width is unknown (catalog default not used)."),
             dict(prose_id="EMB-02", heading="EMB-02: query, document and index generation are bound", disposition="applicability_only",
                  rule_ids=["emb-02"], notes="Profiles and generation lineage are conceptual operands."),
             dict(prose_id="EMB-03", heading="EMB-03: scoring and normalization are compatible", disposition="applicability_only",
                  rule_ids=["emb-03"], notes="Scalar metric names are insufficient; lists are non-exhaustive."),
             dict(prose_id="EMB-04", heading="EMB-04: input processing preserves the required content", disposition="applicability_only",
                  rule_ids=["emb-04"], notes="Tokenizer identity and content policy needed even to call an oversized chunk a violation."),
             dict(prose_id="EMB-BOUNDARY", heading="Receiving and implementation boundary", disposition="non_rule_section", rule_ids=[],
                  notes="Hand-off boundary; asserts no additional rule."),
         ]),
    dict(key="t3-retrieval-rules", prose=R + "T3-knowledge-retrieval/rules/retrieval-rules.md",
         title="T3 retrieval rules (research #16)", rules=RETRIEVAL,
         prose_rules=[
             dict(prose_id="RAG-01", heading="RAG-01: retrieved upper bound fits the input budget", disposition="partial",
                  rule_ids=["rag-01"],
                  notes="Sound necessary fails (a single chunk, or max_chunks, above P). M x S + H needs multiplication and "
                        "an H operand; the prose's 20 x 512 > 8000 example is therefore unknown, not fail."),
             dict(prose_id="RAG-02", heading="RAG-02: caller authorization precedes model and tool exposure", disposition="partial",
                  rule_ids=["rag-02"], notes="acl_enforced=false fails (E=none); true cannot pass without binding evidence."),
             dict(prose_id="RAG-03", heading="RAG-03: a reranker is identified and its input limit is respected", disposition="partial",
                  rule_ids=["rag-03"], notes="supports_rerank=false fails when reranking is enabled."),
             dict(prose_id="RAG-04", heading="RAG-04: requested hybrid mode is honoured by the backend", disposition="partial",
                  rule_ids=["rag-04"], notes="Explicit supports_hybrid_search=false fails; true is not operation-level evidence."),
             dict(prose_id="RAG-05", heading="RAG-05: filtered approximate search can return fewer than k results",
                  disposition="applicability_only", rule_ids=["rag-05"],
                  notes="Keyword/sparse paths skip; filter strategy and search method are not v1 operands."),
             dict(prose_id="RAG-06", heading="RAG-06: citations are required but unsupported", disposition="applicability_only",
                  rule_ids=["rag-06"], notes="Citation requirement is a note-only request operand."),
         ]),
]
