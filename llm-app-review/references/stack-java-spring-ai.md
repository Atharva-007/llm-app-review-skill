# Java / Spring AI / LangChain4j AI applications

Contents: how to use - Spring AI - LangChain4j - AWS SDK for Java - anti-patterns - mapping to checks

Identifiers below come from vendor documentation read by a research pass on 2026-11-25 through a summarizing fetch tool. Spring AI 2.x was reported as the current stable line with property keys that differ from 1.x; the scanner matches both. Items marked (unverified) were not confirmed. Confirm the pinned version before asserting a property is missing or unsupported.

## Spring AI (2.x reported; 1.x differences noted)

- **ChatClient:** `chatClient.prompt().system(..).user(..).call().content()`, `.entity(..)`, `.stream().content()`, `.advisors(..)`, `.tools(..)`. Advisors include `QuestionAnswerAdvisor`, `RetrievalAugmentationAdvisor`, `ToolCallingAdvisor`, `SafeGuardAdvisor`; when `SafeGuardAdvisor` blocks, `entity()` throws a guardrail refusal exception - handle it.
- **Tools:** `@Tool(name, description, returnDirect, requiresConfirmation)`, `ToolCallback`. Loop limits: `spring.ai.tools.limits.max-calls-per-tool-default` (40), `spring.ai.tools.limits.max-total-tool-calls` (150), `on-limit-exceeded`. `spring.ai.tools.throw-exception-on-error=false` by default, so exception messages are sent back to the model and may leak data. `internalToolExecutionEnabled`, `FunctionCallback`, `.functions(..)` were removed in 2.0.
- **Memory:** `MessageWindowChatMemory.builder().maxMessages(n)` (default 20); default store is in-memory; the `ChatMemory` API is reported deprecated in 2.1 in favour of session memory; `JdbcChatMemoryRepository` reported to drop tool-call messages. Per-user/conversation ids must be set, or history is shared.
- **Retry:** `spring.ai.retry.max-attempts` default 10 with exponential backoff (initial 2 s, multiplier 5, max 3 min), `on-client-errors=false`: up to ten attempts on an interactive path is usually too many. OpenAI HTTP layer (official SDK) reports `spring.ai.openai.timeout` 60 s and `max-retries` 3; how these stack with `spring.ai.retry.*` is not documented (unverified).
- **Options keys:** 2.x dropped the `.options` segment (`spring.ai.openai.chat.temperature`, `...max-tokens`, `...max-completion-tokens`; mutually exclusive); 1.x used `spring.ai.openai.chat.options.*`. Some model families reject `temperature` (verify for the model).
- **Structured output:** `BeanOutputConverter` etc. are best effort; validate the result (`StructuredOutputValidationAdvisor` exists).
- **Observability:** these default to false and carry sensitive-data warnings; flag `true` in production profiles: `spring.ai.chat.observations.log-prompt`, `log-completion`, `include-error-logging`, `spring.ai.chat.client.observations.log-prompt`, `spring.ai.tools.observations.include-content`, `spring.ai.vectorstore.observations.log-query-response`.

## LangChain4j

- `AiServices` builder: `chatModel`, `chatMemory`/`chatMemoryProvider`, `tools`, `toolExecutionErrorHandler`, `inputGuardrails`, `outputGuardrails`; `maxToolCallingRoundTrips(int)` default 100 (throws when exceeded; `maxSequentialToolsInvocations` deprecated). `ToolExecutionErrorHandler.sendExceptionMessageToLlm()` can expose sensitive data.
- `OpenAiChatModel` builder: `.timeout(Duration)` (unset: connect 15 s, read 60 s), `.maxRetries` default 2, `maxTokens`/`maxCompletionTokens`, `logRequests`/`logResponses` (flag `true` in production). Spring Boot keys under `langchain4j.open-ai.chat-model.*`.
- Memory: `MessageWindowChatMemory.builder().id(..).maxMessages(n).chatMemoryStore(..)`; default store is in memory; one memory id per user.

## AWS SDK for Java v2 (Bedrock Runtime)

`ClientOverrideConfiguration.builder().apiCallTimeout(..).apiCallAttemptTimeout(..)` - not set by default per the docs; HTTP client timeouts on `ApacheHttpClient`/`NettyNioAsyncHttpClient`; default retry strategy `StandardRetryStrategy` with 3 attempts (since 2.58, reported).

## Anti-patterns to search for (leads until confirmed)

`ScriptEngine.eval(`, `Runtime.getRuntime().exec(`, `new ProcessBuilder(` with model output; SQL built by string concatenation (`createStatement().execute*("..." +`, `jdbcTemplate.query("..." +`); `.block()` inside reactive (WebFlux) chains; provider API keys in committed `application.properties/yml`; `log-prompt=true`/`logRequests(true)` in production; default 10 retry attempts on interactive endpoints; tool loops left at default limits; shared chat-memory id.

## Mapping to checks
Loops REL-03/AGT-11; retries REL-02/SDK-05; timeouts REL-01; secrets GOV-01; logging GOV-05; history PRM-12; output handling PRM-04/GOV-04; approval AGT-01; SQL SQL-xx; AI-written code AIG-xx.
