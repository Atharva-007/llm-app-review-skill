# General software review (applies to every project, including unknown AI architectures)

Contents: how to use - checks GEN-01..12 - minimum review when nothing is recognised

Use this file for every review. When project detection is Low-confidence or unknown, it is the base methodology: review the code that is actually there with these checks, add the AI references that fit what you see (prompts, retrieval, tools, media), name what you could not classify, and carry on. Do not stop to ask for the project type unless the answer would change the verdict.

## Minimum review when the project type is unknown

1. Find entry points, model/AI calls, data stores, external calls and secrets handling.
2. Trace one request and one background flow end to end (`flow-tracing.md`).
3. Apply the Tier-0 gates in SKILL.md and GEN-01..12.
4. List unknown components, what you inferred and what you could not verify.

## Checks

**GEN-01 (P1; P0 when a boundary lets one user act on another's data) Architecture and responsibilities are sound enough to review.** Clear module boundaries; business rules are not buried in prompts, handlers or the UI; shared state is explicit.

**GEN-02 (P1) Correctness of the main logic.** The code does what its requirement or contract says on the main path and obvious edge cases (empty, large, concurrent, repeated); pricing, quota and permission logic is read, not assumed.

**GEN-03 (P1; P0 when validation gaps reach storage keys, queries, files or commands) API contracts and input validation.** Types, ranges, sizes, enums and allowed values are enforced server-side; error responses do not leak internals.

**GEN-04 (P0) Authentication and authorization are enforced on every route and job that touches user data,** from the authenticated identity, not from client-supplied ids or flags.

**GEN-05 (P1) Database and data integrity.** Parameterized queries, transactions where needed, migrations match code, idempotent writes, no cross-tenant queries.

**GEN-06 (P1) Error handling.** No swallowed exceptions on important paths, typed errors, friendly failures, retries only where safe.

**GEN-07 (P1) Dependency management.** Pinned/locked versions, no unused heavy dependencies, vulnerable or abandoned packages flagged after verification.

**GEN-08 (P0 for secrets; P1 otherwise) Configuration and secret management.** Secrets from a secret store or identity, never in code, examples, images or logs; config validated at startup; no production defaults in dev files.

**GEN-09 (P2; P1 when it threatens availability) Performance and scalability.** N+1 and unbounded queries, blocking calls in async code, memory growth, concurrency limits, cache correctness.

**GEN-10 (P1) Tests give real evidence.** Tests exist for the risky logic and assert behaviour; what the tests cover and what was not run are stated. Absence of tests is a risk statement, not a defect by itself.

**GEN-11 (P1) Logging and observability.** Structured logs with request ids, no secrets or raw personal data, metrics and alerts for the failure modes that matter.

**GEN-12 (P1) Deployment and infrastructure fit.** Build and run configuration matches the code (timeouts, memory, concurrency, health checks), least-privilege roles, rollback path, environment separation.
