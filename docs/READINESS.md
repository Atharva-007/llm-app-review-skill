# llm-app-review readiness check

Run against the built package `llm-app-review.skill` (extracted fresh; the working folder is only used to prove the package is not stale).

| Area | Check | Result | Detail |
|---|---|---|---|
| Package | built file exists | PASS | 193 KB |
| Package | zip integrity | PASS | 44 files |
| Package | contains SKILL.md at the root of the folder | PASS |  |
| Package | package is up to date with the working folder (no stale build) | PASS | identical except 47 evals/ files the packager leaves out on purpose |
| Package | size sensible (< 5 MB) | PASS | 0.20 MB |
| Standards | Agent Skills spec + hygiene audit (installed copy) | PASS | 14 / 14 |
| Docs | CHANGELOG.md present | PASS |  |
| Docs | SKILL.md present | PASS |  |
| Docs | install guide exists (docs/INSTALL.md) | PASS |  |
| Docs | validation results exist | PASS |  |
| Python | unit tests on 3.8 | PASS | Ran 177 tests in 2.343s OK (skipped=5) |
| Python | unit tests on 3.9 | PASS | Ran 177 tests in 1.877s OK (skipped=5) |
| Python | unit tests on 3.10 | PASS | Ran 177 tests in 2.352s OK (skipped=4) |
| Python | unit tests on 3.12 | PASS | Ran 177 tests in 2.033s OK (skipped=4) |
| Python | unit tests on 3.13 | PASS | Ran 177 tests in 2.195s OK (skipped=4) |
| Python | unit tests on 3.15 | PASS | Ran 177 tests in 2.116s OK (skipped=4) |
| Scripts | detect, scan (json, sarif, md), render, help on 3.8 | PASS |  |
| Scripts | detect, scan (json, sarif, md), render, help on 3.9 | PASS |  |
| Scripts | detect, scan (json, sarif, md), render, help on 3.10 | PASS |  |
| Scripts | detect, scan (json, sarif, md), render, help on 3.12 | PASS |  |
| Scripts | detect, scan (json, sarif, md), render, help on 3.13 | PASS |  |
| Scripts | detect, scan (json, sarif, md), render, help on 3.15 | PASS |  |
| Scripts | rendered report is byte-identical on every Python version | PASS | 6 versions, 1 distinct |
| Behaviour | --fail-on P0 exits non-zero when a P0 lead exists | PASS | exit 1 |
| Behaviour | empty folder: clean exit and valid JSON | PASS |  |
| Behaviour | report validator refuses SHIP with a Confirmed Critical | PASS |  |
| Behaviour | the installed skill folder is never reviewed as application code | PASS | 4 leads, none from .agents |
| Accuracy | fixtures-gaps: scanner lead within 10 lines of each planted bug | PASS | 21/21; detector 6/6 |
| Accuracy | fixtures-gaps2: scanner lead within 10 lines of each planted bug | PASS | 15/15; detector 6/6 |
| Accuracy | fixtures-heldout: scanner lead within 10 lines of each planted bug | PASS | 15/15 |
| Accuracy | fixtures-langgraph: scanner lead within 10 lines of each planted bug | PASS | 11/11; detector 3/3 |
| Accuracy | fixtures-langgraphjs: scanner lead within 10 lines of each planted bug | PASS | 11/11; detector 3/3 |
| Hygiene | no personal data, project names or key-like strings in the package | PASS | clean |
| Hygiene | no bytecode or cache in the package | PASS |  |

**34 passed, 0 failed, 0 skipped.**

This file proves the package works as built. It does not prove accuracy on projects nobody tuned on, behaviour inside Antigravity, or macOS/Linux; see docs/validation-results.md.
