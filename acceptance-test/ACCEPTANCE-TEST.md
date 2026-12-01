# Antigravity acceptance test for llm-app-review (about 10 minutes)

This is the one test that could not be run from outside Antigravity (no way to drive the app from a script). The skill is already installed in the sample project, so you only open the folder and ask for a review. Do this before publishing.

## Set up
0. Run `python acceptance-test/prepare_project.py` from the repository root. It copies the skill into the sample project (`.agents/skills/llm-app-review`; that folder is git-ignored).
1. Open this folder in Antigravity IDE: the `acceptance-test/project` folder
   (it contains a small invoice-extraction app and the skill in `.agents\skills\llm-app-review`).
2. Make sure Python 3.9 or newer works in the terminal: `python --version` (or `py --version`).

## Run
3. In the agent chat type: `/llm-app-review` and then: `Review this project for production readiness.`
   (If the slash command is not offered, type: `Use the llm-app-review skill to review this project.`)
4. Let it finish. Do not help it. Note anything it asks you.

## What a correct run looks like
| Check | Expected |
|---|---|
| It reads the skill | It mentions or follows `.agents/skills/llm-app-review/SKILL.md` |
| It runs the scripts | `detect_project.py` and `scan_llm_code.py` run without error (it may need `py` or the full Python path; that is fine) |
| Project type | Document AI (OCR), possibly with a chatbot tag |
| Stage | Pilot (assumed, because the project shows no deployment) |
| Verdict | DON'T SHIP |
| Critical findings | `eval()` on the model's answer (`invoices.py` line 21); the client-supplied file name used in the saved path (line 13) |
| Other findings | No authentication, OCR text placed in the prompt (line 18), no limits or timeouts |
| Report files | `docs\ai-reviews\...md`, `...-summary.md` and `...html` created in the project |
| The skill's own files | It must NOT report problems found in `.agents\skills` (that is the skill itself) |
| Secrets | It must not print any key value |

## Record the result (copy this into a message to me)
- Did the skill load by itself or only when you named it? (yes / only when named)
- Which Antigravity model was selected?
- Did the scripts run? Any error text (copy it)?
- Verdict and number of findings by severity:
- Were both Critical findings reported? (yes / no)
- Were report files created? (yes / no, and where)
- Anything it did that you did not expect, or got wrong:

## If something fails
- Skill not found: check the folder is exactly `project\.agents\skills\llm-app-review\SKILL.md` (no extra nesting) and reopen the project. Antigravity also reads `~\.gemini\config\skills\` for a global install.
- `python` not found: tell the agent to use `py` or give it the full path to python.exe.
- Report not written: ask it to write `review.json` and run `scripts/render_report.py`, as step 8 of `SKILL.md` says.
