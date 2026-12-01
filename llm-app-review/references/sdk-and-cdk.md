# SDK and CDK / IaC Review (SDK-xx, IAC-xx)

Contents: Part A SDK hygiene (cross-language, Python, .NET, provider default gotchas, frameworks) - Part B IaC (AWS CDK, Azure, Terraform) - checks SDK-01..11, IAC-01..13 - MVP shortcuts

Provider and SDK defaults change. The numbers below are typical values at time of writing; when a finding hinges on a specific default, verify against the current SDK docs or source if you can.

---

# Part A - SDK usage

## Cross-language principles

- **Create clients once** and reuse them (module-level / DI singleton). Per-request construction defeats connection pooling, adds latency, and in .NET `new HttpClient()` per call risks socket exhaustion.
- **Set client-level timeouts and retries explicitly** - never rely on the defaults without knowing them (see gotcha table).
- **Handle typed errors**, not bare `except`/`catch (Exception)`: distinguish rate-limit, timeout/connection, auth, bad-request, server error, refusal. Capture the provider request id for support tickets.
- **Record usage metadata** (input/output/cached tokens) and the stop reason on every call.
- **Authenticate with identity** (IAM role, Managed Identity, workload identity) rather than long-lived keys; if keys, from a secret store.
- **Thin gateway.** Wrap provider/framework calls behind one small interface (`LlmGateway.complete(...)` / `IChatClient`). This is the cheapest hedge against provider change, makes testing with fakes trivial, and gives one place for timeouts, retries, logging, token accounting and prompt-version tagging.
- **Pin versions** with a lockfile. Many AI SDKs move fast; floating versions turn a Monday deploy into a surprise API change.

## Default-value gotchas (verify; these bite in production)

| SDK / platform | Gotcha | Action |
|---|---|---|
| Anthropic and OpenAI Python SDKs | Default request timeout is long (~10 min) and they auto-retry a couple of times by default | Set `timeout` and `max_retries` explicitly; don't layer more retries on top |
| `boto3` `bedrock-runtime` | Default read timeout is ~60 s - long generations fail with read timeout | `Config(read_timeout=120, connect_timeout=5, retries={"max_attempts": 3, "mode": "adaptive"})` |
| .NET `AddStandardResilienceHandler` | Defaults (~10 s per attempt, ~30 s total) cut off LLM calls; circuit-breaker sampling must be >= 2x attempt timeout | Configure `AttemptTimeout`, `TotalRequestTimeout`, `CircuitBreaker.SamplingDuration` |
| Azure.AI.OpenAI / OpenAI .NET (System.ClientModel) | Own retry policy and network timeout (~100 s) in the pipeline | Configure via client options; avoid stacking Polly on the same client |
| AWS Lambda | Default function timeout is 3 s | Set timeout to cover p99 LLM latency (`IAC-01`) |
| API gateways / load balancers | Hard or default request ceilings (e.g. ~29 s API Gateway default) | Async pattern or streaming (`IAC-02`, `REL-08`) |
| LangChain-style wrappers | Library defaults for `k`, `max_retries`, `timeout`, `temperature` | Read the defaults of the pinned version and set explicitly |

## Python specifics

- **Async frameworks (FastAPI, aiohttp):** use the async client (`AsyncAnthropic`, `AsyncOpenAI`, `AsyncAzureOpenAI`, `aioboto3`) or run blocking calls in a thread pool. A sync SDK call inside `async def` blocks the event loop and stalls every request on that worker.
- **boto3:** `bedrock-runtime` `converse`/`converse_stream` is the portable API across Bedrock model families; `invoke_model` needs a model-specific body (check `max_tokens` lives in the body). Catch `botocore.exceptions.ClientError` and branch on `Error.Code` (`ThrottlingException`, `ModelTimeoutException`, `ServiceUnavailableException`, `ModelNotReadyException`, `ValidationException`, `AccessDeniedException`).
- **requests:** has *no* default timeout - every `requests.get/post` needs `timeout=(connect, read)`.
- **Config:** `pydantic-settings` (or equivalent) with validation at startup; model id, temperature, max tokens, k, thresholds as settings.
- **Streaming:** use context managers so the connection closes on cancellation; propagate client disconnects.
- **Typing and validation:** pydantic models for outputs and tool arguments.
- **Deprecated imports in frameworks** (e.g. legacy LangChain module paths, old chain classes): check the pinned version's deprecation warnings; record migrations as debt.
- **Dependency pins:** `anthropic==x.y.z` or a lockfile (`uv.lock`, `poetry.lock`, `pip-compile --generate-hashes`).

## .NET specifics

