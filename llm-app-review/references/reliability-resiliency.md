# Reliability and Resiliency (REL-xx)

Contents: failure model for LLM calls - timeouts - retries - rate limits and concurrency - fallbacks - agent and loop bounds - cost guardrails - long-running work - observability - evals as a reliability tool - eval rigour - checks REL-01..17 - MVP shortcuts

## The failure model

An LLM dependency is slow, rate-limited, occasionally unavailable, non-deterministic, and billed per token. Reliability work is deciding, in advance, what the system does for each of these:

| Failure | Typical signal | Right response |
|---|---|---|
| Slow response | latency climbs, hung worker | Timeout, then retry or degrade |
| Rate limit / quota | HTTP 429, throttling exception | Backoff with jitter, honor `Retry-After`, shed or queue load |
| Provider outage / overload | 5xx, 529/overloaded, connection errors | Bounded retry, then fallback or friendly error |
| Truncated output | stop reason `max_tokens` / `length` | Detect; retry with larger cap or degrade |
| Malformed / invalid output | parse or schema failure | One bounded repair attempt, then degrade |
| Refusal / content filter | refusal stop reason / filter result | Distinct user path; do not retry blindly |
| Runaway loop | agent keeps calling tools | Step, time and token caps |
| Cost spike | token usage surge | Per-request caps, per-user quotas, budget alerts |
| Silent quality drift | provider model update, prompt edit | Pinned model, golden-set regression |

## Timeouts

