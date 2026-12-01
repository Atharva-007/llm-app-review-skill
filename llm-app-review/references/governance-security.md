# Governance and Security (GOV-xx)

Contents: scope and proportionality - data boundary - secrets - OWASP LLM Top 10 mapping - agency and tools - output handling - guardrails - logging - deletion and data-subject requests - change control - supply chain - lightweight governance artifacts - debt register protocol - checks GOV-01..14 - MVP shortcuts

## Proportionality for SMB

Governance here means a small number of cheap, real controls plus clear ownership - not a compliance programme. The goal: know what AI you run, what data it touches, who can change it, and what happens when it misbehaves. Frameworks such as NIST AI RMF, ISO/IEC 42001 and the EU AI Act are useful vocabularies if a customer or regulator asks; do not demand them of an MVP unless the user says they apply.

## Data boundary (P0)

For every LLM or embedding call, the team should be able to answer: *what data classes can reach this provider, in which region, under what retention and training terms?*

- Use provider endpoints/plans with contractual terms appropriate to the data (no training on your data, defined retention, DPA, region). Consumer-grade endpoints and personal API keys are not appropriate for customer or employee data.
- **Minimize**: send only the fields needed. Redact or tokenize PII before sending where possible (Microsoft Presidio, Azure AI Language PII detection, Amazon Comprehend PII, Bedrock Guardrails sensitive-information filters).
- Check residency/sovereignty requirements for the markets served (GDPR, India's DPDP Act, HIPAA, sector rules). If unsure, flag as "needs owner decision", not as compliant.
- Remember the data also lands in: logs, traces, vector indexes, evaluation datasets, analytics, and error trackers. Each needs the same scrutiny.

## Secrets (P0)

- No keys, tokens, connection strings or private keys in source, notebooks (`.ipynb` outputs too), config committed to git, container images, CI logs, prompts, or plaintext IaC environment variables.
- Prefer **identity over keys**: AWS IAM roles, Azure Managed Identity / workload identity, GCP service accounts. Where keys are unavoidable, load from Secrets Manager / Key Vault / Parameter Store at runtime.
- `.env` files are git-ignored; `.env.example` has placeholders only.
- **A leaked secret is compromised even after deletion** - recommend rotation and check git history. Do not echo the secret in the review.

## OWASP Top 10 for LLM Applications (2025) mapping

Use as a vocabulary and a coverage check; verify the current list at owasp.org when exact wording matters.

| OWASP item | Where it shows up in this skill |
|---|---|
| LLM01 Prompt injection | PRM-02, RAG-02, GOV-03, GOV-06, MMD-04, AGT-05 |
| LLM02 Sensitive information disclosure | GOV-02, GOV-05, GOV-13, RAG-01, RAG-13, MMD-03 |
| LLM03 Supply chain | GOV-10, SDK-01, RAG-11, AGT-04 |
| LLM04 Data and model poisoning | RAG-02, RAG-06, RAG-13, AGT-06 (who can write to the corpus or memory?) |
| LLM05 Improper output handling | PRM-04, GOV-04, AGT-07 |
| LLM06 Excessive agency | GOV-03, AGT-01, AGT-02, AGT-03 |
| LLM07 System prompt leakage | PRM-11 |
| LLM08 Vector and embedding weaknesses | RAG-01, RAG-11, RAG-05 |
| LLM09 Misinformation | RAG-03, RAG-09, REL-15, GOV-08, MMD-05 |
| LLM10 Unbounded consumption | REL-03, REL-11, GOV-14, PRM-12, AGT-08 |

OWASP also publishes a Top 10 for agentic applications; `agents-and-tools.md` covers it. Verify the current lists before quoting item names.

## Excessive agency: tools, agents and MCP (P0)

The model is an untrusted component that can be steered by any text it reads. Design as if it will occasionally do the worst thing its tools allow. `GOV-03` is the umbrella check; when the code has tools, agents or MCP servers, read `agents-and-tools.md` and report the specific AGT check instead of a generic GOV-03.

- **Least privilege per tool.** Read-only by default. Separate read and write tools. Scope credentials to the single task (a database user that can only `SELECT` from specific views; an API token limited to one resource).
- **Allow-list tools and validate arguments in code** (types, ranges, enums, allowed ids/paths/domains) - never trust model-generated arguments.
- **Human confirmation enforced in code** for irreversible, financial, external-facing or bulk actions (`AGT-01`).
- **Caller identity flows through** (`AGT-02`).
- **MCP servers / plugins / third-party tools** are supply chain and prompt text (`AGT-04`); avoid the lethal trifecta (`AGT-03`).
- Bound everything (`REL-03`, `AGT-08`).

## Improper output handling (P0)

Model output is untrusted input to the rest of the system.

- Never `eval`/`exec`, never run model-generated shell, never build SQL by concatenation (use parameterized queries and, for text-to-SQL, a read-only role against a restricted schema, with statement allow-listing and row/time limits).
- HTML/Markdown rendered to users: sanitize/encode; block markdown image or link URLs that could exfiltrate data to attacker-controlled hosts; allow-list domains.
- URLs the model proposes for the server to fetch: SSRF protections (allow-list, block internal ranges).
- File paths: canonicalize and confine to an allowed directory.

## Guardrails (P1)

Layer them; no single filter is sufficient: provider-side (Bedrock Guardrails, Azure AI Content Safety incl. prompt shields, OpenAI moderation, Llama Guard-class classifiers) **plus** app-side validation, **plus** least privilege. Test with a small adversarial set (injection attempts, jailbreak phrasing, PII-extraction, off-topic) as part of the golden set. Decide and document behaviour on block (message, logging, escalation).

## Logging hygiene (P1)

- Log metadata by default (ids, versions, token counts, latency, outcome). Log raw prompts/responses only when needed, sampled, redacted, access-controlled, and with a short retention.
- Prompt logs are a data store: apply the same classification and deletion obligations as the source data.
- Error handlers and APM tools capture request bodies by default in some stacks - check they are not shipping prompts or documents to a third party.

## Deletion and data-subject requests (GOV-13)

An LLM feature copies user data into places the main application's delete function does not know about: prompt/response logs, vector indexes, conversation history, agent memory, uploaded media and derived crops, evaluation datasets, caches, and provider-side storage (batch files, uploaded files, stored responses). When a user or customer asks for deletion (GDPR, India's DPDP Act, contract terms), every copy must go. Check there is a list of these stores and that the delete path reaches each one, or that retention is short enough to make it moot.

