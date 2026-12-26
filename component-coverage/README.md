# Component coverage

Tracks how many **real, sourced** catalog records exist for each of the 29 canonical component kinds in the frozen [v1 component registry](https://github.com/Pick-Your-AI/pick-your-ai-research/blob/01608126652bd67bafd61763039a2e2d9ffaf8e1/contracts/v1/schemas/component-registry.json). It counts contract samples separately and never as coverage.

The authoritative records are CatalogItem files in [pick-your-ai-research `catalog/proposals/`](https://github.com/Pick-Your-AI/pick-your-ai-research/tree/main/catalog/proposals), following that repository's research workflow. This directory holds only the cross-check and its snapshot. It never holds copies of records.

## Real records vs samples

| Class | Where | Counted as coverage? |
|---|---|---|
| Real proposal | `catalog/proposals/*.json` in research, with public HTTP(S) provenance and no synthetic markers | Yes |
| Contract sample | `contracts/v1/examples/catalog.json` (`cat.<kind>.fixture`, names starting `FICTIONAL`), also copied into the website, Android and Apple fixtures | No: shown in its own column |
| Synthetic pipeline envelope | catalog-pipeline PR #114 `examples/synthetic/entities.json` (`"synthetic": true`, not v1 CatalogItems) | No: not read |
| Held candidate | A research note row that lacks a required resolvable reference or fact | No: listed as a documented gap |

A file under `catalog/proposals/` that has a fixture ID, a `FICTIONAL` name, a reserved example host or no source URI fails the check and is excluded from the count.

## Usage

```bash
# Working tree of a research checkout
python component-coverage/kind_coverage.py ../pick-your-ai-research --focus
# Any commit, read with git show (no checkout needed)
python component-coverage/kind_coverage.py ../pick-your-ai-research --ref origin/main
# Also validate against the frozen v1 schema (needs research's requirements-research.txt)
python component-coverage/kind_coverage.py ../pick-your-ai-research --schema --format json
# Tests (standard library only)
python -m unittest discover -s tests -p "test_kind_coverage*.py" -v
```

Exit status is 1 for unresolved or wrong-kind references, synthetic markers in proposals, duplicate keys or IDs, schema errors (with `--schema`), and kinds with zero real records that have no documented gap with `allows_zero` (and exit status 2 if `--schema` is requested without `jsonschema` installed). With `--strict` it also fails on any kind below target, including documented gaps. `targets.json` sets the minimum (3 by default, 1 for the single-cardinality policy kinds), the ten focus kinds, and the documented gaps.

The reference map mirrors the research intake validator (`scripts/validate_research.py`). The check does not fetch sources, judge evidence or rights, or establish freshness.

## The ten previously empty kinds

At research `main` `0160812`, none of these kinds had a real record. The proposed research branch adds 35 records, all source-checked on 2026-12-04 with `verification_status: unverified` (read against the cited source, not independently reproduced):

| Kind | Real | Records (first primary source) |
|---|---:|---|
| `workload` | 4 | `cat.workload.mlperf-inference-llama2-70b-interactive` ([source](https://github.com/mlcommons/inference_policies/blob/d3eba2f21026d868ad65cdcad2bb81e4a17ce3d3/inference_rules.adoc))<br>`cat.workload.mlperf-inference-llama2-70b-server` ([source](https://github.com/mlcommons/inference_policies/blob/d3eba2f21026d868ad65cdcad2bb81e4a17ce3d3/inference_rules.adoc))<br>`cat.workload.mlperf-inference-llama3-1-405b-server` ([source](https://github.com/mlcommons/inference_policies/blob/d3eba2f21026d868ad65cdcad2bb81e4a17ce3d3/inference_rules.adoc))<br>`cat.workload.mlperf-inference-llama3-1-8b-server` ([source](https://github.com/mlcommons/inference_policies/blob/d3eba2f21026d868ad65cdcad2bb81e4a17ce3d3/inference_rules.adoc)) |
| `deployment_mode` | 4 | `cat.deployment_mode.api` ([source](https://github.com/Pick-Your-AI/pick-your-ai-research/blob/01608126652bd67bafd61763039a2e2d9ffaf8e1/research/T0-configuration/deployment-mode.md))<br>`cat.deployment_mode.hybrid` ([source](https://github.com/Pick-Your-AI/pick-your-ai-research/blob/01608126652bd67bafd61763039a2e2d9ffaf8e1/research/T0-configuration/deployment-mode.md))<br>`cat.deployment_mode.managed` ([source](https://github.com/Pick-Your-AI/pick-your-ai-research/blob/01608126652bd67bafd61763039a2e2d9ffaf8e1/research/T0-configuration/deployment-mode.md))<br>`cat.deployment_mode.self_hosted` ([source](https://github.com/Pick-Your-AI/pick-your-ai-research/blob/01608126652bd67bafd61763039a2e2d9ffaf8e1/research/T0-configuration/deployment-mode.md)) |
| `data_source` | 6 | `cat.data_source.hf-databricks-dolly-15k` ([source](https://huggingface.co/datasets/databricks/databricks-dolly-15k))<br>`cat.data_source.hf-oasst1` ([source](https://huggingface.co/datasets/OpenAssistant/oasst1))<br>`cat.data_source.hf-openhermes-2-5` ([source](https://huggingface.co/datasets/teknium/OpenHermes-2.5))<br>`cat.data_source.hf-ultrachat-200k` ([source](https://huggingface.co/datasets/HuggingFaceH4/ultrachat_200k))<br>`cat.data_source.msmarco-passage-collection` ([source](https://microsoft.github.io/msmarco/))<br>`cat.data_source.wikimedia-enwiki-dumps` ([source](https://dumps.wikimedia.org/)) |
| `knowledge_base` | 2 | `cat.knowledge_base.kilt-wikipedia-2019-08-01` ([source](https://github.com/facebookresearch/KILT/tree/2664322b9a994be686e4c3a9e8f75a0b70927f22))<br>`cat.knowledge_base.msmarco-passage-v1` ([source](https://microsoft.github.io/msmarco/Datasets.html)) |
| `rag_pipeline` | 4 | `cat.rag_pipeline.amazon-bedrock-knowledge-bases` ([source](https://docs.aws.amazon.com/bedrock/latest/userguide/kb-chunking.html))<br>`cat.rag_pipeline.azure-ai-search` ([source](https://learn.microsoft.com/en-us/azure/search/hybrid-search-overview))<br>`cat.rag_pipeline.haystack` ([source](https://github.com/deepset-ai/haystack/releases/tag/v3.5.0))<br>`cat.rag_pipeline.llamaindex` ([source](https://github.com/run-llama/llama_index/releases/tag/v0.14.26)) |
| `training_compute` | 2 | `cat.training_compute.aws-ec2-g6e-xlarge-us-east-1-ebs-gp3` ([source](https://aws.amazon.com/ec2/instance-types/g6e/))<br>`cat.training_compute.aws-ec2-p4de-24xlarge-us-east-1-ebs-gp3` ([source](https://aws.amazon.com/ec2/instance-types/p4/)) |
| `training_dataset` | 4 | `cat.training_dataset.databricks-dolly-15k` ([source](https://huggingface.co/datasets/databricks/databricks-dolly-15k))<br>`cat.training_dataset.oasst1` ([source](https://huggingface.co/datasets/OpenAssistant/oasst1))<br>`cat.training_dataset.openhermes-2-5` ([source](https://huggingface.co/datasets/teknium/OpenHermes-2.5))<br>`cat.training_dataset.ultrachat-200k` ([source](https://huggingface.co/datasets/HuggingFaceH4/ultrachat_200k)) |
| `fine_tuned_model` | 0 | none: see blockers |
| `guardrail` | 5 | `cat.guardrail.amazon-bedrock-guardrails` ([source](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails.html))<br>`cat.guardrail.meta-llama-guard-4-12b` ([source](https://huggingface.co/meta-llama/Llama-Guard-4-12B))<br>`cat.guardrail.meta-llama-prompt-guard-2-86m` ([source](https://huggingface.co/meta-llama/Llama-Prompt-Guard-2-86M))<br>`cat.guardrail.nvidia-nemo-guardrails` ([source](https://github.com/NVIDIA-NeMo/Guardrails/releases/tag/v0.25.0))<br>`cat.guardrail.presidio` ([source](https://pypi.org/project/presidio-analyzer/2.2.366/)) |
| `deployment_target` | 4 | `cat.deployment_target.huggingface-inference-endpoint` ([source](https://huggingface.co/docs/inference-endpoints/en/autoscaling))<br>`cat.deployment_target.modal-batch-function` ([source](https://modal.com/docs/guide/batch-processing))<br>`cat.deployment_target.modal-web-endpoint` ([source](https://modal.com/docs/guide/webhooks))<br>`cat.deployment_target.runpod-serverless-endpoint` ([source](https://docs.runpod.io/serverless/overview)) |

Current counts for every kind are in [COVERAGE.md](COVERAGE.md).

### How the hard kinds were handled

- **`workload`, `deployment_mode` (T0).** The T0 decision records keep the workload as a build-owned profile and treat named presets only as a way to fill editable values. The workload records are therefore published benchmark scenarios (MLPerf Inference TTFT/TPOT limits at a pinned rules commit), marked `preview`. TTFT/TPOT live in `x_` extensions because v1 has a single `latency_budget_ms`. The deployment-mode records are project-authored definitions of the four v1 enum values from the T0 operator/capacity test, following the pattern of the existing `cost_policy` preview.
- **`fine_tuned_model` (blocked).** Three public fine-tunes have complete, source-backed lineage to existing training-framework and new training-dataset proposals: [zephyr-7b-sft-full](https://huggingface.co/alignment-handbook/zephyr-7b-sft-full) (TRL, full safetensors), [zephyr-7b-sft-qlora](https://huggingface.co/alignment-handbook/zephyr-7b-sft-qlora) (PEFT adapter) and [OpenHermes-2.5-Mistral-7B](https://huggingface.co/teknium/OpenHermes-2.5-Mistral-7B) (Axolotl). Intake requires `base_model_ref` to resolve to a `model` proposal. The shared base, mistralai/Mistral-7B-v0.1, lacks **both** required v1 limits in weights scope:
  - `context_window_tokens` is ambiguous. The [pinned config](https://huggingface.co/mistralai/Mistral-7B-v0.1/blob/27d67f1b5f57dc0953326b2601d68371d40ea8da/config.json) gives `max_position_embeddings` 32768 and `sliding_window` 4096. [Paper Table 1](https://arxiv.org/abs/2310.06825v1) gives `context_len` 8192 and a ~131K theoretical span. The card states none.
  - `max_output_tokens` is missing. No publisher statement exists, and `generation_config.json` sets no length. It is not inferred from context, window or defaults.
  - Comparable bases fail too. Qwen2.5-7B-Instruct's card says both "up to 8K" and "over 8K" for generation, its 131,072 context needs YaRN, and its TRL fine-tune s1.1-7B lacks licence and dataset metadata. Gemma 3's output figure is the shared context budget.
  - No base, provider or fine-tune record is submitted. The evidence is in research `fine-tuned-model.md`.
- **`knowledge_base`, `training_compute` (below target).** See the documented gaps in `targets.json`.

## Decisions needed

1. **Fine-tuned model base limits** (pick one):
   - T1 chooses which Mistral 7B figure is `context_window_tokens` (8192 trained or 32768 configured) and sets a policy for `max_output_tokens` on weights-access models that have no publisher cap.
   - vNext (#40): make `max_output_tokens` optional, or allow an explicit "bounded by context" value, for weights access. This is additive.
   - vNext (#40): allow `base_model_ref` to name an immutable external identity (repository plus commit).
   - Leave the kind empty until a base with both limits documented is promoted.
2. **vNext (#40), connector sources.** v1 `data_source.classification` is required and has no `unknown`. Customer-content connectors (S3, Blob, SaaS) cannot be catalogued without inventing it. Options: optional or `unknown` classification for connector-type sources, or a separate connector kind. Migration impact: additive if optional, and existing records stay valid.
3. **vNext (#40), latency and mode.** Add TTFT/TPOT fields to `workload` (currently only `latency_budget_ms`) and an `unknown` deployment mode (defined by T0, not expressible in v1). Hierarchical chunking (Bedrock) also has no `rag_pipeline` enum value. All are additive enum or field changes.
4. **Whether T0 kinds belong in the catalog.** Keep the benchmark-preset and definition records, or move T0 to build-owned profiles only, as the T0 note recommends.