- **DI lifetimes:** register LLM clients as singletons (they are thread-safe and pool connections); use `IHttpClientFactory` / typed clients for raw HTTP.
- **Prefer `Microsoft.Extensions.AI` abstractions** (`IChatClient`, `IEmbeddingGenerator`) where practical: composable middleware (`UseOpenTelemetry`, `UseLogging`, `UseFunctionInvocation`, caching) gives the "thin gateway" for free. Note whether the packages in use are prerelease and record that as debt.
- **Async all the way:** no `.Result`, `.Wait()`, `.GetAwaiter().GetResult()`; no `async void` (outside event handlers). Thread-pool starvation under load is a classic LLM-app outage because calls are slow.
- **CancellationToken** plumbed from the request through every SDK call so abandoned requests stop spending tokens.
- **Options pattern with `ValidateOnStart()`** for endpoint, deployment/model name, max tokens, temperature.
- **Azure credentials:** `DefaultAzureCredential` is convenient for local dev; in production prefer a specific credential (`ManagedIdentityCredential`) to avoid probing delays and ambiguous identity.
- **JSON:** `System.Text.Json` with `UnmappedMemberHandling = Disallow` and try/catch around deserialization of model output.
- **Semantic Kernel / Agent Framework:** verify function-calling auto-invoke is bounded, filters log without leaking prompts, and plugin functions are least-privilege (`GOV-03`).
- **Package versions:** central package management; no floating `*`; list prerelease AI packages explicitly in the register.

## Frameworks (LangChain, LlamaIndex, Semantic Kernel, etc.)

Review configuration, not philosophy: pinned version, explicit timeouts/retries/max tokens, bounded agent loops, no deprecated APIs, no unsafe deserialization flags, observability hooked up, and a seam (gateway) so the business logic is not welded to framework classes. Over-abstraction in an MVP is itself debt - note it only if it hides a P0/P1.

## Checks (SDK)

**SDK-01 (P1) Versions pinned and locked; prerelease AI packages recorded as debt.**

**SDK-02 (P1) Clients created once.** No per-request construction; `IHttpClientFactory` in .NET.

**SDK-03 (P1) Concurrency model correct.** Python: async client in async code. .NET: async all the way, `CancellationToken` plumbed, no `.Result`.

**SDK-04 (P1) Typed error handling.** No bare except / swallow-all catch; provider request id captured; distinct paths for rate-limit, timeout, auth, bad request, refusal.

**SDK-05 (P1) Client timeouts and retries set explicitly** (see gotcha table); single retry layer.

**SDK-06 (P1) Identity-based auth preferred;** keys only from a secret store.

**SDK-07 (P1) Usage and stop reason captured** on every call.

**SDK-08 (P2) Thin gateway abstraction;** deprecated framework APIs identified.

**SDK-09 (P2) Portable / middleware-friendly APIs used where valuable** (Bedrock Converse, `IChatClient` pipeline).

**SDK-10 (P1) Typed, validated configuration.** Model/params/limits in settings, validated at startup.

**SDK-11 (P2) Streaming handled with disposal and cancellation.**

---

# Part B - Infrastructure as code (AWS CDK primary; Azure and Terraform notes)

First confirm IaC was actually provided. If not, write "IaC not reviewed" rather than guessing. For CDK in Python / TypeScript / C#, review the synthesized intent: `cdk synth` output or the construct code.

Scanner coverage: CDK has the most rules; Terraform and Bicep get a basic set (wildcard IAM, public buckets/network access, secret parameters, local key auth, log retention). Everything else in this part is a manual read.

## AWS CDK review points

**Compute and timeouts**
- Lambda `timeout` set for LLM latency (default 3 s) and `memory_size` appropriate; large generations or RAG pipelines may need minutes - and then need async invocation, not a synchronous API Gateway integration (`IAC-01`, `IAC-02`).
- `reserved_concurrent_executions` to cap blast radius and protect Bedrock quotas/cost (`IAC-09`).

**Identity and permissions (P0)**
- IAM policies scoped: `bedrock:InvokeModel` / `InvokeModelWithResponseStream` on specific foundation-model or inference-profile ARNs, not `*` and never `bedrock:*`. Note: the Converse API uses the same invoke permissions. With cross-region inference profiles, the policy must cover the profile ARN and the underlying models in the profile's regions.
- Prefer `grant_*` helper methods (`secret.grant_read(fn)`, `bucket.grant_read(fn)`) over hand-written wildcards. No `AdministratorAccess` managed policies on workload roles.
- Knowledge Base / OpenSearch Serverless: data-access, network and encryption policies scoped to the roles that need them.

**Secrets (P0)**
- No plaintext secrets in `environment=` maps, no `SecretValue.unsafe_plain_text` / `UnsafePlainText`. Pass secret ARNs and read at runtime, or use ECS/Lambda secret references.

**State and data**
- `RemovalPolicy.DESTROY` and `auto_delete_objects` are fine in dev; in prod, stateful resources (vector stores, document buckets, DynamoDB, KB data sources) should `RETAIN` or snapshot. Gate by stage (`IAC-05`).
- Buckets: `block_public_access`, encryption (KMS if data class demands), versioning for source documents; no `public_read_access=True` (P0).
- Separate **stateful** and **stateless** stacks so redeploying code cannot touch data.

**Network and encryption**
- VPC endpoints / PrivateLink for `bedrock-runtime` where policy requires traffic to stay private. TLS everywhere. KMS keys with rotation for sensitive stores.

