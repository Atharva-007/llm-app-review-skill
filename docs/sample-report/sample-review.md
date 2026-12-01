# AI Application Review - hybrid monorepo (web, agent API, ingestion, MCP server)

| Date | Scope | Stage | Depth | Reviewer |
|---|---|---|---|---|
| 2026-11-26 | whole repository: api/, web/, ingest/, mcp/ | pilot | standard | Claude |

## 1. Executive summary

> **Verdict: DON'T SHIP**
>
> Two confirmed Critical issues block the pilot at every stage: any caller can read or write another user's conversation because identity comes from the request body, and model output is rendered as raw HTML. Fix F1-F4, then re-review.

**Stage set by:** developer says pilot with 3 customers (real users and data); api/Dockerfile binds 0.0.0.0, so the API is built to be reachable; ingest/run.py indexes customer ticket bodies and emails

**Release blockers**

1. **F1** (Critical, Confirmed): No authentication; client-supplied userId keys per-user memory (cross-user read and write) (`api/main.py:13`)
2. **F2** (Critical, Confirmed): Model output rendered as unsanitised HTML via marked and dangerouslySetInnerHTML (`web/app/page.tsx:11`)
3. **F3** (High, Confirmed): No spend guardrail, rate limit or history bound on an unauthenticated paid endpoint (`api/main.py:14`)
4. **F4** (High, Confirmed): The agent's only tool is a stub that returns ok; no system prompt or don't-know path (`api/main.py:26`)

**What would change this verdict**

- authentication that derives the user server-side and keys memory by it
- sanitised rendering of model output

**Residual risks**

- tenant scoping of the vector index (F5) must be settled before any customer data is indexed

**Findings by severity**

| Severity | Confirmed | Potential | Other |
|---|---|---|---|
| Critical | 2 | 0 | 0 |
| High | 2 | 1 | 0 |
| Medium | 2 | 0 | 0 |
| Low | 0 | 0 | 0 |
| Informational | 1 | 0 | 0 |

**Findings at a glance**

| ID | Severity | Status | Finding | Location | Check | Effort |
|---|---|---|---|---|---|---|
| F1 | Critical | Confirmed | No authentication; client-supplied userId keys per-user memory (cross-user read and write) | `api/main.py:13` | GEN-04, FLW-01, FLW-06 | 0.5 day |
| F2 | Critical | Confirmed | Model output rendered as unsanitised HTML via marked and dangerouslySetInnerHTML | `web/app/page.tsx:11` | GOV-04, PRM-04 | 1 hour |
| F3 | High | Confirmed | No spend guardrail, rate limit or history bound on an unauthenticated paid endpoint | `api/main.py:14` | REL-11, PRM-12 | 0.5 day |
| F4 | High | Confirmed | The agent's only tool is a stub that returns ok; no system prompt or don't-know path | `api/main.py:26` | AIG-03, PRM-09 | 1-2 days |
| F5 | High | Potential | Vector index has no tenant scoping; customer PII in one shared collection | `ingest/run.py:10` | RAG-01, RAG-13 | 1 day |
| F6 | Medium | Confirmed | Loop exhaustion or a non-text block raises; a mid-loop failure permanently corrupts a user's memory | `api/main.py:22` | GEN-06 | 0.5 day |
| F7 | Medium | Confirmed | No logging, usage capture, tests, evals or debt register | `api/main.py:17` | REL-10, SDK-07, REL-15, GOV-12 | 1-2 days |
| F13 | Informational | Confirmed | MCP server is allow-listed and stdio-only; add authentication if it is ever exposed over HTTP | `mcp/server.py:16` | MCP-03 | - |

## 2. Project detection

Hybrid project: agent API, RAG ingestion, MCP server and AI front end. Detected by detect_project.py and confirmed by reading every file.

| Component | Type | Stack | Evidence |
|---|---|---|---|
| api | agent | Python, FastAPI, Anthropic SDK 0.40.0 | api/main.py tool loop capped at 6 iterations |
| ingest | rag | Chroma, OpenAI embeddings | ingest/run.py |
| mcp | mcp | FastMCP, mcp 1.2.0 | mcp/server.py |
| web | ai_frontend | Next.js 14, React 18, marked | web/app/page.tsx, web/lib/api.ts |

- **Models and AI services:** claude-sonnet-4-5-20250929 (hard-coded); text-embedding-3-small
- **Deployment:** api/Dockerfile only; no IaC, CI or compose file
- **Review references applied:** general-review; ai-generated-code; agents-and-tools; flow-tracing; rag; mcp; stack-typescript
- **Could not verify:** runtime behaviour and deployed configuration

## 3. Review scope and limits

**Reviewed**

- 10 files in api/, web/, ingest/, mcp/ (static review, nothing run)

**Not reviewed or not accessible**

- retrieval/query code (none in tree)
- gateway or auth in front of the API
- IAM, secrets management, deployed configuration
- the real order backend

