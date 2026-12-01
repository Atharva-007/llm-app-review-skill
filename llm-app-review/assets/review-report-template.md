# AI Application Review - <project / PR / scope>

**Date:** <YYYY-MM-DD> | **Reviewer:** <name or "Claude"> | **Depth:** Quick / Standard / Deep | **Stage:** Prototype / Pilot-MVP / Production (set by: <evidence: exposure, data, credentials, intended use>)
**Reviewed:** <paths / PR> | **Not reviewed:** <IaC, config, prompt files, services, runtime behaviour ...>

## 1. Executive summary
**Verdict: SHIP / DON'T SHIP / INSUFFICIENT EVIDENCE** - <2-4 lines: deciding factors; name each Critical/High blocker>.
Top risks: <1-3 bullets>. Residual risks if SHIP: <bullets>.

## 2. Project detection
Type(s): <primary + other components, confidence, evidence files> | Hybrid: yes/no
Components: <root - role - language/framework - AI services/models - data stores - deployment evidence>
Review categories applied: <references used> | Unknown/unclassified components: <list or none> | Could not verify: <list>

## 3. Review scope and limits
Reviewed: <...>. Not accessible / not reviewed: <...>. Assumptions: <each assumption that affects severity or verdict>.

## 4. Critical and High findings
### [F1] <title> - Critical, Confirmed - `file:line` (<component>)
**Evidence:** <what the code does; traced path source -> sink>
**Why it matters / impact:** <...>
**Remediation:** <smallest fix; snippet if short> (proper fix: <...>)
**Assumptions:** <or none>

## 5. Other findings
- [F5] Medium, Confirmed - `file:line` - <one or two lines + fix>
- [F6] Low, Potential - needs verification: <what would settle it>
- Informational: <...>

## 6. AI-specific review
<Only the areas that apply: LLM/prompts, RAG, agents/tools, MCP, vision/ML, voice, document AI, text-to-SQL. For each: what was reviewed, what is solid, what is risky. AI-generated-code observations: pattern leads dismissed/confirmed, semantic and cross-file issues, items needing external verification.>

## 7. Testing and validation
Existing tests found: <what, where, what they cover>. Run in this review: <usually "none - static review">. Not tested: <list>. Recommended runtime tests: <e.g. injection probes, golden-set eval, load test>.

## 8. Production readiness
Security: <...> | Reliability: <...> | Maintainability: <...> | Deployment/operations: <...> | Cost controls: <...>

## 9. Remediation priorities
1. <fix - why first - rough effort>
2. ...

## 10. Final verdict
**SHIP / DON'T SHIP / INSUFFICIENT EVIDENCE** - criteria applied for <stage>; blockers: <list>; what would change this verdict: <list>.

## Scanner leads
<N leads: M confirmed above, K dismissed - main reasons (e.g. "timeouts set on shared client in clients.py").>

## What's solid
- <2-4 bullets>

## Debt register entries (accepted items only; never Critical)
| ID | Title | Check | Risk if it bites | Interim mitigation | Repay when | Owner | Review by |
|---|---|---|---|---|---|---|---|

## Findings (machine-readable)
```json
{"review": {"date": "YYYY-MM-DD", "scope": "", "stage": "pilot", "depth": "standard", "detected_types": [], "verdict": "SHIP"},
 "findings": [{"id": "F1", "check": "GOV-04", "severity": "Critical", "status": "Confirmed", "file": "", "line": 0, "title": "", "remediation": ""}]}
```
