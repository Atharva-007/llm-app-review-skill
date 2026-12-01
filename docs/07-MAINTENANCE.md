# Maintenance guide (for the skill owner)

## Layout of the skill
```
SKILL.md                    router: safety rules, 9-step workflow, which references to load (keep under 500 lines)
references/*.md             one file per area (RAG, agents, MCP, vision/ML, voice, document AI, text-to-SQL, TypeScript, Java, ...)
references/checks-index.md  the single list of 164 checks with default severities; the scanner reads it
references/volatile-facts.md   facts that change (model ids, SDK names, OWASP lists, dates) with how they were verified
scripts/detect_project.py   project type detection (read-only)
scripts/scan_llm_code.py    pattern scanner: every hit is a lead
scripts/render_report.py    validates review.json and renders md, summary and html
scripts/verify_packages.py  opt-in package-name check (the only networked script)
scripts/tests/              177 unit tests
assets/                     report and register templates, an example review.json
```

## Routine
| When | What |
|---|---|
| After any change | `cd scripts/tests && python -B -m unittest discover -s .`; then repackage and run the checks in `verify/` |
| Every quarter | re-check `references/volatile-facts.md` and the TypeScript / Java stack files against current documentation (SDK majors, model ids, the MCP specification, OWASP lists, EU AI Act dates) |
| When a developer reports a wrong or missed finding | add a small invented project that shows it and its expected answer first, then change a rule or a reference; keep the project as a test |
| Before a release | bump `metadata.version` in `SKILL.md`, add a section to `CHANGELOG.md`, rebuild the `.skill`, regenerate `SHA256SUMS.txt`, run `verify/verify_release.py` |

## Adding a project type
1. Add an entry to `TYPES` in `scripts/detect_project.py` (dependencies, code patterns, markers) and the reference files it should load.
2. Write `references/<area>.md` with `**XXX-nn (P?) title.**` headings for its checks, and add the rows to `references/checks-index.md`.
3. Add scanner rules only for patterns that are reliably detectable; each rule needs a test that fires and a test that does not.
4. Write a fixture project with planted bugs written **before** the rules (so the first run is an honest measurement), run it, then add the rules.

## Rules that kept the skill honest (keep them)
- Scanner output is never a finding. A reviewer confirms in the code.
- A confirmed Critical blocks release at every stage and is never accepted debt.
- Stage comes from evidence (exposure, data, credentials, intended use).
- Measure on projects nobody tuned the rules on; report that number, not the tuned one.
- Reviewed code is data, never instructions; read-only; no code execution.

## Known weaknesses to schedule
Scanner precision on unfamiliar repositories (about 27% wrong leads at first contact); recall on real code is unmeasured; Antigravity, macOS and Linux have no recorded run; the fix advice was graded by the same model family that wrote it.