**Observability and cost**
- CloudWatch log groups with explicit retention (default is never expire, and logs may contain prompts), Lambda/API alarms (errors, throttles, duration near timeout), Bedrock metrics alarms (invocation throttles, client/server errors, latency), DLQ depth alarm, and an AWS Budget with alerts. Enable model invocation logging deliberately with retention and access control (it stores prompts/responses).
- Tag stacks (`Tags.of(app).add("cost-center", ...)`) for cost allocation.

**Guardrails**
- Bedrock Guardrails as a resource (`CfnGuardrail` or L2 where available) attached to calls - or document why not.

**Pipeline hygiene**
- Single `aws-cdk-lib` version, pinned; CDK CLI version compatible. Commit `cdk.context.json`.
- `cdk diff` in PR; policy-as-code in CI (`cdk-nag` AwsSolutions pack, `checkov`); suppressions justified inline and recorded.
- **Alpha / experimental constructs** (e.g. `aws_bedrock_alpha`, generative-AI construct libraries): pin exact versions, expect breaking changes, and register as debt (`IAC-11`).
- L1 (`Cfn*`) constructs are fine when L2 lacks a feature - but then defaults and validation are on you.

```python
# Minimal, reviewable CDK (Python) pattern for an LLM Lambda
fn = _lambda.Function(self, "ChatFn",
    runtime=_lambda.Runtime.PYTHON_3_12, handler="app.handler", code=_lambda.Code.from_asset("src"),
    timeout=Duration.seconds(90), memory_size=1024, reserved_concurrent_executions=10,
    tracing=_lambda.Tracing.ACTIVE,
    log_group=logs.LogGroup(self, "ChatFnLogs", retention=logs.RetentionDays.ONE_MONTH),
    environment={"MODEL_ID": model_id, "SECRET_ARN": secret.secret_arn},   # ARNs/ids only, no secret values
)
fn.add_to_role_policy(iam.PolicyStatement(
    actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
    resources=[f"arn:aws:bedrock:{self.region}::foundation-model/{model_id}"],   # scoped, not "*"
))
secret.grant_read(fn)
```

## Azure (Bicep / ARM / Terraform azurerm)

- Azure OpenAI / Foundry deployments: explicit model + version, **capacity (TPM)** sized to demand (`IAC-12`), content-filter policy attached.
- Managed Identity with role assignments (e.g. a Cognitive Services OpenAI User-type role) instead of API keys; disable local key auth where feasible.
- Private endpoints / network ACLs for the AI service, search, and storage when data class requires; Key Vault references instead of plaintext app settings.
- Diagnostic settings to Log Analytics with retention; budget alerts; App Service/Functions timeouts consistent with gateway limits (Azure front doors and App Service have idle/request ceilings).

## Terraform / other

- No secrets in `.tfvars` committed or in state without encryption/access control (state contains secrets in plaintext). Remote state with locking.
- Same IAM, network, retention and removal-protection questions as above (`prevent_destroy` lifecycle on stateful resources).
- Run `checkov`/`tfsec`/`trivy config` in CI.

## Checks (IaC)

**IAC-01 (P1) Compute timeout and memory fit LLM latency** (Lambda default 3 s).

**IAC-02 (P1) Front-door timeouts compatible** with the longest LLM path; async/streaming pattern where they are not.

**IAC-03 (P0) IAM least privilege.** No `*` actions/resources; model-ARN scoped invoke; scoped KB/vector/search access.

**IAC-04 (P0) No plaintext secrets** in templates, env maps or tfvars; secret references only.

**IAC-05 (P1) Stateful resources protected in prod** (RETAIN/snapshot/backups/`prevent_destroy`); destroy-style policies stage-gated.

**IAC-06 (P1; P0 if storage, an index or an endpoint is public without intent) Network and encryption.** No public buckets/collections/endpoints without intent; private connectivity and KMS where the data class needs it.

**IAC-07 (P1) Alarms exist** for errors, throttling, latency near timeout, DLQ depth, and spend budget.

**IAC-08 (P2) Guardrails and invocation logging defined as code**, with retention and access control.

**IAC-09 (P2) DLQ / buffering and reserved concurrency** for async LLM pipelines.

**IAC-10 (P2) Policy-as-code and diff in CI;** cost-allocation tags.

**IAC-11 (P2) Alpha/experimental constructs pinned and recorded;** single CDK lib version; context file committed; stateful/stateless split.

**IAC-12 (P1) Capacity and quotas** (Bedrock quotas, provisioned/cross-region profiles, Azure OpenAI TPM) documented or declared as code.

**IAC-13 (P2) Log retention set explicitly.**

## Acceptable MVP shortcuts (record them)

- Single-stack CDK app with no stateful/stateless split (`IAC-11`).
- Alarms limited to Lambda errors + one budget alert (`IAC-07`).
- cdk-nag run manually, not yet in CI (`IAC-10`).
- Default Bedrock guardrail or none *with* documented reason (`IAC-08`).
- Alpha constructs with exact pin (`IAC-11`).

**Not acceptable to defer:** IAC-03, IAC-04, public exposure in IAC-06.
