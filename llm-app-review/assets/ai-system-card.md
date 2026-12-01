# AI System Card - <feature name>

*One page. Update at each material change and at least every 6 months. Lightweight on purpose: this is what a customer security questionnaire or auditor will ask for.*

| Field | Value |
|---|---|
| Owner (accountable) / Tech lead | |
| Purpose and users | What it does, for whom, internal or customer-facing |
| Stage | Prototype / Pilot / Production |
| Risk tier | Low (internal, advisory, reversible) / Medium (customer-facing advisory) / High (automated decisions or actions affecting people, money, safety, legal rights) |
| Provider, model id(s), region | Pinned ids; fallback model if any; provider deprecation date of each id |
| Data classes sent to the model | e.g. public, internal, customer PII, financial, health |
| Media sent to the model | Images / documents / audio, size limits, metadata stripping, retention of uploads |
| Provider terms | Retention, training-on-data setting, DPA/contract reference |
| Data stored | Prompt/response logs (retention), vector index contents, eval sets |
| Tools / actions the AI can take | List; read-only vs write; human approval required for |
| Human oversight | Who reviews outputs/actions; escalation path; user feedback channel |
| Guardrails | Provider guardrail/moderation, input/output validation, injection defenses |
| Quality evidence | Golden-set size, runs per case, latest pass rate and date; known failure modes |
| Data deletion | Every store that holds user data from this feature, and how a deletion request reaches it |
| Known limitations | What it must not be used for; languages/domains not covered |
| Cost controls | Per-request caps, quotas, budget alert and owner |
| Resilience | Timeouts, retry policy, fallback behaviour, runbook link |
| Change control | How prompt/model/param changes are reviewed and rolled back |
| Open debt | Link to tech-debt register entries |
| Last review (date, reviewer) | |
