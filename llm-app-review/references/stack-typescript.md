# TypeScript / Node.js AI applications

Contents: how to use - identifiers and defaults - anti-patterns - mapping to checks

Identifiers and defaults below come from vendor documentation read by a research pass on 2026-11-25 through a summarizing fetch tool; items marked (unverified) were not confirmed. SDK majors move quickly: match both old and new names, confirm the pinned version, and say "verify against current docs" before asserting something is unsupported. The scanner treats TypeScript hits as leads.

## Identifiers and defaults

| Area | Facts (source) | Review use |
|---|---|---|
| Vercel AI SDK | `generateText`, `streamText`, `ToolLoopAgent`; `maxSteps` was replaced by `stopWhen` (v5); `stepCountIs(n)` renamed `isStepCount(n)` in v7 with the old name as deprecated alias; `generateText` default stop is 1 step, `ToolLoopAgent` default 20, `WorkflowAgent.stream()` reported no limit; `maxTokens` renamed `maxOutputTokens` (v5); `maxRetries` default 2; `abortSignal`, `timeout` (number or `{totalMs, stepMs, toolMs}`, no default); `parameters` renamed `inputSchema`; `needsApproval` deprecated in v7 in favour of `toolApproval`; v7 rejects system messages in `messages` unless `allowSystemInMessages: true`. (ai-sdk.dev migration guides, agents loop-control, generateText reference) | REL-03/AGT-11 loop bounds; REL-01 timeouts; AGT-01 approval; PRM-02 (flag `allowSystemInMessages: true` with user-controlled messages) |
| OpenAI Node SDK | default timeout 10 min, `maxRetries` 2; per-request override in the second argument (`{ timeout, maxRetries }`); `APIConnectionTimeoutError`; `responses.create` primary, `chat.completions.create` supported; zod helpers `zodResponseFormat`, `zodTextFormat` from `openai/helpers/zod`. (github.com/openai/openai-node; helpers page not confirmed) | REL-01, SDK-05, PRM-04 |
| Anthropic TypeScript SDK | default timeout 10 min, `maxRetries` 2 (408/409/429/5xx, connection errors); per-request `{ timeout, maxRetries }`; SDK throws for non-streaming requests expected to exceed ~10 minutes unless `stream: true`; `dangerouslyAllowBrowser: true` exposes the key in the browser. (platform.claude.com SDK page) | REL-01, GOV-01 |
| LangGraph.js / LangChain.js | `recursionLimit` default 25, top-level config key, `GraphRecursionError`; `createAgent` middleware `modelCallLimitMiddleware` (no default limit), `toolCallLimitMiddleware` (needs `threadLimit` or `runLimit`), `humanInTheLoopMiddleware`; `AgentExecutor.maxIterations` not in current docs (unverified). (docs.langchain.com) | AGT-11, AGT-13 |
| AWS SDK v3 Bedrock Runtime | `ConverseCommand`; `NodeHttpHandler` `DEFAULT_REQUEST_TIMEOUT = 0` (no timeout); set `requestHandler: new NodeHttpHandler({ requestTimeout, connectionTimeout })`; retries default `standard`, 3 attempts. (AWS SDK for JS v3 docs; smithy-typescript source) | REL-01, SDK-05 |
| Next.js / Vercel / Lambda | `export const maxDuration`, `export const runtime = 'nodejs' | 'edge'` (edge reported deprecated); Vercel fluid compute default 300 s; Lambda default timeout 3 s, maximum now 1800 s. | IAC-01/02, REL-08 |
| MCP TypeScript SDK | v1 `@modelcontextprotocol/sdk`; v2 split packages `@modelcontextprotocol/server`/`client`; `registerTool` with zod/standard schema; automatic input validation before the handler not confirmed (unverified). | MCP-04 |

## Anti-patterns to search for (all are leads until confirmed)

- Model output reaching `eval(`, `new Function(`, `child_process.exec/execSync`, `vm.runInContext` (OWASP LLM05 improper output handling).
- `dangerouslySetInnerHTML` (or `innerHTML`) with model or retrieved text; markdown rendering that allows image/link URLs to attacker hosts.
- API keys in `NEXT_PUBLIC_*` variables or any client bundle (these are inlined into browser JavaScript at build time); `dangerouslyAllowBrowser: true`.
- Chat history kept in React state or a server variable and resent in full without a window (heuristic, no authoritative source).
- Route handlers that stream model output without `abortSignal`/client-disconnect handling.
- Agent loops with no `stopWhen`/step limit; `maxSteps` left over from older SDK versions.
- Per-request client construction inside route handlers.

## Mapping to checks
Loops REL-03/AGT-11; timeouts REL-01; secrets GOV-01; output handling PRM-04/GOV-04; approval AGT-01; history PRM-12; cost REL-11; MCP servers MCP-xx; tests and AI-written code AIG-xx.
