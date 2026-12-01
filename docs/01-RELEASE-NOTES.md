# Release notes: llm-app-review v3.0.0 (replaces v2)

## In one paragraph
v2 told a reviewer what to look at but could not tell what kind of AI project it was looking at, and its scanner both missed real problems and raised false blockers. v3 adds project detection, flow tracing across files, a scanner that only produces **leads** (never findings), a report written as data and rendered into a structured file, a stage-aware verdict, and tests.

## What was wrong with v2 (found by testing it)
1. The scanner skipped files that receive their AI client from another module; on one real project it recognised 3 of about 17 Bedrock files.
2. It missed endless tool loops and request-controlled retrieval filters in such files.
3. It raised false alarms: 4 false P0 blockers on a real repo (wrong `.gitignore`, fake secrets in tests, tooling folders).
4. The documents and the scanner disagreed on severities. It claimed checks it did not have.
5. For prototypes one file said a P0 could be "recorded", another said never.
6. No guidance for agents, MCP, vision/ML, voice, document AI, text-to-SQL, TypeScript or Java. No project-type detection, no explicit verdict model. No tests.

## What v3 changes
| Area | v3 |
|---|---|
| Understands the project | `detect_project.py` works out the type(s), components, models and deployment; hybrids and unknown frameworks are handled; detection never blocks a review |
| Real flows | `flow-tracing.md`: request -> auth -> prompt -> model -> retrieval/tools -> storage -> response; many serious bugs live between files |
| Scanner | `scan_llm_code.py` covers Python, TypeScript, Java/Spring AI, .NET and IaC; **every hit is a "lead"**, never a defect. Model loading, training, image generation, voice streams, document and embedding pipelines, LangGraph (Python and JS) are covered |
| Evidence gate | statuses Confirmed / Potential / Refuted; the reviewer reads the code before reporting |
| AI-generated code | a four-tier check set (pattern leads, semantic, cross-file, external verification of package names) |
| Verdict | SHIP / DON'T SHIP / INSUFFICIENT EVIDENCE; **stage is decided from evidence** (exposure, data, credentials, intended use), and a confirmed Critical is never acceptable debt at any stage |
| Severity consistency | a fixed order for deciding severity and a three-step verdict rule (added after repeat runs disagreed) |
| Report | the facts are written once as `review.json`; `render_report.py` validates the rules and renders a full Markdown report, a one-page summary and an offline HTML page |
| Safety | reviewed code is treated as data, never instructions; read-only; nothing executed or installed; the only networked tool (`verify_packages.py`) is opt-in and sends package names only |
| Reference library | 22 reference files and one 164-check index with default severities |
| Tests | 177 unit tests; planted-bug benchmarks; Python 3.8 to 3.15 |

## Output
Reports go to `docs/ai-reviews/` of the reviewed repository (or a folder you name) as `.md`, `-summary.md` and `.html`. In chat the agent gives the verdict, blockers, severity counts and file paths, not the whole report.

## Upgrade notes
- Same skill name (`llm-app-review`): installing v3 in a place where v2 exists replaces it. Remove v2 from locations that take precedence (enterprise over personal over project).
- Needs Python 3.8 or newer for the scripts (standard library only). Without Python the review still works; the detector, scanner and report validator are skipped.
- The scanner's markdown output summarises low-confidence leads of eight low-value rules; use `--all-leads` or `--format json` to see every lead.
- Reports can contain code excerpts and file paths. Decide whether `docs/ai-reviews/` is committed or ignored in each repo.

## Known limits (details in `03-EVIDENCE.md`)
- Scanner output is a lead list: on repositories nobody tuned the rules on, about 27% of random leads were wrong and only 3-6% were rated useful by graders. The reviewing model, not the scanner, produces findings.
- Never run inside Antigravity itself (the acceptance test is included, not yet run). macOS and Linux untested (a CI file is included).
- Accuracy of the model review was measured on test projects we wrote plus a few real repositories; how many real bugs it misses on real code is not measured.