## Change control

Prompts, model IDs, parameters, retrieval settings and tool definitions change behaviour as much as code. Treat them as code: PR review, golden-set run, staged rollout or feature flag, rollback plan (previous prompt version / model id is one config change away). Keep a calendar of provider model deprecations with an owner.

## Supply chain (P1)

- Lock dependencies (`requirements.txt` with hashes or `uv.lock`/`poetry.lock`; NuGet lock files or central package management). Scan: `pip-audit`, `dotnet list package --vulnerable`, Dependabot/Renovate.
- AI-specific: no `trust_remote_code=True`, no loading pickles/unsafe-serialized models or indexes from untrusted sources, verify provenance of open-weight models and datasets, review prerelease AI packages (many are preview) and record them as debt.

## Lightweight governance artifacts (use the templates in `assets/`)

1. **AI system card / inventory entry** (`assets/ai-system-card.md`): one page per AI feature - owner, purpose, users, data classes, provider/model/region, risk level, human oversight, known limitations, eval evidence, last review date. This is what a customer security questionnaire or an auditor will ask for.
2. **Tech-debt register** (`assets/tech-debt-register.md`): the mechanism that makes "ship the MVP now" safe.
3. **Risk tiering in one line:** low (internal, advisory, reversible), medium (customer-facing, advisory), high (automated decisions or actions affecting people, money, safety, legal rights). High tier needs human review of outcomes and a named approver - flag it if the system looks like it belongs there but is treated as low.

## Debt register protocol

When reviewing, treat the register as part of the code:

- Does a register exist (`TECH_DEBT.md`, `docs/tech-debt*.md`, issue tracker label)? If not, that is `GOV-12` - create one from the template.
- Do code markers `TECH-DEBT(LLM-nnn)` have register entries, and do entries point at real code? The scanner reports orphans in both directions.
- Does each entry have: what is *not* being done, why that is acceptable now, impact if it bites, **interim mitigation**, **measurable repayment trigger**, owner, review-by date?
- Never accept a P0 as debt. If someone has logged a P0 as debt, say so plainly and move it to "fix now".
- Expired review-by dates or fired triggers: call them out.

## Checks

**GOV-01 (P0) Secrets management.** None in code/repo/notebooks/logs/images/IaC plaintext; identity preferred; leaked secrets rotated.

**GOV-02 (P0) Data boundary documented and respected.** Approved provider, region, retention/no-training terms; PII minimization/redaction.

**GOV-03 (P0) Excessive agency controlled.** Least-privilege, allow-listed tools; validated arguments; human approval for irreversible/external actions; user identity propagated.

**GOV-04 (P0) Output is never executed or injected raw.** No eval/exec/shell/SQL concat/raw HTML; URL and path allow-lists.

**GOV-05 (P1) Logging hygiene.** Redaction, retention, access control for prompt/response logs; no prompts in third-party error/APM tools by accident.

**GOV-06 (P1) Layered guardrails, tested.** Provider guardrail/moderation + app validation + adversarial cases in the golden set.

**GOV-07 (P1) AI system card exists** (owner, purpose, data classes, model/region, risk tier, oversight, limitations, last review).

**GOV-08 (P1) Transparency and human oversight.** Users know they interact with AI where it matters (some jurisdictions now require it - for example the EU AI Act's transparency duties; verify dates and scope before citing); AI-generated images marked where required; feedback and escalation path; human review for high-impact outcomes.

**GOV-09 (P1) Change control.** Prompt/model/param changes via PR + eval + rollback; deprecation calendar with an owner.

**GOV-10 (P1) Supply chain.** Pinned/locked deps, vulnerability scanning, vetted MCP/plugins, no `trust_remote_code`, no untrusted pickles.

**GOV-11 (P2) Reproducibility/audit trail.** Model id + prompt version + retrieved doc ids + tool calls retained as policy permits.

**GOV-12 (P1) Debt register exists and markers resolve to entries.** No P0 logged as debt; no expired entries.

**GOV-13 (P1; P0 for personal data of customers or employees) Deletion and data-subject requests reach every copy** - logs, indexes, history, memory, media, eval sets, caches, provider-side files.

**GOV-14 (P2) Abuse and unbounded-consumption controls.** AuthN on endpoints, per-user rate limits, input size limits, CAPTCHA/WAF for public endpoints.

## Acceptable MVP shortcuts (record them)

- AI system card as a half-page README section instead of a formal document (`GOV-07`).
- Provider-native guardrail with default policy and no custom tuning (`GOV-06`).
- Manual approval of prompt changes by one reviewer instead of an eval gate in CI (`GOV-09`).
- API key from a secret store instead of managed identity (`GOV-01`) - *never* a key in code.

**Not acceptable to defer:** GOV-01, GOV-02, GOV-03, GOV-04.
