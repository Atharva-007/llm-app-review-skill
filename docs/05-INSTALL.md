# Installing llm-app-review (Claude and Google Antigravity)

The skill is a folder with `SKILL.md` (open Agent Skills format). The same folder works in both tools. Nothing here uploads or publishes anything.

## Where to put it

| Tool | Per project (recommended, commit it) | All your projects |
|---|---|---|
| Google Antigravity | `<repo>/.agents/skills/llm-app-review/` (`.agent/skills` also works) | `~/.gemini/config/skills/llm-app-review/` (older `~/.gemini/antigravity/skills/` still works) |
| Claude Code | `<repo>/.claude/skills/llm-app-review/` | `~/.claude/skills/llm-app-review/` |

Project folders win over global ones if the name clashes.

## Quick install

From the folder that contains `llm-app-review` (or the extracted `.skill` zip, which is a normal zip):

```powershell
# Windows PowerShell, one project, Antigravity
Copy-Item -Recurse llm-app-review "C:\path\to\repo\.agents\skills\llm-app-review"
# Windows PowerShell, global Antigravity
Copy-Item -Recurse llm-app-review "$HOME\.gemini\config\skills\llm-app-review"
```

```bash
# macOS / Linux, one project, Antigravity
mkdir -p /path/to/repo/.agents/skills && cp -R llm-app-review /path/to/repo/.agents/skills/
```

Keep the folder name `llm-app-review` (the spec requires it to match the skill name).

## Check it works

1. Open the repo in the tool and type `/llm-app-review` (or ask: "review this AI project for production readiness").
2. Python 3.8 or newer must be on PATH (on Windows the command may be `py`). Test: `python --version`. Without Python the review still works but the detector, scanner and report validator are skipped.
3. A report appears in `docs/ai-reviews/` as `.md`, `-summary.md` and `.html`.

## Rules for developers

- Items marked "lead" or "Potential" are not confirmed defects. A person checks them.
- The skill reads code only. It does not run the app or send source anywhere.
- It is a review aid, not a replacement for human sign-off.
- Report wrong or missed findings to the skill owner with the repo type and the finding ID, so a fixture and a rule can be added.

## Updating

Replace the folder with the new version and note the version from `CHANGELOG.md` in the pull request.
