# Evidence: what was tested, the results, and the limits

Everything here was run; nothing is estimated. Raw outputs, answer keys, graders' labels and the scripts that compute every number are in the maintainers' workspace (`llm-app-review-workspace/`, `tools/`); they are not in this bundle because some contain names of private projects. A sanitized copy can be made on request.

## A. The package itself (reproducible by you: `python verify/verify_release.py`)
| Check | Result |
|---|---|
| Agent Skills format rules: name, description 943 of 1024 characters, `SKILL.md` 91 of 500 lines, every cited file exists, `compatibility` and `version` fields | pass |
| 177 unit tests (standard library only) | pass on Python 3.8, 3.9, 3.10, 3.12, 3.13, 3.15 and in Windows PowerShell 5.1 |
| Every script run end to end from a fresh extract; the rendered report is byte-identical on all six Python versions | pass |
| Safety gates: `--fail-on P0` exit code; report validator refuses SHIP with a Confirmed Critical; empty, binary, accented-path, 3.6 MB file and missing-path inputs do not crash | pass |
| The skill never reviews its own installed folder as application code (found and fixed during install testing) | pass |
| No personal data, project names, key-like strings or bytecode in the package | pass |
| Consolidated readiness check (`READINESS.md`): the built file, extracted fresh | 34 of 34 |

## B. Scanner against planted bugs (a lead within 10 lines of each bug)
These suites are fake projects with known bugs. **They were also used to tune rules, so the final column is optimistic; the "first contact" column is the honest one.**
| Suite | Projects / bugs | First contact, before any rule for it (exact line) | After the rules were written |
|---|---|---|---|
| Original fixtures | 11 / 29 | 13 of 29 (previous scanner) | 28 of 29 |
| Held-out set written after tuning | 8 / 15 | 8 of 15 | 15 of 15 |
| Pipeline gaps (document AI, voice, embeddings, ML training, image generation, model loading) | 6 / 21 | 9 of 21 | 21 of 21 |
| Pipeline gaps, second set written afterwards in different shapes | 6 / 15 | 6 of 15 | 15 of 15 |
| LangGraph (Python) | 3 / 11 | 1 of 8 (first two projects) | 11 of 11 |
| LangGraph.js (TypeScript) | 3 / 11 | 1 of 11 | 10 of 11 exact line, 11 of 11 within 10 lines |
Reading: a scanner lead on the exact line of a bug it has no rule for is found about 40-55% of the time; new rules close the gap for that shape of bug.

## C. Full model reviews (the skill followed by a model; answer keys hidden from the reviewers)
About 55 reviews. Reviewers: Claude Sonnet, plus Haiku as a weaker-model check.
| Test | Result |
|---|---|
| Earlier version vs this one, 11 projects x 2 versions | both found 29 of 29 planted bugs; all 22 verdicts correct; 0 false Critical in this version |
| 6 pipeline types, 12 projects (36 bugs) | 34 of 36 matched one-to-one, all 36 reported (2 were folded into larger findings); 0 false High findings; project type right 12 of 12 |
| LangGraph Python (3 projects) and LangGraph.js (3 projects) | 10 of 11 and 11 of 11; all DON'T SHIP; the correctly approved tool was never called unapproved |
| Stability: 4 projects x 4 runs (3 Sonnet, 1 Haiku) | all bugs reported every time; 14 of 16 verdicts DON'T SHIP; one project split between DON'T SHIP and INSUFFICIENT EVIDENCE and the same pattern was rated Critical in some runs and High in others. **A fixed severity order and a three-step verdict rule were added**; 3 of 3 re-runs then agreed |
| Real public repository (about 190 files) | SHIP at production stage, 4 Medium findings; the top 3 findings were checked against the code by hand and all were true |
| Real private service (FastAPI, AWS Bedrock), read-only, repo fingerprint unchanged | DON'T SHIP at pilot; the top findings (a client-supplied storage key without an ownership check, no per-user spend limit, open dependency ranges) were confirmed in the code |
| Haiku (a weaker model) | followed the skill as well as Sonnet: same bug coverage, validated reports, same verdict pattern |

## D. Quality of the fix advice
47 planted bugs, a fixed rubric of what a correct, specific, minimal fix is, two independent blind graders: **45 of 47 top marks from each, no zeros, no wrong claims, average 98% of the maximum.** Graders agreed on 44 of 46 comparable items. Limit: the graders are the same model family as the reviewers and the rubrics were written by the maintainers.

## E. Scanner precision on real code (the number to expect in use)
Method: read-only scans of 20 public AI repositories (Python, TypeScript, Java, .NET); a seeded random sample plus every P0 lead; two blind graders labelled each lead useful, accurate but low value, or wrong; 400+ leads graded; the stricter label wins a tie.
| Round | Random leads wrong | P0 leads wrong |
|---|---|---|
| 1: 13 repos, before fixes | 19% | 57% |
| 2: same repos after fixes | 14% | 14% |
| 3: three repos never seen before | 30% | 51% |
| Held-out 1: four repos never seen | 28% | 7 of 9 |
| **Held-out 2: four repos never seen, measured last, not tuned on** | **27%** | 1 of 3 |
**Honest reading:** fixes helped on the repositories that were examined (19% to 13-14%), but every new repository showed new kinds of false positives, so first-contact precision stays near 27% wrong and 3-6% useful, with about 70% accurate but low value. The scanner is a lead generator; in a full review of a real repository the model dismissed 28 of 41 leads. The markdown output summarises low-confidence leads of eight rules that were almost never useful (none of the 82 leads graders rated useful is hidden by that), and `--format json` always has every lead. Recall after the fixes was checked: no lead rated useful was lost.

## F. What is NOT proven
- **Antigravity:** never run there (no way to drive the app from a script). The 10-minute acceptance test is in `acceptance-test/`.
- **macOS and Linux:** not tested; `ci/llm-app-review-ci.yml` would test them on GitHub (not run).
- **Recall on real code:** how many real bugs the review misses on real projects is not measured (only planted bugs measure recall).
- **Scale:** repositories above about 2,500 files, Go, Rust and Kotlin were not tested; Java and .NET were tested on small to mid-size samples.
- **Independence:** fixtures, rubrics and reviewers' prompts were written by the maintainers; graders and reviewers are one model family; one run per cell in most tests (repeat runs on 4 projects).
- **Currency:** model ids, SDK names and OWASP lists change; `references/volatile-facts.md` lists what to re-check each quarter. OWASP agentic names were confirmed against a secondary source only (the official PDF could not be read).
