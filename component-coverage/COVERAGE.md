# Component coverage snapshot

Generated with `python component-coverage/kind_coverage.py <research> --ref f1e04d33e69be4b763aadea39a1bb6670a5ec098 --schema`. That commit is the proposed research branch that adds the records; on research `main` (`0160812`), seven of the ten focus kinds are `missing` and three are blocked or below target. Regenerate after the research branch merges.

Source: `f1e04d33e69be4b763aadea39a1bb6670a5ec098` · proposal files: 159

| Tier | Kind | Real proposals | Contract samples (not counted) | Target | State |
|---|---|---:|---:|---:|---|
| T0 | `workload` | 4 | 1 | 3 | met |
| T0 | `deployment_mode` | 4 | 1 | 3 | met |
| T1 | `model_provider` | 8 | 1 | 3 | met |
| T1 | `model` | 2 | 1 | 3 | below_target |
| T1 | `context_policy` | 2 | 1 | 1 | met |
| T2 | `hosting_platform` | 5 | 1 | 3 | met |
| T2 | `accelerator` | 16 | 1 | 3 | met |
| T2 | `compute_profile` | 2 | 1 | 3 | below_target |
| T2 | `inference_engine` | 3 | 1 | 3 | met |
| T2 | `storage` | 7 | 1 | 3 | met |
| T3 | `data_source` | 6 | 1 | 3 | met |
| T3 | `knowledge_base` | 2 | 1 | 3 | documented_gap |
| T3 | `embedding_model` | 2 | 1 | 3 | below_target |
| T3 | `vector_database` | 3 | 1 | 3 | met |
| T3 | `rag_pipeline` | 4 | 1 | 3 | met |
| T4 | `agent_framework` | 10 | 1 | 3 | met |
| T4 | `tool` | 8 | 1 | 3 | met |
| T4 | `mcp_server` | 9 | 1 | 3 | met |
| T4 | `memory_store` | 6 | 1 | 3 | met |
| T4 | `integration` | 2 | 1 | 3 | below_target |
| T5 | `training_framework` | 4 | 1 | 3 | met |
| T5 | `training_compute` | 2 | 1 | 3 | documented_gap |
| T5 | `training_dataset` | 4 | 1 | 3 | met |
| T5 | `fine_tuned_model` | 0 | 1 | 3 | documented_gap |
| T6 | `guardrail` | 5 | 1 | 3 | met |
| T6 | `evaluation_suite` | 33 | 1 | 3 | met |
| T6 | `deployment_target` | 4 | 1 | 3 | met |
| T6 | `monitoring_stack` | 1 | 1 | 3 | below_target |
| T6 | `cost_policy` | 1 | 1 | 1 | met |

**Documented gaps**

- `knowledge_base`: Connector-type sources (S3, Blob, SaaS) cannot be data_source records without inventing v1's required classification; vNext question for research #40 (research/T3-knowledge-retrieval/knowledge-base.md).
- `training_compute`: Limited by compute_profile coverage: only two compute_profile proposals exist to reference. More need T2 compute_profile records (research/T5-training-fine-tuning/training-compute.md).
- `fine_tuned_model`: Blocked: base_model_ref must resolve to a model proposal, and the shared base mistralai/Mistral-7B-v0.1 (27d67f1b) lacks both required v1 limits in weights scope. context_window_tokens is ambiguous: config max_position_embeddings 32768 / sliding_window 4096 vs paper Table 1 context_len 8192 (~131K theoretical span). max_output_tokens is missing: no publisher statement. Qwen2.5-7B-Instruct and Gemma 3 were checked and rejected. Lineages for zephyr-7b-sft-full (TRL), zephyr-7b-sft-qlora (PEFT) and OpenHermes-2.5-Mistral-7B (Axolotl) are held in research/T5-training-fine-tuning/fine-tuned-model.md.
