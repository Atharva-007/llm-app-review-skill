# Report, severity, and the SHIP / DON'T SHIP verdict

Contents: finding format - statuses - severity rules - stage from evidence - verdict table - report structure - machine-readable block

## Finding format

Each finding: **title; severity; status; file:line; component/function; evidence (what the code does, with the traced path); why it matters; impact; remediation (smallest fix that retires the risk, plus the proper fix if different); assumptions.** One root cause = one finding. Generic advice with no specific code behind it is not a finding. A missing feature is a finding only when a requirement or established expectation calls for it.

## Statuses

- **Confirmed** - you traced it in the code or verified it from an authoritative source.
- **Potential - needs verification** - strong signal, one link not proven; say exactly what would prove or refute it. Scanner hits start here at best.
- **Missing information** - you could not judge it because the code, config or service was not available.
- **Recommendation** - improvement without a present defect.
- **Accepted risk** - recorded in the debt register with owner, mitigation, trigger and review-by date. Never for a confirmed Critical.

## Severity (impact x exploitability)

- **Critical:** confirmed, exploitable, serious impact: live secret exposure, code execution from untrusted input, cross-user data exposure or modification, unauthenticated destructive or costly action, irreversible action without approval enforced in code.
- **High:** serious impact but needs a condition you could not confirm, or confirmed with limited reach; or a likely production failure (unbounded loop on a user path, missing auth on a sensitive read).
- **Medium:** reliability, quality or hardening gap that will hurt in production.
- **Low:** improvement or hygiene. **Informational:** observation, no action required.

**Keep severity consistent between reviews.** Decide it in this order: (1) Is the defect itself present in the code you read? An `eval()`/`exec()`, a `pickle`/`torch.load`/`yaml.load` of data the program does not itself produce, a shell call on text from a model or a user, or an unauthenticated route that spends money is a **Confirmed** defect at that line, even when you cannot tell who can write the input; what you cannot see changes the *reach*, not whether the defect exists. (2) Reach shown (untrusted caller, public route, shared writable input) = **Critical** when the effect is code execution, cross-user access or an irreversible action. (3) Reach not shown (a local file, a mount whose permissions you cannot see) = **High, Confirmed defect, reach unverified**. Say which one you used. Do not rate the same pattern Critical in one place and Potential in another.

**Choosing the verdict.** (a) Any Confirmed Critical, or any Confirmed High at pilot or production = **DON'T SHIP**. (b) No Confirmed blocker, but a Potential Critical/High that one named fact would settle = **INSUFFICIENT EVIDENCE**, listing exactly those facts. (c) Neither = **SHIP**, with the residual risks.

Mapping from `checks-index.md`: a confirmed P0 = Critical (High if reach is limited); a P0 not yet confirmed stays "Critical or High, Potential" until settled; P1 = Medium (High when the escalation condition holds); P2 = Low.

## Stage from evidence

Do not accept the author's label. Review as **Prototype** only if all of these are evidenced: no internet-reachable or shared endpoint (access limited to the developer or an internal demo audience), synthetic or non-personal data only, no real or production credentials, and an intended use that is demonstration. If exposure, data, credentials or intended use goes beyond that - public URL, customer or employee data, live API keys or IAM roles, real users - review as **Pilot/MVP** (real users or data, easy rollback) or **Production** (customer-facing, SLA expectations). State which evidence set the stage. If you cannot tell, assume Pilot and say so.

## Verdict table

A confirmed Critical finding blocks release at every stage and cannot be waived or accepted by an approver; the path to SHIP is to fix it and re-review.

| Condition | Prototype | Pilot / MVP | Production |
|---|---|---|---|
| Confirmed Critical | DON'T SHIP | DON'T SHIP | DON'T SHIP |
| Confirmed High | SHIP with recorded risk only if the prototype test above holds and the High does not affect the stated intended use; else treat as Pilot | DON'T SHIP unless fixed or a time-boxed exception with an owner | DON'T SHIP unless fixed or a time-boxed exception with a named approver |
| Potential risk needing verification | listed, does not block | listed; blocks only if the impact would be Critical and verification is cheap | blocks until verified or accepted by a named approver (never a Critical) |
| Production-only requirements (SLA, failover, CI evals, formal system card) | not required unless needed for the intended use | recorded as debt | required or time-boxed exception |
| Accepted risk | allowed if recorded | allowed if recorded with owner, trigger, date | time-boxed, approver named |
| Missing information | INSUFFICIENT EVIDENCE if it prevents judging a Critical-class risk; otherwise SHIP with limits stated | same | same |

Verdict words:
- **SHIP** - no unresolved issue exceeds the release criteria for the stage. It never means "risk-free"; list the residual risks and limits.
- **DON'T SHIP** - name each blocker, the criterion it breaks, and what must change.
- **INSUFFICIENT EVIDENCE** - say what is missing and what evidence would allow a verdict. Do not present an unsupported verdict as confirmed.

## Report structure (generated: `render_report.py` builds `docs/ai-reviews/YYYY-MM-DD-<scope>.md` and `.html` from `review.json`; see `report-schema.md`)
The section list below is produced automatically in this order; the machine-readable block at the end is generated from the same findings, so it cannot disagree with the body. Write by hand only as the fallback described in SKILL.md.

1. Executive summary (verdict, top risks, stage and depth)
2. Project detection (type(s), components, languages, models, data, integrations, deployment evidence, review categories, unknowns)
3. Review scope and limits (what was and was not reviewed or accessible)
4. Critical and High findings
5. Other findings (Medium, Low, Informational)
6. AI-specific review (only the areas that apply: LLM/RAG/agents/MCP/ML/vision)
7. Testing and validation (what tests exist, what was actually run - usually nothing, since this review is static - what was not tested)
8. Production readiness (security, reliability, maintainability, deployment)
9. Remediation priorities (ordered, with effort)
10. Final verdict
Plus: scanner leads (reported / confirmed / dismissed and why), what is solid, debt-register block, and the machine-readable findings block. Omit sections that do not apply instead of padding them.

## Machine-readable findings block

End the report with one fenced `json` block so tools and CI can read it:

```json
{"review": {"date": "YYYY-MM-DD", "scope": "...", "stage": "prototype|pilot|production", "depth": "quick|standard|deep",
            "detected_types": ["rag"], "verdict": "SHIP|DON'T SHIP|INSUFFICIENT EVIDENCE"},
 "findings": [{"id": "F1", "check": "RAG-01", "severity": "Critical", "status": "Confirmed", "file": "app/x.py", "line": 12,
               "title": "...", "remediation": "..."}]}
```
