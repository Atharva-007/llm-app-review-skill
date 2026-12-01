# Technical Debt Register - AI / LLM components

Purpose: shortcuts taken to deliver faster are acceptable **when they are written down here**. Each entry is visible (this file + a `TECH-DEBT(ID)` code marker), bounded (trigger or review-by date), and mitigated (interim control). **P0 items are never logged as debt - fix them.**

How to use
1. Add an entry when you knowingly defer something (a review finding, or your own decision).
2. Add the marker at the code site: `# TECH-DEBT(LLM-007): <short reason>. See docs/TECH_DEBT.md`
3. Review this file at each release and monthly. Repay entries whose trigger has fired or whose review-by date has passed, or renew them explicitly with a reason.

## Open items
| ID | Title | Area | Check | What we are NOT doing | Why acceptable now | Risk if it bites (impact / likelihood) | Interim mitigation | Repay when (measurable trigger) | Owner | Logged | Review by | Code marker |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| LLM-001 | Fixed-size chunking | RAG | RAG-04 | Structure-aware chunking | Corpus is 300 short FAQs; recall@5 = 0.9 on golden set | Medium / Low | Golden set run before release | Corpus > 2k docs or recall@5 < 0.8 | @owner | YYYY-MM-DD | YYYY-MM-DD | `ingest.py:42` |
| LLM-002 | Single model, no failover | REL | REL-06 | Secondary model/region | Internal tool, 50 users, outage tolerable for hours | Medium / Medium | Friendly error + retry message; status page link | Customer-facing launch or SLA commitment | @owner | YYYY-MM-DD | YYYY-MM-DD | `gateway.py:15` |

## Closed items
(Closed entries do not need a code marker; the scanner only checks open items.)

| ID | Title | Closed | How resolved | PR/commit |
|---|---|---|---|---|

## Field guide
- **Area:** PRM, RAG, REL, GOV, SDK, IAC.
- **Check:** ID from the review checklist so the entry traces to a standard.
- **Repay when:** must be measurable ("> 100 DAU", "before processing customer PII", "before second tenant", "2026-Q1 release"). "Later" is not a trigger.
- **Interim mitigation:** the thing that keeps the risk tolerable until repayment. If there is none, reconsider whether this is acceptable debt.
- **Time limits:** Pilot items - review within ~60 days. Production exceptions - <= 90 days with a named approver.