Every outbound call needs an explicit timeout. SDK defaults are often far too long for a request path (several mainstream LLM SDKs default to ~10 minutes) or too short for long generations (some cloud SDK defaults are ~60 s read timeout). Set connect (seconds), read/total (sized to the task's p99 plus margin), and make the sum fit inside the caller's own deadline, including any gateway limit (`IAC-02`).

```python
import anthropic, httpx
client = anthropic.Anthropic(
    max_retries=2,                                        # SDK retry layer: the ONLY retry layer
    timeout=httpx.Timeout(60.0, connect=5.0),
)
resp = client.messages.create(model=MODEL_ID, max_tokens=800, temperature=0,
                              system=SYSTEM, messages=msgs, timeout=45.0)   # per-call override
```

## Retries

- Retry only **transient** failures: connection errors, timeouts, 408/409-style conflicts where documented, 429, 5xx/overloaded. Never retry 400/401/403/404/422 - they will fail identically and 401/403 may lock you out.
- **Exponential backoff with jitter**, bounded attempts (2-3), honor `Retry-After`.
- **One retry layer.** SDK built-in retries x Polly/tenacity x framework retries x queue redelivery multiplies into retry storms that turn a brownout into an outage. Pick the layer (usually the SDK's), configure it explicitly, disable the others.
- Retried calls are billed again, and **tool calls with side effects** must be idempotent (`REL-07`) or excluded from retry.

```csharp
// .NET raw HttpClient: standard handler defaults (≈10 s per attempt, ≈30 s total) are too short for LLM calls - set them
builder.Services.AddHttpClient("llm", c => c.BaseAddress = new Uri(cfg.Endpoint))
    .AddStandardResilienceHandler(o =>
    {
        o.AttemptTimeout.Timeout       = TimeSpan.FromSeconds(60);
        o.TotalRequestTimeout.Timeout  = TimeSpan.FromSeconds(130);
        o.Retry.MaxRetryAttempts       = 2;
        o.CircuitBreaker.SamplingDuration = TimeSpan.FromSeconds(120); // must be >= 2x AttemptTimeout or startup validation fails
    });
// If you use Azure.AI.OpenAI / OpenAI .NET clients, they have their own pipeline retry + network timeout:
// configure those via client options instead of stacking Polly on top.
```

## Rate limits and concurrency

- Know your quota (requests/min, tokens/min) and cap in-flight calls with a semaphore / bulkhead so a burst cannot exhaust it for all users. `asyncio.Semaphore(n)` / `SemaphoreSlim` / `System.Threading.RateLimiting`.
- Batch/offline workloads: use a queue with controlled worker concurrency, or the provider's batch API for cost and quota relief.
- Surface 429s as metrics; sustained throttling is a capacity decision (`IAC-12`), not a retry-tuning problem.

## Fallbacks and degradation

Decide the degraded experience before the outage. In rough order of effort:

1. **Friendly error + retry later** (acceptable MVP floor; never expose raw provider errors or stack traces).
2. **Cached or static answer** for common questions.
3. **Non-LLM path** (keyword search, FAQ lookup, human handoff).
4. **Secondary model** (smaller model, or another region/provider) - prompts and parameters often need per-model tuning, so test the fallback; an untested fallback is not a fallback.
5. **Circuit breaker** so a failing dependency stops being called and recovers cleanly (`REL-06`; roadmap for most MVPs).

## Agent and loop bounds (P0)

Any `while True`, tool loop, ReAct/agent runner, or "retry until valid" loop needs **all three**: max iterations, max wall-clock time, max tokens/cost. Without them, one confusing input becomes an unbounded bill. Frameworks usually expose these (`max_iterations`, `max_turns`, recursion limits, `MaximumIterationsPerRequest`) - verify they are set, not defaulted. Also bound tool-call fan-out per step.

## Cost guardrails (P0)

- Per-request: `max_tokens` cap, input size limit (reject or truncate oversize user input), bounded retrieval k.
- Per-user/tenant: request or token quota and authentication on the endpoint (an open LLM endpoint is a free API for the internet).
- Account-level: provider budget/spend alert that pages a human. Tag resources for cost allocation.
- Record token usage per call - without it cost is invisible (`SDK-07`).
- Cache: provider prompt caching for large static prefixes, response cache for deterministic idempotent tasks, embedding cache.

## Long-running work

Gateways and platforms have request ceilings (for example an API gateway's default integration timeout around 29 seconds, serverless function maximums, load-balancer idle timeouts - verify current limits). Long LLM work should be async: accept the request, enqueue, return a job id, poll or push the result. Or stream tokens to keep the connection productive. Handle client disconnects and mid-stream failures (`REL-13`).

## Observability

One structured log/trace record per LLM call with: correlation/request id, provider request id, model id, prompt version, input/output/cached token counts, latency, stop reason, retry count, validation outcome, fallback used, user/tenant id (hashed if needed). **Do not log raw prompts/responses by default** - sample with redaction (`GOV-05`). Emit metrics: p50/p95 latency, error rate by class, 429 rate, validation-failure rate, fallback rate, refusal rate, tokens and spend per tenant/feature. Alert on error-rate, latency, throttling and spend. OpenTelemetry's GenAI semantic conventions are a good naming baseline; Microsoft.Extensions.AI has `UseOpenTelemetry()` middleware.

## Evals as a reliability tool

Because behaviour can change with a prompt edit or a provider-side update, a small **golden set** (15-30 cases for an MVP: happy paths, edge cases, known failures, a few adversarial prompts) run before each release is the minimum regression safety net (`REL-15`). Grade with exact-match / schema checks where possible, and LLM-as-judge only for fuzzy criteria (and spot-check the judge).

## Eval rigour (REL-17)

A golden set that runs once per case gives a false sense of safety, because the same input can pass on Monday and fail on Tuesday. Once the basic set exists, the next most valuable improvements are:

- **Repeat runs.** Run each case 3-5 times for any non-zero temperature, vision, or agent task, and report the pass *rate* and the spread, not one pass/fail. A prompt change that moves 4/5 to 5/5 on one run is noise.
- **Calibrated judge.** An LLM judge needs a rubric with concrete anchors, a check against 20-50 human-labelled examples (agreement rate), and ideally a different model family from the model being judged (models favour their own outputs). Randomize the order when it compares two answers (position bias).
- **No paid calls in CI by default.** Record real model responses once and replay them for unit and integration tests (deterministic, free, fast); run the live golden set as a separate, deliberate step before release. A test suite that silently calls a paid model on every push is both a cost leak and a flaky build.
- **Failures become cases.** Every production incident or user complaint about output quality becomes a new golden case.

## Checks

**REL-01 (P1; P0 if on a user request path with a default timeout > 60 s) Explicit timeouts on every model/network call.** Connect + read/total, sized to p99.

**REL-02 (P1) Retries are bounded, backoff + jitter, retryable-only, single layer.** `Retry-After` honored.

**REL-03 (P0) Every agent/tool/repair loop has max iterations, wall-clock and token/cost bounds.**

**REL-04 (P1) Rate limits handled; client-side concurrency cap.** Quota known and documented.

**REL-05 (P1) Defined degradation path and friendly errors.** No raw exceptions to users.

**REL-06 (P2) Circuit breaker and/or secondary model/region failover.** Roadmap item for most MVPs - record it.

**REL-07 (P1) Idempotency for side-effecting operations and tool calls.** Retries and queue redelivery cannot double-send, double-charge or double-write.

**REL-08 (P1) Long work is async or streamed; gateway/platform limits respected.**

**REL-09 (P1) Validation/repair loop is bounded** (1-2 attempts).

**REL-10 (P1) Structured per-call logging, metrics, and alerts** (see Observability). Token usage recorded.

**REL-11 (P0) Cost guardrails.** Output cap + input limit + auth + per-user quota (or at minimum a provider budget alert).

**REL-12 (P2) Caching and batch APIs used where they fit.**

**REL-13 (P1) Streaming interruption, partial and truncated output handled.**

**REL-14 (P2) Load/soak test at expected peak; capacity decision documented** (on-demand vs provisioned throughput).

**REL-15 (P1) Golden-set regression run on prompt/model/parameter changes.**

**REL-16 (P1) Health/readiness probes don't make paid LLM calls on every probe.** Probe dependencies cheaply or cache the result.

**REL-17 (P2) Eval rigour.** Repeated runs with pass rates for non-deterministic tasks; LLM judge calibrated against human labels; record/replay in CI instead of live paid calls; incidents become golden cases.

## Acceptable MVP shortcuts (record them)

- Friendly-error fallback only; no secondary model (`REL-05`, `REL-06`).
- In-process semaphore instead of a distributed rate limiter (`REL-04`).
- Manual golden-set run instead of CI (`REL-15`).
- Provider budget alert instead of per-tenant metering (`REL-11`) - *only* if the endpoint is authenticated and `max_tokens` is capped.
- Logging to stdout in structured JSON instead of full tracing (`REL-10`).
- Single run per golden case with a manual look at borderline results, instead of repeated runs and a calibrated judge (`REL-17`).

**Not acceptable to defer:** REL-03, REL-11 (minimum form), and timeouts on a user request path.
