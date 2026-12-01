# llm-app-review v3.0.0 - release candidate (not published)

**Status: ready for review. Nothing has been uploaded, pushed or published anywhere.** This bundle is for the senior reviewer and the owner to decide.

## What it is
A skill for coding agents (Claude, Google Antigravity and others that read the open Agent Skills format) that reviews AI applications for production readiness. It first works out what the project is (chatbot, RAG, agents, MCP server, vision/ML, document AI, voice, text-to-SQL, data pipelines, or a mix), follows the real flows across files, checks the failure patterns of AI-generated code, and writes a report with an evidence-based verdict: **SHIP / DON'T SHIP / INSUFFICIENT EVIDENCE**, which depends on stage (prototype, pilot, production). A confirmed Critical issue always blocks release.

It replaces v2 (the version currently shared in the organization library, same name `llm-app-review`). Languages: Python, TypeScript/Node, Java/Spring AI, .NET, plus AWS CDK / Terraform / Bicep.

## Read in this order
| Time | Read | Why |
|---|---|---|
| 2 min | this page | scope and decisions needed |
| 5 min | `01-RELEASE-NOTES.md` | what changed from v2, in plain language |
| 10 min | `03-EVIDENCE.md` | what was tested, results, and the honest limits |
| 10 min | `llm-app-review/SKILL.md` (91 lines) | the instructions the agent actually follows |
| 1 min | run `python verify/verify_release.py` | independent check of the skill folder (needs only Python 3.8+) |
| 15 min | `02-REVIEW-GUIDE.md` | what to challenge, risks, and how to spot-check claims |
| 10 min | `acceptance-test/ACCEPTANCE-TEST.md` | the one test not yet done: run it inside Antigravity |
| 5 min | `04-PUBLISH-CHECKLIST.md` | decisions needed, steps per destination, rollback |

## Decisions needed from you (the owner and the senior)
1. **Approve or reject** publishing v3.0.0.
2. **Where** to publish (organization library, a private Git repo, or per-repo copies) and **who** does the upload. See `04-PUBLISH-CHECKLIST.md`.
3. **Replace v2 under the same name, or publish alongside it.** Same name replaces v2 for everyone who has it.
4. **Credit and license wording** (v2 was shared by a colleague; no license is set).
5. Whether to run the **Antigravity acceptance test** first (recommended: it is the only untested environment).

## Repository layout
```
llm-app-review/             the skill itself (SKILL.md, references/, scripts/, assets/, evals/, CHANGELOG.md)
docs/                       these documents (00 to 07), READINESS.md and a sample report
acceptance-test/            Antigravity acceptance checklist and a sample project (run prepare_project.py first)
verify/verify_release.py    one-minute independent check of the skill folder
.github/workflows/          optional CI: unit tests and a smoke run on Linux, macOS and Windows (not run yet)
```
The installable file `llm-app-review-v3.0.0.skill` and `SHA256SUMS.txt` are attached to the GitHub release, not stored in the repository.
