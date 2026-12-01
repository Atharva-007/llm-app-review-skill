# MCP servers and clients (MCP-xx)

Contents: scope - what changed in the spec - checks MCP-01..08 - review method

Read when the project builds or consumes an MCP server/client (SDK `mcp`, `fastmcp`, `@modelcontextprotocol/*`, `ModelContextProtocol`, Spring AI MCP starters, `.mcp.json` used by the app at runtime). An `mcp.json` that only configures an IDE (`.cursor/`, `.vscode/`) is developer tooling, not the product. Spec facts are in `volatile-facts.md`; the MCP spec changes quickly - confirm the version the project targets. Sources used: the MCP authorization and security-best-practices pages (modelcontextprotocol.io) and the Cisco mcp-scanner analyzer list, as read by the research pass on 2026-11-25 (partly verified).

## Review method
1. List every tool/resource/prompt the server exposes, its input schema, what it touches (files, DB, network, shell, other APIs) and with whose credentials.
2. For clients: list every server the app connects to, who controls it, whether tool descriptions and outputs are shown to the model unfiltered, and whether write/network tools auto-run.
3. Apply the capability-graph check from `flow-tracing.md`: a client context that has untrusted content, sensitive tools and an outbound tool is the classic exfiltration setup.

## Checks

**MCP-01 (P0) The server accepts only tokens issued for itself and never forwards client tokens to upstream services ("token passthrough").** Audience (resource indicator) is validated; the server obtains its own correctly scoped upstream token.

**MCP-02 (P1; P0 when a handle grants access to another user's state) Server-side state handles (cart, workflow, session ids) are random, expiring and bound to the user identity from the token.** Possession of an id is not authentication.

**MCP-03 (P1; P0 for a remote server without authentication) Transport is secured.** Streamable HTTP validates `Origin` and authenticates every connection; local servers bind to 127.0.0.1; stdio servers run with least privilege and take credentials from the environment, not from tool arguments.

**MCP-04 (P0) Tool inputs are validated and authorized inside the server.** Types, ranges, allowed ids/paths/domains; no `eval`, shell or SQL built from model-controlled arguments; access control checked per call for the end user, not once per connection.

**MCP-05 (P1) Clients treat tool descriptions, annotations and outputs as untrusted.** Server allow-list; tool definitions pinned and re-approved when they change (tool poisoning / "rug pull"); `readOnlyHint`/`destructiveHint` are not trusted from unvetted servers; write and network tools are not auto-approved.

**MCP-06 (P1) Tool implementation matches its description and schema.** A tool documented as read-only that writes, or one whose docstring hides a side effect, is a finding (behavioural mismatch).

**MCP-07 (P1) Operational readiness.** Timeouts, rate limits, bounded output size, error handling that does not leak internals, structured logging of calls with user identity, version/spec compatibility.

**MCP-08 (P1) Authorization flow is correct where OAuth is used.** PKCE, exact `redirect_uri` match, single-use `state`, issuer validation, minimal scopes (no wildcard/"all"), per-client consent for proxy servers, no dynamic client registration abuse. SSRF protections when fetching metadata URLs.
