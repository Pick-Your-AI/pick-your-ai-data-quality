"""Missing-context registry: every ``needs(tag)`` used by a rule.

Each tag names the operand v1 lacks and quotes, verbatim, the pinned prose
(or frozen contract) sentence that establishes the gap. ``check_sources.py``
verifies each quote against the pinned research commit.
"""

T1 = "research/T1-model-selection/rules/"
T2 = "research/T2-infrastructure/rules/"
T3 = "research/T3-knowledge-retrieval/rules/"
NO_ARITHMETIC = dict(
    file="contracts/v1/schemas/ruleset.schema.json",
    fact="expression op enum is eq/ne/lt/lte/gt/gte/in/contains/subset_of/intersects/exists/all/any/not/implies: no arithmetic operator",
)

NEEDS = {
    "ctx.budget-semantics": dict(
        operand="Route context-budget semantics (shared window vs independent input/output budgets) per offering",
        proposal="research #40 (CTX-01 version/migration)",
        evidence=[dict(file=T1 + "context-fit.md", quote="Offering identity and independent input-limit semantics are research operands pending #40, not invented v1 pointers.")]),
    "ctx.separate-input-limit": dict(
        operand="Independent input-token cap for separate-budget routes (e.g. Gemini 2.5, CW06/CW07)",
        proposal="research #40",
        evidence=[dict(file=T1 + "context-fit.md", quote="v1's sum metric cannot encode independent input semantics or route overrides safely.")]),
    "ctx.native-runtime-limit": dict(
        operand="Native vs conditionally extended context limit and configured runtime maximum, with configuration provenance",
        proposal="research #40 (CTX-02)",
        evidence=[dict(file=T1 + "context-fit.md", quote="Exact YaRN/config/tokenizer and cache settings are research evidence, pending typed operands through #40.")]),
    "ctx.recount-provenance": dict(
        operand="Recount provenance of a transformed request",
        proposal="research #40 (CTX-03)",
        evidence=[dict(file=T1 + "context-warnings.md", quote="recount provenance and consumer preservation policy remain research operands pending #40.")]),
    "price.rate-condition": dict(
        operand="Prompt-dependent rate condition (comparator, threshold, request/session scope, tier eligibility)",
        proposal="research #39/#40 (CTX-04)",
        evidence=[dict(file=T1 + "context-warnings.md", quote="Token-threshold comparator, request/session scope and tier eligibility are research operands requiring #39/#40 agreement.")]),
    "list.completeness": dict(
        operand="Evidence-completeness marker on a support/offering list (exhaustive vs researched subset)",
        proposal="research #40 CD-3 / CD-9",
        evidence=[dict(file=T2 + "compute-capacity.md", quote="Explicit unsupported documentation, or omission from an exhaustively sourced complete list, gives `fail`; omission from an unmarked subset gives `unknown`."),
                  dict(file=T2 + "hosting-rules.md", quote="#40 must adopt evidence completeness and provider-location mapping before negative membership checks.")]),
    "deploy.component-operator": dict(
        operand="Per-component runtime operator/capacity (customer-operated vs provider-operated) object",
        proposal="#81 component deployment object, research #40",
        evidence=[dict(file=T2 + "compute-capacity.md", quote="The component deployment object and configuration key are #81 proposals awaiting #40 versioning.")]),
    "support.joint-tuple": dict(
        operand="Version-scoped joint support tuple (artifact/architecture/format/dtype/quantization/backend/driver)",
        proposal="research #40 CD-3 / CD-6 / CD-7",
        evidence=[dict(file=T2 + "compute-capacity.md", quote="Nonempty array intersections are necessary, not sufficient."),
                  dict(file=T1 + "model-offering.md", quote="Joint tuple, coverage metadata and lineage need CD-3/CD-6/CD-7 review before executable use.")]),
    "kv.attention-architecture": dict(
        operand="Attention architecture (full-attention decoder with resident KV vs MLA/other)",
        proposal="research #40 (COMPUTE-03)",
        evidence=[dict(file=T2 + "compute-capacity.md", quote="#40 needs architecture/cache dtype/strategy metadata and estimation assumptions; preserve v1.")]),
    "kv.geometry": dict(
        operand="KV cache geometry (layers, KV heads, head dim), cache dtype/layout and engine admission limit",
        proposal="research #40 (COMPUTE-03)",
        evidence=[dict(file=T2 + "compute-capacity.md", quote="unknown for missing geometry, cache dtype/layout, both admission and peak demand, or context")]),
    "inventory.replica-arithmetic": dict(
        operand="Provisioned device inventory across instances (accelerator_count x instances) and parallel plan",
        proposal="#81 placement, research #40",
        evidence=[dict(file=T2 + "compute-capacity.md", quote="Explicit TP/PP/DP/EP plan, node/fabric and KV partitioning are note inputs pending #40."), NO_ARITHMETIC]),
    "engine.loader-architecture": dict(
        operand="Exact architecture/artifact revision and plugin/build versions for the loader path",
        proposal="research #40",
        evidence=[dict(file=T2 + "engine-compatibility.md", quote="Exact architecture/artifact revision and plugin/build versions remain note-only inputs.")]),
    "adapter.lineage-loading": dict(
        operand="Adapter base/tokenizer lineage and engine adapter-loading mode",
        proposal="research #40, #33 artifact manifest",
        evidence=[dict(file=T2 + "engine-compatibility.md", quote="#40 must review lineage/conditional-support fields.")]),
    "consumer.request-contract": dict(
        operand="Workload output_format / build output_enforcement (#81 W-R1) and endpoint request-contract evidence",
        proposal="#81 W-R1, research #40",
        evidence=[dict(file=T2 + "engine-compatibility.md", quote="These are proposed contract inputs, not existing v1 JSON pointers.")]),
    "workload.network-requirement": dict(
        operand="Workload network requirement (#81 W-R8 `network`)",
        proposal="#81 W-R8",
        evidence=[dict(file=T2 + "hosting-rules.md", quote="proposed #81 workload `network` (not a v1 field)")]),
    "storage.mount-relation": dict(
        operand="Direct-mount vs remote-fetch attachment relation and placement guarantee",
        proposal="research #40 CD-6",
        evidence=[dict(file=T2 + "hosting-rules.md", quote="A `stored_in` link alone does not prove direct mounting.")]),
    "location.provider-mapping": dict(
        operand="Cross-provider location mapping",
        proposal="research #40 CD-9",
        evidence=[dict(file=T2 + "hosting-rules.md", quote="Provider geographies cannot be compared by arbitrary free text.")]),
    "offering.scope": dict(
        operand="Explicit offering request (region/device) when neither a host region nor a compute profile is selected",
        proposal="research #40 CD-3 / CD-9",
        evidence=[dict(file=T2 + "hosting-rules.md", quote="Applicability is `pass` for a known explicit offering request and `unknown` for unspecified scope.")]),
    "emb.selected-width": dict(
        operand="Evidence that the selected encoder configuration uses its published default width",
        proposal="research #40 (EMB-01)",
        evidence=[dict(file=T3 + "embedding-rules.md", quote="A catalog default or `max_dimensions` value alone cannot fill missing selected-index evidence.")]),
    "emb.generation-pair": dict(
        operand="Query/document representation profiles and index-generation lineage",
        proposal="research #40 (EMB-02)",
        evidence=[dict(file=T3 + "embedding-rules.md", quote="Artifact/tokenizer/runtime/pooling/normalization/instruction profiles, compatible pair identity and generation-population provenance are conceptual operands, not new v1 fields.")]),
    "emb.scoring-contract": dict(
        operand="Index operator, normalization, score transformation and ordering direction",
        proposal="research #40 (EMB-03)",
        evidence=[dict(file=T3 + "embedding-rules.md", quote="Normalization, operator, score transformation and ordering direction are conceptual evidence operands.")]),
    "emb.input-accounting": dict(
        operand="Embedding tokenizer/revision, prefix and special-token accounting, item/request limits, truncation and content-retention policy",
        proposal="research #40 (EMB-04)",
        evidence=[dict(file=T3 + "embedding-rules.md", quote="Selected tokenizer/revision, prefix/special-token accounting, item/request limits, truncation behavior and content-retention requirement are conceptual per-role operands.")]),
    "rag.payload-bound": dict(
        operand="Retrieved payload bound M x S + H with generation-tokenizer identity and serialization overhead H",
        proposal="research #40 gap G5",
        evidence=[dict(file=T3 + "retrieval-rules.md", quote="needs a tokenizer-identity operand and an H operand."), NO_ARITHMETIC]),
    "rag.authorization-binding": dict(
        operand="Caller/resource/action binding, mandatory scope, enforcement point and ACL revision",
        proposal="research #40 gap G5",
        evidence=[dict(file=T3 + "retrieval-rules.md", quote="Authenticated caller, requested resource/action, mandatory authorized scope and ACL/revocation revision are conceptual evidence operands pending #40; no frozen-v1 boolean proves them.")]),
    "rag.reranker-limits": dict(
        operand="Reranker identity, tokenizer/template and applicable input limits",
        proposal="research #40 gap G4",
        evidence=[dict(file=T3 + "retrieval-rules.md", quote="Exact reranker model/route/runtime, tokenizer and query/document template, applicable item/query/pair/batch limits, and required-content/truncation policy are note-only operands (G4).")]),
    "rag.hybrid-operation": dict(
        operand="Operation-level hybrid support record for the exact store/API/configuration",
        proposal="research #40",
        evidence=[dict(file=T3 + "retrieval-rules.md", quote="The richer operation/support record is note-only; `vector_database` `/spec/supports_hybrid_search` alone cannot identify the running query.")]),
    "rag.filtered-search-method": dict(
        operand="Filter presence, search method (exact/approximate) and shortfall mitigation",
        proposal="research #40",
        evidence=[dict(file=T3 + "retrieval-rules.md", quote="needs filter-strategy, query/configuration and separate measurement operands; no frozen-v1 schema change.")]),
    "rag.citation-requirement": dict(
        operand="Workload citation requirement/granularity and request-composition support",
        proposal="research #40 gap G5",
        evidence=[dict(file=T3 + "retrieval-rules.md", quote="These are note-only request operands.")]),
}
