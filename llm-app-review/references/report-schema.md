# Report data: review.json schema and how it becomes the report

Contents: why - workflow - schema - rules the validator enforces - tips for readable findings

## Why
Hand-written reports differ from run to run, are hard to scan, and carry a second, hand-made JSON block that can disagree with the body. Write the facts **once** as `review.json`; `scripts/render_report.py` validates the rules and produces the same structured Markdown and a self-contained HTML page every time (verdict banner, severity cards, at-a-glance table, filterable collapsible findings, print-friendly, light and dark). A complete example is `assets/review-example.json`.

## Workflow
1. Write `review.json` (in the reviewed repo's `docs/ai-reviews/` or the folder the user names) - facts only, concise strings.
2. Run `python scripts/render_report.py <review.json> --out <same folder> --name YYYY-MM-DD-<scope>` (any Python 3, standard library only; offline).
3. If it prints `ERROR:` lines, fix the JSON and rerun. Errors are rule violations (for example SHIP with a Confirmed Critical, a Confirmed finding with no evidence, a secret in the text). Warnings should be fixed when cheap.
4. Tell the user the output paths and give the verdict, blockers and counts in chat. Do not paste the whole report into chat. Outputs: `<name>.md` (full report: summary, at-a-glance table, findings with evidence and fixes, readiness, fix order, generated findings block), `<name>-summary.md` (one page), `<name>.html` (self-contained, works offline, light/dark, filterable and collapsible findings, print-friendly).
If Python is unavailable, write the Markdown by hand using `assets/review-report-template.md` and say that the validator was not run.

## Schema (all strings short; lists of short strings)
```
meta:      title, date, scope, reviewer?, depth (quick|standard|deep), stage (prototype|pilot|production),
           stage_evidence[], reviewed[], not_reviewed[], assumptions[]
verdict:   decision (SHIP|DON'T SHIP|INSUFFICIENT EVIDENCE), summary (<=120 words), blockers[] (finding ids),
           what_would_change[], residual_risks[], missing_evidence[] (required for INSUFFICIENT EVIDENCE),
           exceptions[] / prototype_basis (only when allowed, see rules)
detection: summary?, components[{root,type,stack,evidence}], models[], data[], integrations[], deployment[], references[], unknown[], not_verified[]
detected_types[]   (type names, for tools)
findings[]: id (F1..), title, severity (Critical|High|Medium|Low|Informational),
           status (Confirmed|Potential|Missing information|Recommendation|Accepted risk),
           check[] (check IDs), file, line (int), component, effort ("1 hour", "0.5 day"),
           evidence[] (what the code does), path (source -> sink), impact, remediation (smallest fix), proper_fix?, to_verify (Potential), assumptions?
ai_review[{area, solid[], risks[], notes[]}]    testing{existing, run, not_tested[], recommended[]}
readiness{security|reliability|maintainability|deployment|cost: {status: pass|warn|fail|unknown, note}}
remediation_plan[{order, findings[], action, effort}]    scanner{reported, confirmed, dismissed, notes}    solid[]    debt[{id,title,check,finding?,risk,mitigation,repay_when,owner,review_by}]
```
Omit whole sections that do not apply; the renderer leaves them out instead of padding.

## Rules the validator enforces (errors)
- Required fields; known severity, status, verdict, stage, depth words; unique finding ids; integer line numbers.
- **Confirmed** needs file and non-empty `evidence`; **Potential** needs `to_verify`; Critical/High need `remediation`.
- **SHIP** is rejected with any Confirmed Critical; with a Confirmed High at pilot or production it needs `verdict.exceptions` (finding, owner, expires).
- **DON'T SHIP** must list `blockers` that exist; **INSUFFICIENT EVIDENCE** must list `missing_evidence`.
- A Critical finding can never appear as accepted debt.
- No secret-looking value anywhere in the text (describe type and location only).
Warnings: empty `stage_evidence`, long summary, Medium without remediation, absolute paths, SHIP with an unresolved Potential Critical, scanner counts that do not add up (reported = confirmed + dismissed), and verbosity (more than 5 evidence items, more than 4 stage-evidence items, more than 6 bullets per AI-review area, more than 8 scope items). Low and Informational findings appear as one-line bullets in the Markdown (full detail stays in the HTML), so write their evidence and fix briefly.

## Tips for findings people can read
- Title = the defect in one line, specific ("Client-supplied userId keys per-user memory"), not a category ("Auth issues").
- `evidence` = 2-4 short facts with file:line; `path` only when the issue spans files; `impact` = who is hurt and how; `remediation` = what to change, first step first.
- One root cause = one finding; list affected locations in `evidence`.
- **Anchor `file`:line to the code that makes the problem real**, not to the README that mentions it. Cite the document in `evidence` ("README.md:1192 says both URLs have auth type NONE"). The validator warns when a High or Critical finding points at a documentation file.
- **A claim of absence names where you looked.** "No rate limit" is weak; "no rate limit, budget or alarm in core-api/, flavor-coach/, buildspec-dev.yaml or ops/ (searched for rate, quota, budget, throttle)" is checkable. If infrastructure is not in the repo, say the claim is about the repo only.
- **Quote constraints exactly.** If a comment says "do not add min_length=1", write that, not "min_length is forbidden"; a reader will otherwise assume a max length is forbidden too.
- **`detection.unknown` lists unclassified components** (for example "legacy/ scripts"). Open questions ("whether the Function URLs still exist") belong in `detection.not_verified`.
- Use check IDs that exist in `checks-index.md`; the validator warns on unknown IDs.
- Keep the summary to the decision, the top blockers and what would change it.
