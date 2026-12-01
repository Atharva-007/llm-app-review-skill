# Text-to-SQL and analytics agents (SQL-xx)

Contents: scope - checks SQL-01..07

Read when a model writes SQL or queries that run against a database, including BI/analytics assistants and "chat with your data". Sources reviewed in the research pass (2026-11-25): the P2SQL prompt-to-SQL injection paper (arXiv 2308.01990) and Google ADK safety guidance (partly verified).

**SQL-01 (P0) The model's queries run under a dedicated read-only database role limited to approved schemas or views,** never the application's owner role.

**SQL-02 (P0) Generated SQL is parsed and allow-listed before execution:** a single `SELECT`, only allowed tables and columns, no DDL/DML, no multiple statements, no file or system functions (`COPY`, `pg_read_file` and similar). A regex blocklist alone is not a control.

**SQL-03 (P0 when data is multi-tenant or per-user) Row and tenant authorization is enforced server-side** (row-level security or the end user's own database identity), never by the prompt.

**SQL-04 (P1) Execution has limits:** statement timeout, row `LIMIT`, scan/cost caps (for example a bytes-billed cap on warehouses), concurrency limits.

**SQL-05 (P1) The model sees a curated schema or semantic layer,** not the full catalog; sensitive columns are excluded or masked.

**SQL-06 (P1) Query results are treated as untrusted when fed back to the model** (stored prompt injection in database contents).

**SQL-07 (P2) Generated SQL and the requesting user identity are logged** for audit and incident review.
