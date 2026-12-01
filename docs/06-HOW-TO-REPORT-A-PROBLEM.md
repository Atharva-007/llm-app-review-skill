# How to report a problem (copy this into a message to the skill owner)

Every problem you report becomes a test and a fix. The most useful reports are the **wrong findings** (the skill said something that is not true) and the **missed findings** (something real that the skill did not find).

```
Skill version: 3.0.0
Agent and model used (for example Antigravity with <model>, or Claude Code with <model>):
Operating system and Python version (python --version):
Project type (chatbot, RAG, agent, MCP, vision, voice, other) and language:
Project size (rough number of files):

WHAT HAPPENED (pick one)
[ ] A finding was wrong:        finding id and title:    why it is wrong:
[ ] A real problem was missed:  where in the code (file:line):    what it is:
[ ] The verdict looks wrong:    verdict given:    what you expected and why:
[ ] A script failed:            command run:    the last 10 lines of the error:
[ ] The report was hard to read or incomplete:   what was missing:
[ ] Other:

Can the code be shared? (yes / no). If no, describe the pattern with a small invented example.
Attach: the review.json from docs/ai-reviews (it contains file paths and code excerpts; check before sending).
```

Please do not send secrets. If a review printed a key value, tell the owner immediately: that is a bug in the skill.

## What the owner does with a report
1. Reproduce it with a small invented project.
2. Add the project as a test case with the expected answer.
3. Fix the rule, script or reference text; run the unit tests and the readiness check.
4. Release 3.0.x and tell the reporter.
