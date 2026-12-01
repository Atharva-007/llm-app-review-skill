# Review guide for the senior reviewer

Goal: help you decide quickly whether v3.0.0 should be published, and how. You do not need to trust any claim in this bundle: each one has a way to check it.

## 1. Verify the skill (1 minute)
```
python verify/verify_release.py
```
Needs Python 3.8 or newer, installs nothing, changes nothing outside a temp folder. It checks the format rules, the 177 unit tests, a smoke run of every script on the sample project, and that the report validator refuses an unsafe SHIP. Expected: `15 passed, 0 failed`.

## 2. Read the skill itself (15 minutes)
| File | Look for |
|---|---|
| `llm-app-review/SKILL.md` (91 lines) | the 9-step workflow, the safety rules at the top, the "Tier-0 gates" (never ship without) |
| `references/report-and-verdict.md` | the stage table, the severity order, the verdict rule (the part that changed most after testing) |
| `references/checks-index.md` | the 164 checks, each with a default severity and when it escalates |
| `scripts/scan_llm_code.py` | static, offline; no network, no code execution |
| `scripts/verify_packages.py` | the only script that can use the network; off unless the user opts in; sends package names only |
| `sample-report/sample-review.html` | what a developer actually receives |

## 3. Claims and how to spot-check them
| Claim | How to check |
|---|---|
| The skill never executes or modifies the reviewed code | read the "Safety rules" section of `SKILL.md`; `verify_release.py` checks on the syntax tree that no script calls `eval`, `exec`, `subprocess` or `os.system` (the words appear only inside the text of findings, for example "eval() in an LLM-calling file"). The only file the scripts write is the report you ask for |
| The only network use is opt-in package checking | `verify_release.py` checks that only `verify_packages.py` imports a networking module; it is off unless the user asks, and sends package names only |
| A confirmed Critical can never be waived | `render_report.py` refuses SHIP with a Confirmed Critical (verified by the script in step 1) |
| No personal data or secrets are in the package | step 1; or search `llm-app-review/` for your own patterns |
| It works in Antigravity | **not verified**; run `acceptance-test/ACCEPTANCE-TEST.md` (10 minutes) |

## 4. What I would challenge (the weak points, stated up front)
1. **Scanner noise.** First-contact precision on repositories nobody tuned on is about 27% wrong and 3-6% useful (`03-EVIDENCE.md`, section E). Is "a lead list the reviewer filters" acceptable for developers who may read the raw output? The default output already summarises the least useful rules.
2. **Self-made evidence.** Test projects, answer keys and rubrics were written by the maintainers; graders and reviewers are one model family. Do you want an independent project or reviewer before wider rollout?
3. **Antigravity untested.** The folder layout was confirmed from the documentation and the local app, not by a run.
4. **Verdict wording.** A model decides SHIP / DON'T SHIP. The rules are written down and a confirmed Critical blocks at every stage, but the stage is inferred from evidence. Is that acceptable as guidance, or should the verdict be advisory only in the first pilot?
5. **Reports contain code excerpts.** Where should `docs/ai-reviews/` live (committed, ignored, a shared location)?
6. **Same name as v2.** Publishing under the same name replaces v2 for every user at once.
7. **Python dependency.** Scripts need Python 3.8 or newer; without it the review still works but loses the detector, scanner and report validator.
8. **Currency.** Facts that change (model ids, SDK names, OWASP lists) need a quarterly review; there is an owner task in `07-MAINTENANCE.md`.

## 5. Suggested approval path
1. You review this bundle and run the verify script.
2. Someone runs the Antigravity acceptance test (10 minutes).
3. Pilot with 2-3 developers on different kinds of project for about a week; collect problems with the template in `06-HOW-TO-REPORT-A-PROBLEM.md`.
4. Fix what they report (each becomes a test), then publish to the wider team.
Publishing steps and rollback are in `04-PUBLISH-CHECKLIST.md`.
