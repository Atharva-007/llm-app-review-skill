---
tags: [llm-app-review]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

hey can you review our support bot backend before we ship? it goes to a pilot with about 40 real customers next week. code is in app/

Input files: app/clients.py, app/service.py, app/agent.py, app/chat.py, pyproject.toml
