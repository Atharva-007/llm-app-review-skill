# AI Application Review - hybrid monorepo (web, agent API, ingestion, MCP server) - summary

2026-11-26 | scope: whole repository: api/, web/, ingest/, mcp/ | stage: pilot | depth: standard

> **Verdict: DON'T SHIP**
>
> Two confirmed Critical issues block the pilot at every stage: any caller can read or write another user's conversation because identity comes from the request body, and model output is rendered as raw HTML. Fix F1-F4, then re-review.

**Release blockers**

1. **F1** (Critical): No authentication; client-supplied userId keys per-user memory (cross-user read and write) (`api/main.py:13`)
2. **F2** (Critical): Model output rendered as unsanitised HTML via marked and dangerouslySetInnerHTML (`web/app/page.tsx:11`)
3. **F3** (High): No spend guardrail, rate limit or history bound on an unauthenticated paid endpoint (`api/main.py:14`)
4. **F4** (High): The agent's only tool is a stub that returns ok; no system prompt or don't-know path (`api/main.py:26`)

| Critical | High | Medium | Low | Informational |
|---|---|---|---|---|
| 2 | 3 | 2 | 0 | 1 |

| ID | Severity | Status | Finding | Location |
|---|---|---|---|---|
| F1 | Critical | Confirmed | No authentication; client-supplied userId keys per-user memory (cross-user read and write) | `api/main.py:13` |
| F2 | Critical | Confirmed | Model output rendered as unsanitised HTML via marked and dangerouslySetInnerHTML | `web/app/page.tsx:11` |
| F3 | High | Confirmed | No spend guardrail, rate limit or history bound on an unauthenticated paid endpoint | `api/main.py:14` |
| F4 | High | Confirmed | The agent's only tool is a stub that returns ok; no system prompt or don't-know path | `api/main.py:26` |
| F5 | High | Potential | Vector index has no tenant scoping; customer PII in one shared collection | `ingest/run.py:10` |
| F6 | Medium | Confirmed | Loop exhaustion or a non-text block raises; a mid-loop failure permanently corrupts a user's memory | `api/main.py:22` |
| F7 | Medium | Confirmed | No logging, usage capture, tests, evals or debt register | `api/main.py:17` |
| F13 | Informational | Confirmed | MCP server is allow-listed and stdio-only; add authentication if it is ever exposed over HTTP | `mcp/server.py:16` |

**Fix in this order**

1. Add authentication and derive identity server-side (F1; 0.5 day)
2. Sanitise rendered output (F2; 1 hour)
3. Rate limit, history window, spend cap, usage logs (F3; 0.5 day)
4. Implement an authorised get_order plus a system prompt (F4; 1-2 days)
5. Tenant scoping for the index and a data-boundary decision (F5; 1 day)

Full report with evidence and fixes: `sample-review.md` (open `sample-review.html` for the filterable view).
