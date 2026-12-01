# Computer vision and machine-learning systems (VML-xx)

Contents: scope - what to inspect - checks VML-01..08

Read for projects that load or train models: computer vision inference/training, classic ML/DL, NLP models, fine-tuning, model serving. LLM calls to hosted vision models are covered by `multimodal.md`; this file covers models the team runs or trains. Sources reviewed in the research pass (2026-11-25): Google "Rules of Machine Learning", Hugging Face pickle-security docs, PyTorch safetensors project page, MLflow documentation (partly verified; details marked unverified in `volatile-facts.md`).

## What to inspect
Model artifacts and how they are loaded; where weights come from; preprocessing/postprocessing code for training and serving; evaluation scripts and data splits; model registry or versioning; serving entrypoints (batch size, timeouts, concurrency); monitoring; training/fine-tuning data sources and their licenses/PII; GPU/cost settings.

## Checks

**VML-01 (P0) Model artifacts are loaded safely.** No `pickle`/`joblib`/`torch.load(..., weights_only=False)` or `trust_remote_code=True` on files or repos that anyone outside the team can influence; prefer safetensors/ONNX; checksums or signatures for downloaded weights; recent PyTorch defaults `weights_only=True`, but a custom `pickle_module` turns that off (verify for the pinned version).

**VML-02 (P1) Models are versioned and pinned.** Registry version or alias (not "latest" or a local path), lineage recorded (data snapshot, code commit, metrics), reproducible build of the serving image.

**VML-03 (P1) Inference inputs are validated and resource-limited.** Image/array size, dtype and shape, file format by content, batch size, per-request timeout, concurrency cap, memory growth; hostile inputs cannot exhaust a GPU.

**VML-04 (P1) Preprocessing and postprocessing are identical in training and serving.** Shared code or a single schema; normalisation, resizing, tokenisation, label maps and thresholds match (train/serve skew).

**VML-05 (P1) The model is evaluated before it ships.** Held-out set split before feature engineering (no target leakage), baseline comparison, regression suite on known failures, metrics that match the product use; results stored with the model version.

**VML-06 (P2; P1 for production) Monitoring exists for drift and decay.** Input/prediction drift, latency, error rate, model age, with alert thresholds and a retraining or rollback trigger.

**VML-07 (P1; P0 for regulated or personal data) Training and fine-tuning data have provenance.** Licence and consent known, PII scrubbed, duplicates against evaluation sets removed, no secrets in training text.

**VML-08 (P1) Serving is reliable and cost-aware.** Autoscaling or scale-to-zero, batching, graceful failure and fallback, health checks that do not run the full model, GPU budget alarms.
