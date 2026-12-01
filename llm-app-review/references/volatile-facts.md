# Volatile facts (dated; verify before quoting)

Contents: how to use - facts table - not verified

These facts change faster than this skill. Each row says where it came from and how far it was checked. **Collected 2026-11-25 by research agents using search and a summarizing fetch tool - none was independently confirmed in the primary document by the skill's maintainers unless the status says so.** Do not state them as settled in a review; write "per <source>, verify" and re-check at the date of the review. Maintainers: re-review this file at least quarterly and on every provider or spec release.

| Topic | Fact as reported | Source | Status |
|---|---|---|---|
| MCP specification | Current version reported as 2026-07-28: core stateless (no initialize handshake or session id), Dynamic Client Registration deprecated in favour of Client ID Metadata Documents, Roots/Sampling/Logging deprecated | modelcontextprotocol.io/specification/2026-07-28 | Reported by research agent; not re-read |
| MCP security | Token passthrough is forbidden; audience validation (RFC 8707); PKCE; Origin validation on Streamable HTTP; tool-definition pinning is advisory | MCP authorization and security_best_practices pages | Reported; partly read |
| OWASP Top 10 for Agentic Applications (2026 edition, Dec 2025) | ASI01 Agent Goal Hijack, ASI02 Tool Misuse and Exploitation, ASI03 Identity and Privilege Abuse, ASI04 Agentic Supply Chain Vulnerabilities, ASI05 Unexpected Code Execution, ASI06 Memory and Context Poisoning, ASI07 Insecure Inter-Agent Communication, ASI08 Cascading Failures, ASI09 Human-Agent Trust Exploitation, ASI10 Rogue Agents | genai.owasp.org resource page (list names from a secondary blog) | SECONDARY - confirm against the OWASP document |
| OWASP LLM Top 10 (2025) | LLM01-LLM10 as mapped in `governance-security.md` | genai.owasp.org | Maintainer-known; confirm names before quoting |
| EU AI Act digital omnibus | Reported in force 27 July 2026: Annex III high-risk obligations moved to 2 Dec 2027, Annex I to 2 Aug 2028; new Art. 5 bans from 2 Dec 2026; Article 50 transparency applies from 2 Aug 2026, with generative systems already on the market having until 2 Dec 2026 for marking | artificialintelligenceact.eu explorer and law-firm commentary | SECONDARY - confirm in the Official Journal; not legal advice |
| NIST AI 600-1 | Generative AI Profile (July 2024, voluntary), 12 risk areas | nvlpubs.nist.gov | Only one risk name confirmed by the research pass; check the PDF |
| OpenTelemetry GenAI conventions | Still "Development" status (not stable); moved to the semantic-conventions-genai repository June 2026 | opentelemetry.io/docs/specs/semconv/gen-ai | Reported; pin the semconv version, keep prompt content capture opt-in |
| Hallucinated packages | At least ~5.2% (commercial) and ~21.7% (open models) of generated Python/JS packages hallucinated; 205,474 unique fake names in 576k samples | USENIX Security 2025, arXiv 2406.10279 | Abstract-level; secondary percentages (43% repeat, 19.7% overall) NOT confirmed |
| Insecure AI-generated code | Veracode 2025: insecure code in 45% of 80 tasks across 100+ LLMs; Georgetown CSET 2024: ~48% of snippets flagged by a model checker | Veracode report; cset.georgetown.edu | Reported; tool-defined labels, not proof of exploitability |
| Outdated API use | LLMs use deprecated APIs at measurable rates (ICSE 2025); no authoritative study on outdated model ids | arXiv 2406.09834 | Rates not retrieved; model-id claim is an inference |
| Vercel AI SDK | Current major reported as v7; renames listed in `stack-typescript.md` | ai-sdk.dev migration guides | Reported |
| Spring AI | 2.1.0 reported stable; property key changes in `stack-java-spring-ai.md` | docs.spring.io/spring-ai | One source still showed 2.0.x - confirm the pinned line |
| Anthropic / OpenAI SDK defaults | 10-minute default timeout, 2 retries (TypeScript); Python SDKs reported similar | SDK docs/repos | Reported; confirm per version |
| Realtime voice | 60-minute session cap (OpenAI realtime), per-audio-token pricing; US FCC treats AI voices as artificial under TCPA (2024) | OpenAI realtime docs; fcc.gov | Reported; verify current limits and prices |
| Model deprecations | Model ids are retired on provider schedules (one research run reported a Claude Sonnet 4.5 snapshot retiring 2026-11-30) | provider deprecation pages | Single unverified report - always check the provider's current list |

## Not verified at all
Per-minute prices of third-party voice services; specifics of Ragas, DeepEval, LangSmith, Braintrust and Phoenix; C2PA specification version; promptfoo code-scan-action, semgrep `ai/` rules and the owasp-security skill (not opened).
