---
tags: [llm-app-review]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

is this ready to ship? its the chat endpoint for our customer portal (.NET 8). internal pilot first but its real customers order questions

Input files: src/ChatService.cs, src/ChatController.cs, src/Support.Api.csproj
