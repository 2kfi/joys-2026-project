# JoYS-2026 — Hakeem Research Archive

This directory preserves the JoYS-2026 / T323 Hakeem research work as it stood before the architecture rewrite.

It is a historical research snapshot, not the specification for the new application. The rewrite is free to replace the implementation while keeping this work available for reference and reproducibility.

## What is preserved

- `MedGemma_finetune_it_round_1.ipynb` — first conversational fine-tuning experiment.
- `MedGemma_finetune_it_round_2.ipynb` — MedQA conversational fine-tuning experiment.
- `MedGemma_finetune_fullshot.ipynb` — combined text and image fine-tuning experiment.
- `benchmark_T323.ipynb` — original five-model comparison on the first 100 questions from the MedQA USMLE four-option test split.
- `Hakeem_benshmark__results.json` — per-question outputs and aggregate benchmark results.
- `T323_Final_report.docx`, `T323_Logbook.docx`, and `init_T323_Report.docx` — project reporting and development records.
- `extra_files/` — presentation/dashboard artifacts and the Arabic mentor-meeting brief.
- `init_photos/` and the architecture export — original project photos and architecture illustration.

The repository-level Hakeem backend, API, RAG implementation, client, Docker Compose files, scripts, tests, and documentation are also retained in the commit history preceding the rewrite.

## Historical benchmark snapshot

The checked-in result file records the following results:

| Model | Correct | Questions | Accuracy | Avg. MCQ time | Avg. generative time |
|---|---:|---:|---:|---:|---:|
| Qwen3-4B | 25 | 100 | 25% | 1.435 s | 10.650 s |
| Gemma3-4B | 48 | 100 | 48% | 0.909 s | 10.960 s |
| MedGemma | 50 | 100 | 50% | 0.908 s | 8.302 s |
| MedGemma-FT | 49 | 100 | 49% | 0.909 s | 7.815 s |
| Hakeem / MedGemma-FT-2 | 53 | 100 | 53% | 1.378 s | 1.962 s |

These are historical experiment results, not a clinical validation result and not evidence that the model is safe for diagnosis or treatment. The evaluation set is small (100 questions), and the fine-tuning notebooks do not include a held-out validation dataset in their trainer configuration. Treat the reported difference between models as preliminary.

## Historical system scope

The original Hakeem work explored an Arabic/English voice assistant with:

- Speech-to-text using faster-whisper.
- LLM inference through an OpenAI-compatible API / local inference setup.
- Text-to-speech using Piper.
- FastAPI and WebSocket clients.
- Redis-backed sessions, streams, worker orchestration, and cross-node state.
- Medical retrieval experiments with Qdrant, Neo4j, hybrid retrieval, reranking, corrective retrieval, and citations.
- MCP and OpenAPI-based tool integration.
- Docker Compose single-node and multi-node deployments.

The implementation was intentionally ambitious and accumulated more infrastructure than the initial use case justified. The new implementation should not inherit those architectural constraints automatically.

## Model and dataset references

The historical experiments reference model repositories under `2kfi/` and the following datasets:

- `GBaker/MedQA-USMLE-4-options`
- `Ahmed-Selem/Shifaa_Arabic_Medical_Consultations`
- `FreedomIntelligence/medical-o1-reasoning-SFT`
- `RecurvAI/Recurv-Medical-Dataset`
- `unsloth/Radiology_mini`
- `Lunzima/Radiology`

Dataset availability, licenses, access requirements, and terms must be checked independently before reuse or redistribution. This archive does not grant rights to third-party datasets or model weights.

## Archive provenance

- Original default branch: `main`
- Original main tip before its final archival marker: `4ff59a87f00beadf604bae67cef2ad192de00d30`
- Final legacy sign-off commit on main: `d71f2ab7ef5bcc4b147bd024b886b61f7bf78bf9` (adds the archived / no-longer-maintained notice to the original README).
- Archive branch: `archive/joys-2026-hakeem`
- Archive note commit: see the branch history.

This archive is retained for historical reference. New development belongs in the simplified Hakeem implementation and should document any deliberate reuse of the research artifacts above.