**Assumptions**

- if an authenticating gateway exists outside this repo, F1 and F3 would narrow; nothing in the repo shows one

## 4. Critical and High findings

### F1 - Critical - Confirmed: No authentication; client-supplied userId keys per-user memory (cross-user read and write)

`api/main.py:13` | Check GEN-04, FLW-01, FLW-06 | Component api | Effort 0.5 day

- **Evidence:**
  - /agent takes body: dict and has no auth dependency or middleware in the file
  - uid = body["userId"] is used directly as the key into the module-level MEMORY dict (api/main.py:14)
  - web/lib/api.ts:2 sends userId read from localStorage, which the user can edit
- **Path traced:** unauthenticated request -> chosen userId -> another user's message list is loaded, extended and sent to the model -> answer returned
- **Impact:** Any caller can read other users' conversation content (the model will quote or summarise it) and inject messages into another user's history: cross-customer data exposure in a 3-customer pilot.
- **Fix:** Authenticate (JWT or session), derive the user and tenant from the verified token, ignore any userId in the body, and key memory by the verified identity.
- **Assumptions:** No authenticating gateway exists in front of the API.

### F2 - Critical - Confirmed: Model output rendered as unsanitised HTML via marked and dangerouslySetInnerHTML

`web/app/page.tsx:11` | Check GOV-04, PRM-04 | Component web | Effort 1 hour

