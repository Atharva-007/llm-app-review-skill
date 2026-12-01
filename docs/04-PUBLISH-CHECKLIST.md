# Publish checklist for llm-app-review v3.0.0

## What has and has not been done
| | Status |
|---|---|
| Skill built, versioned 3.0.0, packaged (the `llm-app-review-v3.0.0.skill` file attached to the GitHub release), checksum written | done |
| Tested (see `03-EVIDENCE.md`, `READINESS.md`, `verify/verify_release.py`) | done |
| Uploaded to the organization library | **NOT done** |
| Pushed to any Git repository or shared drive | **NOT done** |
| Sent to any developer | **NOT done** |
| The currently shared v2 changed, replaced or deleted | **NOT done** (v2 is untouched) |
| Antigravity acceptance test | **NOT done** (needs a person; `acceptance-test/`) |
| Credit and license wording decided | **NOT done** (needs the owner) |

## Decisions (the owner and the senior reviewer)
| # | Decision | Options | Recommendation |
|---|---|---|---|
| 1 | Approve publishing v3.0.0 | approve / approve after changes / reject | approve for a **pilot** first |
| 2 | Primary home of the skill | (a) organization library on claude.ai; (b) private Git repository; (c) per-repo copies only | **(b) a private Git repository** as the source of truth (history, review, CI), then (a) or (c) for distribution |
| 3 | Same name as v2 | replace v2 (same name) / coexist | replace after the pilot; keep the v2 file for rollback. Coexisting under a different name needs a rebuild (the name must equal the folder name) |
| 4 | Who uploads / who owns it | named owner and a backup | one owner who also receives problem reports |
| 5 | Credit and license | credit the author of v2; license for internal use | confirm the wording; no license file is set today |
| 6 | Pilot | 2-3 developers, different project types, about a week | yes, using `06-HOW-TO-REPORT-A-PROBLEM.md` |
| 7 | Where reports go | commit `docs/ai-reviews/` / git-ignore it | decide per team; reports hold code excerpts and file paths |
| 8 | Run the Antigravity acceptance test first | yes / no | **yes**, it is 10 minutes and the only untested environment |

## Steps per destination (each needs the owner's explicit go-ahead)
### (a) Organization library on claude.ai
1. An admin opens the organization's skills library and uploads the `llm-app-review-v3.0.0.skill` file attached to the GitHub release as a new version of `llm-app-review`.
2. Check the library shows version 3.0.0 and the description; open the skill once to confirm it loads.
3. Note: the synced skill folder on developers' machines is one-way from claude.ai; edits made there are overwritten and never go back.
4. Keep the v2 file (see Rollback).

### (b) Private Git repository (recommended source of truth)
1. Create the repository; add `llm-app-review/` as `llm-app-review/` at the root, plus `ci/llm-app-review-ci.yml` as `.github/workflows/`.
2. Tag `v3.0.0`; attach the `llm-app-review-v3.0.0.skill` file and `SHA256SUMS.txt` attached to the GitHub release to the release.
3. Let the workflow run once on Linux, macOS and Windows (it has not run yet); fix anything it finds before announcing.

### (c) Per-repo copies (works without an admin)
Copy `llm-app-review/` to `.agents/skills/` (Antigravity) or `.claude/skills/` (Claude Code) in each repository and commit it. Details in `05-INSTALL.md`.

## Gates before the wide announcement
- [ ] Senior reviewer has read `00` to `03` and run `python verify/verify_release.py` (15 of 15).
- [ ] Antigravity acceptance test run and the result recorded.
- [ ] Decisions 1-5 above answered.
- [ ] Pilot finished; problems collected; fixes released as 3.0.x.
- [ ] Announcement text says: "review aid; scanner output is a lead list; a person confirms every finding".

## Rollback
- Organization library: re-upload the saved v2 file as the current version; tell users to refresh.
- Git: revert the release tag / commit; per-repo copies: revert the commit that added the folder.
- Keep the v2 package and the v3.0.0 package side by side in the repository's releases.

## Announcement text (draft, for the owner to edit)
> A new version of the `llm-app-review` skill (v3.0.0) is available for a pilot. It detects what kind of AI project you have, reviews the real flows across files, and writes a structured report with a SHIP / DON'T SHIP verdict. The scanner part produces leads, not findings; please confirm anything it raises. It needs Python 3.8 or newer for its scripts. Install: see INSTALL. Problems: use the template and send it to <owner>.
