# Flow tracing: reviewing the application, not just files

Contents: why - the flows to trace - how to trace source to sink - blast radius - capability graph - cross-module consistency - checks FLW-01..06

Individual files often look correct while the application is not: the auth check lives in middleware you did not read, the "safe" tool is called with a key a client chose, the prompt builder and the parser disagree about a field. Trace flows before judging, and record which links you could not see.

## The flows to trace (pick those the project has)

1. **Request path:** entry point (route, queue message, event, CLI) -> authentication -> authorization -> input validation -> business logic.
2. **Prompt path:** where each part of the prompt comes from (fixed instructions, user text, retrieved text, tool output, history, media) and which parts are untrusted.
3. **Model path:** which client, model, parameters, timeout/retry settings and token caps apply to this call, including settings made elsewhere (shared client, config, framework defaults).
4. **Retrieval and data path:** query construction, tenant/ACL filter origin, what is returned, how it is placed in the prompt.
5. **Tool and action path:** which tools the model can call, with whose credentials, what each can reach, what arguments are validated, where human approval is enforced.
6. **Output path:** how model text/JSON is parsed, validated and where it goes (UI, database, file path, shell, SQL, another service, price, decision).
7. **Storage and external path:** reads/writes of shared or per-user data, uploads and generated assets, third-party calls, logs and traces that may hold prompts or personal data.
8. **Deployment path:** how it is built and run (image, install, IAM roles, network, scaling, timeouts of Lambda/gateway), where secrets come from.

## Source-to-sink method

For a candidate risk, name the **source** (who controls the value), follow it through each function and module boundary, and name the **sink** (what it can affect). Stop when you find a control that neutralizes it (validation, allow-list, ownership check, parameterized query, sandbox) or reach the sink. Write the path in the finding ("`body["roomObjectKey"]` -> `job_service.py:235` format check only -> `room_analysis.py:738 storage.read(key)` -> image returned to caller"). If a link is unreadable, mark the finding **Potential** and say which file or setting would settle it.

Typical high-value pairs: client-supplied storage key or filter -> storage/vector read; model text -> eval/SQL/shell/HTML/file path; user-supplied label -> shared (cross-user) record; model counts/boxes -> price or decision; retrieved text -> tool arguments; uploaded media -> provider request and retention.

## Blast radius

When code changed or a function is risky, find its callers and consumers (search for the symbol, route, queue name or key prefix). A harmless-looking helper that is used by an unauthenticated route, a worker with admin credentials or a shared cache is a bigger finding than the same helper behind a private admin screen. Report the widest reachable consumer.

## Capability graph (agents, tools, MCP)

List the capabilities available in one agent context: **untrusted input** (user text, documents, web, email, tool results, images), **sensitive access** (private data, credentials, write tools), **outbound channels** (HTTP fetch, email/chat post, file write to shared storage, rendered links/images). If one context holds untrusted input + sensitive access + an outbound channel, an injected instruction can exfiltrate data; prompt wording does not fix it. Break one leg, split contexts, or require approval enforced in code.

## Cross-module consistency

Compare the two sides of each interface: request model vs handler, prompt output schema vs parser, tool schema vs implementation (docstring versus behaviour), job parameters vs the code that reads them, config key vs where it is used, DB schema/migration vs queries, IaC permissions vs what the code actually calls (too broad or too narrow), API contract (OpenAPI/types) vs frontend and consumers. Mismatches are typical of generated code written in separate passes.

## Checks

**FLW-01 (P1; P0 when the unchecked value reaches storage, a shared record, a tool or an executor) A client-controlled value is not validated and authorized along its whole path.** Validation in one layer is not evidence another layer checks ownership.

**FLW-02 (P1) Controls assumed from other modules were verified.** Auth, rate limits, timeouts and sandboxing are traced to where they are actually enforced, or the finding is marked Potential.

**FLW-03 (P1; P0 when model output drives a price, permission, deletion or external action) Model output reaches a decision or sink without validation on the path.**

**FLW-04 (P1; P0 when one context combines untrusted input, sensitive access and an outbound channel) Capability graph is safe.** At least one leg is broken by design or by an enforced approval.

**FLW-05 (P2) Interfaces are consistent across modules** (request/response models, prompt schema vs parser, tool schema vs implementation, IaC vs code usage).

**FLW-06 (P2) Shared or cached data written by one user's request cannot be silently overwritten or read by another** (profiles, caches, generated assets, memory, indexes).
