# Agent frameworks: what bounds and secures an agent (AGT-11..13)

Contents: how to use - per-framework knobs - checks AGT-11..13

Complements `agents-and-tools.md` (loops, approval, identity, trifecta) with the framework-specific settings a reviewer should look for. Settings below were reported by a research pass on 2026-11-25 from vendor documentation read through a summarizing fetch; items marked (unverified) were not confirmed. Defaults change between versions: confirm in the pinned version before calling a missing setting a defect.

## Per-framework knobs

| Framework | Bound / control to look for | Review notes |
|---|---|---|
| OpenAI Agents SDK (Python) | `max_turns` on `Runner.run`, `MaxTurnsExceeded` handled; guardrails | `max_turns=None` disables the limit. Input guardrails run in parallel with the agent by default, so a blocking check needs `run_in_parallel=False`; input guardrails apply to the first agent and output guardrails to the last, so a guardrail on a handed-off agent may never run; tool guardrails cover function tools, not handoffs/hosted tools. |
| Claude Agent SDK | `allowed_tools`, `disallowed_tools`, `permission_mode`, `PreToolUse` hooks, max turns/budget | `allowed_tools` auto-approves but does not restrict; `bypassPermissions` approves nearly everything and subagents inherit it (production blocker); enforcement belongs in a `PreToolUse` hook, not only in `canUseTool`. Bash deny rules are bypassable; use an OS sandbox. |
| LangGraph / LangGraph.js | `recursion_limit` / `recursionLimit` (top-level config; default 25 reported), checkpointer, `thread_id`, interrupts | Raising the limit to silence `GraphRecursionError` hides a loop. Human-in-the-loop interrupts need a durable checkpointer (not `InMemorySaver`) and a per-user `thread_id`. Verified against the LangGraph persistence page on 2026-12-01: `InMemorySaver`/`MemorySaver` keep checkpoints in RAM and lose them on restart, and the docs say to use a persistent checkpointer (for example Postgres) in production; that page does not discuss `interrupt()` or the recursion limit, so those two points come from other pages and should be confirmed before quoting. `create_react_agent` is deprecated in LangGraph v1 in favour of `langchain.agents.create_agent`; a client-supplied `thread_id` is a cross-user risk (AGT-13), and a router that always returns the same node never ends except at the recursion limit (AGT-11). LangChain.js `createAgent` uses middleware: `modelCallLimitMiddleware`, `toolCallLimitMiddleware`, `humanInTheLoopMiddleware`. |
| Google ADK | `RunConfig.max_llm_calls` (default 500 reported; 0 or less = unlimited, not for production) | Enforce limits from developer-set tool context, not model-supplied arguments; use plugins for policy so it applies to every agent. |
| AWS Strands / Bedrock AgentCore | `BeforeToolCallEvent` hooks to cap/validate/cancel tool calls; AgentCore Policy (Cedar, deny-by-default) | Check the policy is attached and not over-broad; Gateway tool exposure matches least privilege. |
| CrewAI | `max_iter` (20 default reported), `max_execution_time`, `max_rpm`, task `guardrail`, `human_input` | Built-in code execution was reported removed/deprecated (`allow_code_execution`): any use needs an external sandbox. |
| Microsoft Agent Framework / Semantic Kernel | approval-required tools (`ApprovalRequiredAIFunction`, `approval_mode="always_require"`), bounded auto function invocation | Agent Framework is reported as the successor to Semantic Kernel/AutoGen; flag new code on the old stacks as migration debt (unverified). |
| Vercel AI SDK | `stopWhen` / step-count helper, `toolApproval` | See `stack-typescript.md`. |
| Spring AI / LangChain4j | tool-call limits, `maxToolCallingRoundTrips` | See `stack-java-spring-ai.md`. |

OWASP Top 10 for Agentic Applications (ASI01 Agent Goal Hijack ... ASI10 Rogue Agents) is a useful vocabulary for tagging findings; the ten names (ASI01 Agent Goal Hijack, ASI02 Tool Misuse and Exploitation, ASI03 Identity and Privilege Abuse, ASI04 Agentic Supply Chain Vulnerabilities, ASI05 Unexpected Code Execution, ASI06 Memory and Context Poisoning, ASI07 Insecure Inter-Agent Communication, ASI08 Cascading Failures, ASI09 Human-Agent Trust Exploitation, ASI10 Rogue Agents) were read on 2026-11-26 from a published secondary summary (Cycode) and match the earlier source; the official PDF at genai.owasp.org (published 2025-12-09) could not be read here, so confirm wording there before quoting it in a report (see `volatile-facts.md`).

## Checks

**AGT-11 (P1) The framework's loop, call and time limits are set explicitly and deliberately.** `max_turns`, `recursion_limit`, `max_llm_calls`, `max_iter`, step-count conditions, tool-call limits; values justified; the exceeded-limit case is handled and degrades safely.

**AGT-12 (P1; P0 when a blanket-approve mode runs with production credentials or on untrusted input) Permission modes and allow-lists restrict rather than merely auto-approve.** No `bypassPermissions`-style modes in production; deny rules and hooks enforce policy; policy lives where it cannot be skipped.

**AGT-13 (P1) Human-in-the-loop and agent state are durable and per user.** Persistent checkpointer for interrupts, stable per-user thread/session ids, graph or node changes do not silently drop pending approvals (secondary report), approval-required tools wrapped for every side-effecting action.