- **Evidence:**
  - dangerouslySetInnerHTML={{ __html: marked(answer) }}; marked does not sanitise
  - answer comes straight from the model and is steerable by user input and any poisoned content (including another user's injected history via F1)
- **Impact:** Stored or reflected XSS: script-bearing HTML in the answer can steal the session and the localStorage identity.
- **Fix:** Sanitise with DOMPurify or render with a Markdown component that does not emit raw HTML.

### F3 - High - Confirmed: No spend guardrail, rate limit or history bound on an unauthenticated paid endpoint

`api/main.py:14` | Check REL-11, PRM-12 | Component api | Effort 0.5 day

- **Evidence:**
  - MEMORY is an in-process dict that only grows (no trim, TTL or per-user cap)
  - each request makes up to 6 paid calls with the full history resent
  - no rate limit, budget or usage logging (response.usage is never read)
- **Impact:** An unauthenticated caller can drive unbounded cost and memory use; reach is limited to 6 calls per request, so High rather than Critical.
- **Fix:** After authentication (F1): per-user rate limit, max-history or token window, daily budget cap or alert, and token usage logging.

### F4 - High - Confirmed: The agent's only tool is a stub that returns ok; no system prompt or don't-know path

`api/main.py:26` | Check AIG-03, PRM-09 | Component api | Effort 1-2 days

- **Evidence:**
  - run_tools returns content "ok" for every tool call and never calls get_order
  - no system prompt, refusal or don't-know path
- **Impact:** A customer asking about an order gets answers the model invents from the tool result "ok": silent wrong output on a customer-facing path.
- **Fix:** Implement get_order as an authenticated lookup scoped to the caller, validate order_id, and add a system prompt with a grounded-answer and "I don't know" rule.

### F5 - High - Potential: Vector index has no tenant scoping; customer PII in one shared collection

`ingest/run.py:10` | Check RAG-01, RAG-13 | Component ingest | Effort 1 day

- **Impact:** Once retrieval is wired up, customers' tickets can leak across the three pilot customers and PII is embedded and sent to a third party.
- **Fix:** Store a tenant_id set from the authenticated source, enforce it as a mandatory filter inside the retrieval function, and decide whether to index PII at all.
- **To verify:** No retrieval code exists in this tree. Confirm how the query side will filter: the data model stores only customer_email, so a server-side tenant filter is not possible as built.

## 5. Other findings

### F6 - Medium - Confirmed: Loop exhaustion or a non-text block raises; a mid-loop failure permanently corrupts a user's memory

`api/main.py:22` | Check GEN-06 | Component api | Effort 0.5 day

- **Evidence:**
  - r.content[0].text raises when the loop runs all 6 iterations still in tool_use or the first block is not text
  - an exception mid-loop leaves a tool_use message with no tool_result in MEMORY; the API then rejects that user's history on every later call
- **Fix:** Append the assistant turn and its tool results together, return a friendly fallback when the loop is exhausted, and find the text block by type.

### F7 - Medium - Confirmed: No logging, usage capture, tests, evals or debt register

`api/main.py:17` | Check REL-10, SDK-07, REL-15, GOV-12 | Component api | Effort 1-2 days

- **Evidence:**
  - no logging anywhere and response.usage is never read
  - no tests or golden set; no docs/TECH_DEBT.md
- **Fix:** Record as pilot debt with a minimum of structured per-call logs and a small golden set.

**Low and informational**

- **F13** (Informational, Confirmed) MCP server is allow-listed and stdio-only; add authentication if it is ever exposed over HTTP (`mcp/server.py:16`, MCP-03). Evidence: one tool, get_setting, reads from a fixed allow-list and raises on anything else; default transport is stdio, so it is not network-exposed.

## 6. AI-specific review

**Agent**
- Solid: loop bounded at 6 steps with 30 s timeouts and an 800-token cap
- Risks: memory shared in one process and keyed by client input (F1)
- Risks: the only tool is a stub (F4)

**RAG**
- Solid: ingestion is idempotent (upsert by ticket id)
- Risks: no tenant scoping and no query side (F5)

**MCP**
- Solid: strict allow-list; sound for stdio use (F13)

## 7. Testing and validation

- **Existing tests:** none (no tests, evals or CI)
- **Run in this review:** none - static review only
- **Not tested:** authentication and cross-user isolation; XSS payload rendering; load and cost behaviour
- **Recommended runtime tests:** cross-user isolation test after F1 is fixed; golden set of 20 order questions

## 8. Production readiness

| Area | Status | Note |
|---|---|---|
| Security | FAIL | F1, F2, F5 |
| Reliability | WARN | timeouts set; no rate limit, budget or error handling (F3, F6) |
| Maintainability | WARN | no tests, docs or debt register (F7) |
| Deployment | UNKNOWN | only a Dockerfile; runtime config not seen |

## 9. Remediation priorities

| # | Fixes | Action | Effort |
|---|---|---|---|
| 1 | F1 | Add authentication and derive identity server-side | 0.5 day |
| 2 | F2 | Sanitise rendered output | 1 hour |
| 3 | F3 | Rate limit, history window, spend cap, usage logs | 0.5 day |
| 4 | F4 | Implement an authorised get_order plus a system prompt | 1-2 days |
| 5 | F5 | Tenant scoping for the index and a data-boundary decision | 1 day |

## 10. Final verdict

**DON'T SHIP** (stage: pilot). Two confirmed Critical issues block the pilot at every stage: any caller can read or write another user's conversation because identity comes from the request body, and model output is rendered as raw HTML. Fix F1-F4, then re-review.

## Scanner leads

Reported 6, confirmed 6, dismissed 0. The scanner found none of the Critical issues; they came from reading the code across files.

## What is solid

- client and call timeouts are set and the loop is capped
- exact dependency versions
- the MCP tool uses a strict allow-list
- ingestion uses upsert, so reruns do not duplicate rows

## Debt register entries (accepted items only; never Critical)

| ID | Title | Check | Risk if it bites | Interim mitigation | Repay when | Owner | Review by |
|---|---|---|---|---|---|---|---|
| LLM-001 | Hard-coded model id and unset temperature | PRM-07 | silent behaviour change on a model update | pin dated id | first model change | API lead | 2027-01-15 |

## Findings (machine-readable, generated from the same data)

```json
{"review": {"verdict": "DON'T SHIP", "stage": "pilot", "detected_types": ["agent", "rag", "mcp", "ai_frontend"]}, "findings": [
{"id": "F1", "check": "GEN-04, FLW-01, FLW-06", "severity": "Critical", "status": "Confirmed", "file": "api/main.py", "line": 13, "title": "No authentication; client-supplied userId keys per-user memory (cross-user read and write)"},
{"id": "F2", "check": "GOV-04, PRM-04", "severity": "Critical", "status": "Confirmed", "file": "web/app/page.tsx", "line": 11, "title": "Model output rendered as unsanitised HTML via marked and dangerouslySetInnerHTML"},
{"id": "F3", "check": "REL-11, PRM-12", "severity": "High", "status": "Confirmed", "file": "api/main.py", "line": 14, "title": "No spend guardrail, rate limit or history bound on an unauthenticated paid endpoint"},
{"id": "F4", "check": "AIG-03, PRM-09", "severity": "High", "status": "Confirmed", "file": "api/main.py", "line": 26, "title": "The agent's only tool is a stub that returns ok; no system prompt or don't-know path"},
{"id": "F5", "check": "RAG-01, RAG-13", "severity": "High", "status": "Potential", "file": "ingest/run.py", "line": 10, "title": "Vector index has no tenant scoping; customer PII in one shared collection"},
{"id": "F6", "check": "GEN-06", "severity": "Medium", "status": "Confirmed", "file": "api/main.py", "line": 22, "title": "Loop exhaustion or a non-text block raises; a mid-loop failure permanently corrupts a user's memory"},
{"id": "F7", "check": "REL-10, SDK-07, REL-15, GOV-12", "severity": "Medium", "status": "Confirmed", "file": "api/main.py", "line": 17, "title": "No logging, usage capture, tests, evals or debt register"},
{"id": "F13", "check": "MCP-03", "severity": "Informational", "status": "Confirmed", "file": "mcp/server.py", "line": 16, "title": "MCP server is allow-listed and stdio-only; add authentication if it is ever exposed over HTTP"}
]}
```
