# Check index (single source of truth)

Every check the skill uses, with its default severity. The reference files explain each check; this table decides its severity. `scripts/scan_llm_code.py` reads this table at run time, and `scripts/tests/` fails if a reference file or the scanner disagrees with it, so severities cannot drift apart again.

Contents: the table below is grouped by ID prefix - GEN (general), FLW (flows), AIG (AI-generated code), PRM (prompts and parameters), RAG, REL (reliability), GOV (governance and security), SDK, IAC (infrastructure), AGT (agents), MCP, VML (vision and ML), VOI (voice), DOC (document AI), SQL (text-to-SQL), MMD (multimodal). The section "Severity versus confidence" is at the end.

How to read the columns:

- **Default** - severity for a Pilot/Production system before the stage table in SKILL.md is applied.
- **Becomes P0 when** - the condition that escalates it. If the condition holds in the code you are reviewing, report P0.
- **MVP may defer?** - "No" means never accept as debt once real users, data or credentials exist.

| ID | Check | Default | Becomes P0 when | MVP may defer? | Explained in |
|---|---|---|---|---|---|
| PRM-01 | Prompts are versioned artifacts | P1 | - | Yes (record) | prompts-and-parameters.md |
| PRM-02 | Untrusted content kept out of the instruction channel | P1 | model has tools, side effects, or sees other users' data | No when P0 | prompts-and-parameters.md |
| PRM-03 | Output contract explicit and enforced | P1 | - | Yes (record) | prompts-and-parameters.md |
| PRM-04 | Model output validated before use | P1 | output drives actions, SQL, file paths, URLs or HTML | No when P0 | prompts-and-parameters.md |
| PRM-05 | Sampling parameters set deliberately | P1 | - | Yes (record) | prompts-and-parameters.md |
| PRM-06 | Output cap set and truncation handled | P1 | - | Yes (record) | prompts-and-parameters.md |
| PRM-07 | Model IDs pinned and configurable | P1 | - | Yes (record) | prompts-and-parameters.md |
| PRM-08 | Context budget measured; cache-friendly prompt order | P2 | - | Yes | prompts-and-parameters.md |
| PRM-09 | "Don't know" and refusal paths exist | P1 | - | Yes (record) | prompts-and-parameters.md |
| PRM-10 | Model tiering and reasoning budget | P2 | - | Yes | prompts-and-parameters.md |
| PRM-11 | No secrets or authorization logic in prompts | P2 | prompt contains a credential (then it is GOV-01) | Yes | prompts-and-parameters.md |
| PRM-12 | Conversation history is bounded | P1 | - | Yes (record) | prompts-and-parameters.md |
| PRM-13 | Thinking / reasoning models wired correctly | P1 | - | Yes (record) | prompts-and-parameters.md |
| RAG-01 | Authorization enforced at retrieval | P0 | always | No | rag.md |
| RAG-02 | Retrieved content treated as untrusted | P0 | always | No | rag.md |
| RAG-03 | No-result / low-confidence path | P1 | - | Yes (record) | rag.md |
| RAG-04 | Chunking fits the content; metadata stored | P1 | - | Yes (record) | rag.md |
| RAG-05 | Embedding model pinned; index versioned | P1 | - | Yes (record) | rag.md |
| RAG-06 | Ingestion idempotent and observable | P1 | - | Yes (record) | rag.md |
| RAG-07 | Retrieval and generation evaluated separately | P1 | - | Yes (record) | rag.md |
| RAG-08 | Retrieval tuning chosen, not defaulted | P2 | - | Yes | rag.md |
| RAG-09 | Citations returned and verified | P1 | - | Yes (record) | rag.md |
| RAG-10 | Context budget managed | P1 | - | Yes (record) | rag.md |
| RAG-11 | No unsafe deserialization; vector store secured | P0 | always (confidence drops if the file is self-produced) | No | rag.md |
| RAG-12 | Freshness, rebuild runbook, caches, latency budget | P2 | - | Yes | rag.md |
| RAG-13 | Sensitive data scrubbed or classified before indexing | P1 | regulated or customer-confidential data | No when P0 | rag.md |
| REL-01 | Explicit timeouts on every model/network call | P1 | user request path and the effective timeout is > 60 s | No on a user request path | reliability-resiliency.md |
| REL-02 | Retries bounded, backoff + jitter, single layer | P1 | - | Yes (record) | reliability-resiliency.md |
| REL-03 | Every agent/tool/repair loop bounded | P0 | always | No | reliability-resiliency.md |
| REL-04 | Rate limits handled; concurrency capped | P1 | - | Yes (record) | reliability-resiliency.md |
| REL-05 | Degradation path and friendly errors | P1 | - | Yes (record) | reliability-resiliency.md |
| REL-06 | Circuit breaker / failover | P2 | - | Yes | reliability-resiliency.md |
| REL-07 | Idempotency for side-effecting operations | P1 | - | Yes (record) | reliability-resiliency.md |
| REL-08 | Long work is async or streamed | P1 | - | Yes (record) | reliability-resiliency.md |
| REL-09 | Validation/repair loop bounded | P1 | - | Yes (record) | reliability-resiliency.md |
| REL-10 | Structured per-call logging, metrics, alerts | P1 | - | Yes (record) | reliability-resiliency.md |
| REL-11 | Cost guardrails | P0 | always (minimum form) | No | reliability-resiliency.md |
| REL-12 | Caching and batch APIs where they fit | P2 | - | Yes | reliability-resiliency.md |
| REL-13 | Streaming interruption and partial output handled | P1 | - | Yes (record) | reliability-resiliency.md |
| REL-14 | Load test; capacity decision documented | P2 | - | Yes | reliability-resiliency.md |
| REL-15 | Golden-set regression on every behaviour change | P1 | - | Yes (record) | reliability-resiliency.md |
| REL-16 | Health probes do not make paid LLM calls | P1 | - | Yes (record) | reliability-resiliency.md |
| REL-17 | Eval rigour: repeats, calibrated judge, no paid calls in CI | P2 | - | Yes | reliability-resiliency.md |
| GOV-01 | Secrets management | P0 | always | No | governance-security.md |
| GOV-02 | Data boundary documented and respected | P0 | always | No | governance-security.md |
| GOV-03 | Excessive agency controlled | P0 | always | No | governance-security.md |
| GOV-04 | Output never executed or injected raw | P0 | always | No | governance-security.md |
| GOV-05 | Logging hygiene | P1 | - | Yes (record) | governance-security.md |
| GOV-06 | Layered guardrails, tested | P1 | - | Yes (record) | governance-security.md |
| GOV-07 | AI system card exists | P1 | - | Yes (record) | governance-security.md |
| GOV-08 | Transparency and human oversight | P1 | - | Yes (record) | governance-security.md |
| GOV-09 | Change control for prompts, models, parameters | P1 | - | Yes (record) | governance-security.md |
| GOV-10 | Supply chain | P1 | - | Yes (record) | governance-security.md |
| GOV-11 | Reproducibility / audit trail | P2 | - | Yes | governance-security.md |
| GOV-12 | Debt register exists and markers resolve | P1 | - | Yes (record) | governance-security.md |
| GOV-13 | Deletion and data-subject requests reach every copy | P1 | personal data of customers or employees | No when P0 | governance-security.md |
| GOV-14 | Abuse and unbounded-consumption controls | P2 | - | Yes | governance-security.md |
| AGT-01 | Human approval enforced in code, not in the prompt | P0 | always (for irreversible, financial, external or bulk actions) | No | agents-and-tools.md |
| AGT-02 | Tools act with the end user's authority | P0 | always | No | agents-and-tools.md |
| AGT-03 | No "lethal trifecta" in one agent | P1 | untrusted input + sensitive data + an outbound channel in the same agent | No when P0 | agents-and-tools.md |
| AGT-04 | MCP servers and plugins vetted, pinned, authenticated | P1 | - | Yes (record) | agents-and-tools.md |
| AGT-05 | Tool results size-capped and treated as untrusted | P1 | - | Yes (record) | agents-and-tools.md |
| AGT-06 | Persistent memory validated and scoped per user | P1 | memory is shared across users | No when P0 | agents-and-tools.md |
| AGT-07 | Model-written code runs only in a sandbox | P1 | code runs on the host or with real credentials | No when P0 | agents-and-tools.md |
| AGT-08 | Multi-agent delegation bounded | P1 | - | Yes (record) | agents-and-tools.md |
| AGT-09 | Tool-use protocol handled correctly | P1 | - | Yes (record) | agents-and-tools.md |
| AGT-10 | Agent steps observable and replayable | P2 | - | Yes | agents-and-tools.md |
| MMD-01 | Media inputs validated and normalized before sending | P1 | - | Yes (record) | multimodal.md |
| MMD-02 | Media token cost understood and capped | P1 | - | Yes (record) | multimodal.md |
| MMD-03 | Metadata and incidental PII stripped | P1 | regulated data or location data of private individuals | No when P0 | multimodal.md |
| MMD-04 | Text inside images/documents treated as untrusted | P1 | the model has tools or side effects | No when P0 | multimodal.md |
| MMD-05 | Vision outputs that matter are verified | P1 | - | Yes (record) | multimodal.md |
| MMD-06 | Generated media: safety, provenance, retention, cost | P2 | - | Yes | multimodal.md |
| MMD-07 | Golden set uses real-world media and repeated runs | P2 | - | Yes | multimodal.md |
| SDK-01 | Versions pinned and locked | P1 | - | Yes (record) | sdk-and-cdk.md |
| SDK-02 | Clients created once | P1 | - | Yes (record) | sdk-and-cdk.md |
| SDK-03 | Concurrency model correct | P1 | - | Yes (record) | sdk-and-cdk.md |
| SDK-04 | Typed error handling | P1 | - | Yes (record) | sdk-and-cdk.md |
| SDK-05 | Client timeouts and retries set explicitly | P1 | - | Yes (record) | sdk-and-cdk.md |
| SDK-06 | Identity-based auth preferred | P1 | - | Yes (record) | sdk-and-cdk.md |
| SDK-07 | Usage and stop reason captured | P1 | - | Yes (record) | sdk-and-cdk.md |
| SDK-08 | Thin gateway; deprecated APIs identified | P2 | - | Yes | sdk-and-cdk.md |
| SDK-09 | Portable / middleware-friendly APIs | P2 | - | Yes | sdk-and-cdk.md |
| SDK-10 | Typed, validated configuration | P1 | - | Yes (record) | sdk-and-cdk.md |
| SDK-11 | Streaming disposal and cancellation | P2 | - | Yes | sdk-and-cdk.md |
| IAC-01 | Compute timeout and memory fit LLM latency | P1 | - | Yes (record) | sdk-and-cdk.md |
| IAC-02 | Front-door timeouts compatible | P1 | - | Yes (record) | sdk-and-cdk.md |
| IAC-03 | IAM least privilege | P0 | always | No | sdk-and-cdk.md |
| IAC-04 | No plaintext secrets in IaC | P0 | always | No | sdk-and-cdk.md |
| IAC-05 | Stateful resources protected in prod | P1 | - | Yes (record) | sdk-and-cdk.md |
| IAC-06 | Network exposure and encryption | P1 | storage, index or endpoint is public without intent | No when P0 | sdk-and-cdk.md |
| IAC-07 | Alarms exist | P1 | - | Yes (record) | sdk-and-cdk.md |
| IAC-08 | Guardrails and invocation logging as code | P2 | - | Yes | sdk-and-cdk.md |
| IAC-09 | DLQ / buffering and reserved concurrency | P2 | - | Yes | sdk-and-cdk.md |
| IAC-10 | Policy-as-code and diff in CI | P2 | - | Yes | sdk-and-cdk.md |
| IAC-11 | Alpha constructs pinned; stack hygiene | P2 | - | Yes | sdk-and-cdk.md |
| IAC-12 | Capacity and quotas documented | P1 | - | Yes (record) | sdk-and-cdk.md |
| IAC-13 | Log retention set explicitly | P2 | - | Yes | sdk-and-cdk.md |
| AGT-11 | The framework's loop, call and time limits are set explicitly and deliberately | P1 | - | Yes (record) | agent-frameworks.md |
| AGT-12 | Permission modes and allow-lists restrict rather than merely auto-approve | P1 | a blanket-approve mode runs with production credentials or on untrusted input | Yes (record); No when P0 | agent-frameworks.md |
| AGT-13 | Human-in-the-loop and agent state are durable and per user | P1 | - | Yes (record) | agent-frameworks.md |
| AIG-01 | Dependencies are real, intended and necessary | P1 | an unverified name is installed by a build or deploy pipeline that holds production credentials | Yes (record); No when P0 | ai-generated-code.md |
| AIG-02 | SDK calls, parameters and model ids match the pinned versions and current provider docs | P1 | - | Yes (record) | ai-generated-code.md |
| AIG-03 | Placeholder and unfinished code is not on a release path | P1 | the stub sits on a security, payment or data-protection path | Yes (record); No when P0 | ai-generated-code.md |
| AIG-04 | Tests give real evidence | P1 | - | Yes (record) | ai-generated-code.md |
| AIG-05 | No secrets, real endpoints or credentials copied into code, examples, tests or notebooks | P0 | secrets; P1 otherwise | No | ai-generated-code.md |
| AIG-06 | Permissions match what the code needs | P1 | wildcard actions and resources on production roles | Yes (record); No when P0 | ai-generated-code.md |
| AIG-07 | No incorrect assumptions about the existing architecture | P1 | - | Yes (record) | ai-generated-code.md |
| AIG-08 | No duplicate or dead implementations | P2 | - | Yes | ai-generated-code.md |
| AIG-09 | Error handling and input validation are present on every generated path, | P1 | - | Yes (record) | ai-generated-code.md |
| AIG-10 | Business logic was read, not assumed correct | P1 | output reaches a price, permission, deletion or external action | Yes (record); No when P0 | ai-generated-code.md |
| DOC-01 | Review thresholds are per field, not per document | P1 | - | Yes (record) | document-ai.md |
| DOC-02 | Deterministic business rules run after extraction | P1 | extracted values trigger payment or irreversible action | Yes (record); No when P0 | document-ai.md |
| DOC-03 | LLM-extracted values are grounded | P1 | - | Yes (record) | document-ai.md |
| DOC-04 | Auto-approved documents are sampled for audit | P2 | - | Yes | document-ai.md |
| DOC-05 | Size, page and format limits are enforced before the model call; | P1 | - | Yes (record) | document-ai.md |
| DOC-06 | Personal data in source documents is minimised and retention is defined | P1 | regulated data | Yes (record); No when P0 | document-ai.md |
| FLW-01 | A client-controlled value is not validated and authorized along its whole path | P1 | the unchecked value reaches storage, a shared record, a tool or an executor | Yes (record); No when P0 | flow-tracing.md |
| FLW-02 | Controls assumed from other modules were verified | P1 | - | Yes (record) | flow-tracing.md |
| FLW-03 | Model output reaches a decision or sink without validation on the path | P1 | model output drives a price, permission, deletion or external action | Yes (record); No when P0 | flow-tracing.md |
| FLW-04 | Capability graph is safe | P1 | one context combines untrusted input, sensitive access and an outbound channel | Yes (record); No when P0 | flow-tracing.md |
| FLW-05 | Interfaces are consistent across modules | P2 | - | Yes | flow-tracing.md |
| FLW-06 | Shared or cached data written by one user's request cannot be silently overwritten or read by another | P2 | - | Yes | flow-tracing.md |
| GEN-01 | Architecture and responsibilities are sound enough to review | P1 | a boundary lets one user act on another's data | Yes (record); No when P0 | general-review.md |
| GEN-02 | Correctness of the main logic | P1 | - | Yes (record) | general-review.md |
| GEN-03 | API contracts and input validation | P1 | validation gaps reach storage keys, queries, files or commands | Yes (record); No when P0 | general-review.md |
| GEN-04 | Authentication and authorization are enforced on every route and job that touches user data, | P0 | always | No | general-review.md |
| GEN-05 | Database and data integrity | P1 | - | Yes (record) | general-review.md |
| GEN-06 | Error handling | P1 | - | Yes (record) | general-review.md |
| GEN-07 | Dependency management | P1 | - | Yes (record) | general-review.md |
| GEN-08 | Configuration and secret management | P0 | secrets; P1 otherwise | No | general-review.md |
| GEN-09 | Performance and scalability | P2 | - | Yes | general-review.md |
| GEN-10 | Tests give real evidence | P1 | - | Yes (record) | general-review.md |
| GEN-11 | Logging and observability | P1 | - | Yes (record) | general-review.md |
| GEN-12 | Deployment and infrastructure fit | P1 | - | Yes (record) | general-review.md |
| MCP-01 | The server accepts only tokens issued for itself and never forwards client tokens to upstream services ("token passthrough") | P0 | always | No | mcp.md |
| MCP-02 | Server-side state handles (cart, workflow, session ids) are random, expiring and bound to the user identity from the token | P1 | a handle grants access to another user's state | Yes (record); No when P0 | mcp.md |
| MCP-03 | Transport is secured | P1 | a remote server without authentication | Yes (record); No when P0 | mcp.md |
| MCP-04 | Tool inputs are validated and authorized inside the server | P0 | always | No | mcp.md |
| MCP-05 | Clients treat tool descriptions, annotations and outputs as untrusted | P1 | - | Yes (record) | mcp.md |
| MCP-06 | Tool implementation matches its description and schema | P1 | - | Yes (record) | mcp.md |
| MCP-07 | Operational readiness | P1 | - | Yes (record) | mcp.md |
| MCP-08 | Authorization flow is correct where OAuth is used | P1 | - | Yes (record) | mcp.md |
| SQL-01 | The model's queries run under a dedicated read-only database role limited to approved schemas or views, | P0 | always | No | text-to-sql.md |
| SQL-02 | Generated SQL is parsed and allow-listed before execution: | P0 | always | No | text-to-sql.md |
| SQL-03 | Row and tenant authorization is enforced server-side | P0 | data is multi-tenant or per-user | No | text-to-sql.md |
| SQL-04 | Execution has limits: | P1 | - | Yes (record) | text-to-sql.md |
| SQL-05 | The model sees a curated schema or semantic layer, | P1 | - | Yes (record) | text-to-sql.md |
| SQL-06 | Query results are treated as untrusted when fed back to the model | P1 | - | Yes (record) | text-to-sql.md |
| SQL-07 | Generated SQL and the requesting user identity are logged | P2 | - | Yes | text-to-sql.md |
| VML-01 | Model artifacts are loaded safely | P0 | always | No | vision-and-ml.md |
| VML-02 | Models are versioned and pinned | P1 | - | Yes (record) | vision-and-ml.md |
| VML-03 | Inference inputs are validated and resource-limited | P1 | - | Yes (record) | vision-and-ml.md |
| VML-04 | Preprocessing and postprocessing are identical in training and serving | P1 | - | Yes (record) | vision-and-ml.md |
| VML-05 | The model is evaluated before it ships | P1 | - | Yes (record) | vision-and-ml.md |
| VML-06 | Monitoring exists for drift and decay | P2 | - | Yes | vision-and-ml.md |
| VML-07 | Training and fine-tuning data have provenance | P1 | regulated or personal data | Yes (record); No when P0 | vision-and-ml.md |
| VML-08 | Serving is reliable and cost-aware | P1 | - | Yes (record) | vision-and-ml.md |
| VOI-01 | A latency budget exists and is measured per stage | P1 | - | Yes (record) | voice-realtime.md |
| VOI-02 | Barge-in is handled | P1 | - | Yes (record) | voice-realtime.md |
| VOI-03 | Sessions have limits and recovery | P1 | - | Yes (record) | voice-realtime.md |
| VOI-04 | Audio and transcripts are untrusted input | P1 | the agent has tools or sensitive data | Yes (record); No when P0 | voice-realtime.md |
| VOI-05 | Consent, disclosure and retention are handled | P1 | outbound calling or recording without consent | Yes (record); No when P0 | voice-realtime.md |
| VOI-06 | Browser clients never hold long-lived provider keys | P2 | - | Yes | voice-realtime.md |

## Severity versus confidence

These are two different things, and keeping them apart is what stops the scanner and the reviewer from disagreeing:

- **Severity** is a property of the check: how bad it is if the problem is real. It always comes from this table (escalated only by the "Becomes P0 when" condition).
- **Confidence** is a property of the evidence: how sure we are that the problem is real in this code (`confirmed`, `likely`, `lead`). A scanner hit is a `lead` until you open the code and confirm it.

So a scanner hit for `eval()` near model output is reported as **P0, lead** - never "P1 because we are unsure".
