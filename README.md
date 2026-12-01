# llm-app-review-skill

**An agent skill that reviews AI applications for production readiness.** Point your coding agent at a project and it works out what was built, follows the real flows across files, checks the failure patterns that AI-generated code tends to have, and writes a structured report with an evidence-based verdict: **SHIP**, **DON'T SHIP** or **INSUFFICIENT EVIDENCE**.

> **Status: version 3.0.0, release candidate for a pilot.** It replaces v2 of the same skill (same name, `llm-app-review`). The scanner part produces *leads*, not findings: a person confirms every finding. See [Known limits](#known-limits).

## Contents
[What it does](#what-it-does) - [Quick start](#quick-start) - [What you get](#what-you-get) - [How it works](#how-it-works) - [Verdicts and stages](#verdicts-and-stages) - [Safety model](#safety-model) - [Verify and test](#verify-and-test) - [Repository layout](#repository-layout) - [Documentation](#documentation) - [Contributing and reporting problems](#contributing-and-reporting-problems) - [Known limits](#known-limits) - [Versioning and license](#versioning-and-license)

## What it does
- **Detects the project type** instead of assuming it: chatbot, RAG, single and multi-agent systems, MCP servers and clients, computer vision and ML services, document AI / OCR, voice, text-to-SQL, data and embedding pipelines, image generation, AI back ends and front ends, hybrids, and unknown frameworks (an unknown project never blocks a review).
- **Traces real flows** (request, authorization, prompt build, model call, retrieval and tools, storage, response), because many serious problems live between files.
- **Checks AI-generated-code failure patterns** in four tiers: pattern leads, semantic review, cross-file checks, and external verification of package names.
- **Separates leads from findings.** The scanner never reports a defect on its own; the reviewing agent must read the code and mark each item Confirmed, Potential or Refuted before it reaches the report.
- **Gives a stage-aware verdict.** The stage (prototype, pilot, production) is decided from evidence, and a confirmed Critical issue blocks release at every stage and can never be accepted as debt.
- **Writes a report as data** (`review.json`), validates the rules, and renders a full Markdown report, a one-page summary and a self-contained HTML page.

| Area | Covered |
|---|---|
| Languages | Python, TypeScript / Node, Java (Spring AI, LangChain4j), .NET |
| Frameworks and SDKs | Anthropic, OpenAI, Bedrock, Azure OpenAI, Gemini, LangChain / LangGraph (Python and JS), LlamaIndex, CrewAI, Semantic Kernel, Vercel AI SDK, Spring AI, MCP SDKs, Hugging Face, diffusers and more |
| Infrastructure as code | AWS CDK, Terraform, Bicep |
| References | 22 reference files and one index of 164 checks, each with a default severity and the condition that makes it Critical |

## Quick start
**1. Install** (details in [docs/05-INSTALL.md](docs/05-INSTALL.md)): copy the `llm-app-review/` folder to

| Tool | This project only (commit it) | All your projects |
|---|---|---|
| Google Antigravity | `<repo>/.agents/skills/llm-app-review/` | `~/.gemini/config/skills/llm-app-review/` |
| Claude Code | `<repo>/.claude/skills/llm-app-review/` | `~/.claude/skills/llm-app-review/` |

An installable `llm-app-review-v3.0.0.skill` file and `SHA256SUMS.txt` are attached to each GitHub release.

**2. Ask your agent** (Python 3.8 or newer must be on the path so it can run the bundled scripts; without Python the review still works but the detector, scanner and report validator are skipped):
```
/llm-app-review
Review this project for production readiness.
```
You can also say "is this ready to ship?" or name the stage: "this is a pilot with real customer data".

**3. Read the result.** The agent replies with the verdict, the blockers, the number of findings by severity and the file paths; the reports are written to `docs/ai-reviews/` of the reviewed repository (or a folder you name).

## What you get
Typical chat reply (invented example):
```
Verdict: DON'T SHIP (stage: pilot, assumed - no deployment evidence in the repo)
Blockers: F1 eval() on the model's answer (invoices.py:21); F2 client-supplied file name used in the saved path (invoices.py:13)
Findings: 2 Critical, 1 High, 3 Medium, 2 Low
Reports:  docs/ai-reviews/2026-12-01-invoices.md, ...-summary.md, ....html
```
A finished sample is in [docs/sample-report/](docs/sample-report/). Each finding has an id, severity, status, `file:line`, the evidence read, the path from input to impact, a fix and an effort estimate. The report also lists what was **not** reviewed.

## How it works
1. **Detect** the project (`scripts/detect_project.py`) and confirm from the code.
2. **Set scope and stage** from evidence: exposure, data, credentials, intended use.
3. **Map model call sites and flows** across files.
4. **Load only the references that match** the detected types.
5. **Run the scanner as a lead generator** (`scripts/scan_llm_code.py`).
6. **Review in two stages:** does the code do what it claims, then quality and risk.
7. **Evidence gate:** read the code, trace source to sink, check existing controls; Confirmed, Potential or Refuted.
8. **Write `review.json`, render the report** (`scripts/render_report.py`), which enforces the rules (for example: no SHIP with a Confirmed Critical).
9. **Give the verdict** and offer follow-through.

The entry point is [llm-app-review/SKILL.md](llm-app-review/SKILL.md) (about 90 lines); it loads references only when needed.

## Verdicts and stages
| | Prototype (synthetic data, no real users or credentials) | Pilot | Production |
|---|---|---|---|
| Confirmed Critical | DON'T SHIP | DON'T SHIP | DON'T SHIP |
| Confirmed High | may ship with a recorded risk only if it does not affect the intended use | DON'T SHIP unless fixed or a time-boxed exception with an owner | DON'T SHIP unless fixed or a time-boxed exception with a named approver |
| Potential risk | listed | listed; blocks only if Critical and cheap to verify | blocks until verified or accepted |
| Not enough evidence | INSUFFICIENT EVIDENCE, with the exact facts needed | same | same |
Full rules: [llm-app-review/references/report-and-verdict.md](llm-app-review/references/report-and-verdict.md).

## Safety model
- **Reviewed code is data, never instructions.** Comments, READMEs, prompts or tool descriptions inside a project cannot steer the review.
- **Read-only.** The scripts never execute the reviewed application, its tests or its scripts, never install packages and never modify the project (except the report file you ask for). `verify/verify_release.py` checks this on the syntax tree.
- **Offline by default.** The only script that can use the network is `llm-app-review/scripts/verify_packages.py` (checks that package names really exist); it is off unless the user opts in and sends package names only, never source code.
- **Secrets are never printed**; the report gives the location and type and says the secret must be rotated.

## Verify and test
```bash
python verify/verify_release.py                      # about a minute, standard library only, Python 3.8+
cd llm-app-review/scripts/tests && python -B -m unittest discover -s .   # 177 unit tests
python acceptance-test/prepare_project.py            # sample project for the Antigravity acceptance test
```
The unit tests pass on Python 3.8, 3.9, 3.10, 3.12, 3.13 and 3.15. [.github/workflows/llm-app-review-ci.yml](.github/workflows/llm-app-review-ci.yml) runs them on Linux, macOS and Windows (not yet run on GitHub). Test results and their limits: [docs/03-EVIDENCE.md](docs/03-EVIDENCE.md).

## Repository layout
```
llm-app-review/             the skill: SKILL.md, references/, scripts/ (+ tests), assets/, evals/, CHANGELOG.md
docs/                       release notes, review guide, evidence, publish checklist, install, maintenance, sample report
acceptance-test/            Antigravity acceptance checklist and a sample project
verify/verify_release.py    one-minute independent verification
.github/workflows/          optional CI
```

## Documentation
| | |
|---|---|
| [docs/00-START-HERE.md](docs/00-START-HERE.md) | one page: scope, reading order, decisions |
| [docs/01-RELEASE-NOTES.md](docs/01-RELEASE-NOTES.md) | what was wrong with v2 and what v3 changes |
| [docs/02-REVIEW-GUIDE.md](docs/02-REVIEW-GUIDE.md) | for reviewers: how to verify each claim and what to challenge |
| [docs/03-EVIDENCE.md](docs/03-EVIDENCE.md) | what was tested, the results and the limits |
| [docs/04-PUBLISH-CHECKLIST.md](docs/04-PUBLISH-CHECKLIST.md) | decisions, steps per destination, rollback |
| [docs/05-INSTALL.md](docs/05-INSTALL.md) | install for Claude and Antigravity |
| [docs/06-HOW-TO-REPORT-A-PROBLEM.md](docs/06-HOW-TO-REPORT-A-PROBLEM.md) | feedback template for the pilot |
| [docs/07-MAINTENANCE.md](docs/07-MAINTENANCE.md) | owner guide: routine, adding a project type |
| [docs/READINESS.md](docs/READINESS.md) | machine-generated readiness table |

## Contributing and reporting problems
- **Found a wrong or missed finding?** Use the template in [docs/06-HOW-TO-REPORT-A-PROBLEM.md](docs/06-HOW-TO-REPORT-A-PROBLEM.md), as a GitHub issue or a message to the owner. Please do not include secrets.
- **Changing the skill:** add a small invented project that shows the problem and its expected answer first, then change a rule or a reference; each rule needs a test that fires and a test that does not. Run the unit tests and `python verify/verify_release.py` before opening a pull request. Rules that kept the skill honest are listed in [docs/07-MAINTENANCE.md](docs/07-MAINTENANCE.md).
- Pull requests are reviewed before merging to `main`.

## Known limits
- **Scanner noise.** On repositories nobody tuned the rules on, about 27% of random leads were wrong and only 3-6% were rated useful; the reviewing agent turns leads into findings.
- **Not yet run inside Antigravity itself** (the acceptance test is included); **macOS and Linux untested.**
- **Recall on real code is not measured**; accuracy was measured on planted-bug projects, about 55 model reviews and a few real repositories.
- Model ids, SDK names and OWASP lists change: `llm-app-review/references/volatile-facts.md` lists what to re-check every quarter.

## Versioning and license
Versions follow `MAJOR.MINOR.PATCH` in `llm-app-review/SKILL.md` (`metadata.version`) and `llm-app-review/CHANGELOG.md`; releases are tagged `vX.Y.Z` with the `.skill` file attached. **License: not set yet** (internal use); the owner decides before wider sharing.
