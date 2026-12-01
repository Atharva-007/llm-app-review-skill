# RAG Review (RAG-xx)

Contents: how to trace a RAG system - ingestion - retrieval and authorization - generation - evaluation - operations - checks RAG-01..13 - anti-patterns - MVP shortcuts

Only apply this file if the code does retrieval (vector store, search index, knowledge base, document Q&A).

## Trace the pipeline first

Walk the data end to end and note where each stage lives in the code:

`source docs -> parse -> clean/scrub -> chunk -> enrich metadata -> embed -> index` (ingestion)
`question -> (rewrite) -> embed -> retrieve -> (filter/rerank) -> assemble context -> prompt -> LLM -> validate -> cite` (query)

Most RAG defects are at the seams: ingestion that is not repeatable, retrieval that ignores who is asking, and generation that cannot say "I don't know".

## Ingestion

- **Parsing quality drives everything.** PDFs, tables and scanned docs often parse badly. Spot-check a few parsed documents; garbage in chunks means garbage answers.
- **Chunking** should fit the document type: structure-aware (headings, sections, rows) beats fixed character windows for manuals, policies and FAQs. Overlap should be deliberate, not default. Fixed-size chunking is an acceptable MVP shortcut if recorded.
- **Metadata** stored with each chunk: source id/URL, document id, section, version/date, language, and **access-control attributes** (tenant, group, classification). Without it you cannot filter, cite, update, delete or authorize.
- **Idempotent re-ingestion.** Re-running ingestion must not duplicate chunks (stable chunk ids derived from doc id + position/hash). Updates replace; deletions propagate.
- **Embedding model is part of the index.** Record model name and dimension with the index. Changing the model means re-embedding everything; mixed-model vectors silently degrade retrieval. Use a versioned index name so you can build new and switch (blue/green).
- **Scrub or classify sensitive data before indexing** (PII, secrets, credentials found in docs). Once embedded and retrievable by anyone, it is exposed.

## Retrieval and authorization

- **Authorization is enforced at query time, server-side, from the authenticated identity** - as a metadata filter in the vector/search query itself. Never rely on: the model to withhold documents, a filter passed from the browser, or post-filtering after the model has already seen the content.

```sql
-- pgvector: tenant + ACL enforced in the query, k bounded, distance threshold applied
SELECT id, content, source, embedding <=> $1 AS distance
FROM chunks
WHERE tenant_id = $2 AND acl && $3          -- from the authenticated principal, not from the request body
ORDER BY embedding <=> $1
LIMIT $4;                                   -- k from config
```
```python
# Azure AI Search: filter built from claims, not user text
filter_expr = f"tenant_id eq '{principal.tenant_id}' and group_ids/any(g: search.in(g, '{','.join(principal.groups)}'))"
# (escape/validate values; prefer parameterized filters where the SDK offers them)
```

- **Top-k and thresholds are chosen, not defaulted.** Many libraries default `k=4`. Set k per task and apply a similarity/score threshold so weak matches are not presented as context.
- **Hybrid search (keyword + vector) and reranking** often give the largest quality jump for the least work - especially for IDs, product codes and exact terms that embeddings miss. Reasonable to defer for an MVP; record it.
- **Query rewriting / multi-query / MMR** are optional improvements; verify they are bounded (each adds an LLM call and latency).
- **Multi-tenant isolation.** Separate index/namespace per tenant for high sensitivity; metadata filter plus tests for lower sensitivity. Test that tenant A cannot retrieve tenant B's chunks.

## Generation

- **Retrieved text is untrusted data.** Documents can contain instructions (indirect prompt injection). Delimit them as data and tell the model not to follow instructions inside (`PRM-02`, `RAG-02`).
- **Define the no-answer path.** If no chunk passes the threshold, do not call the LLM with empty context and hope; return a fixed "I couldn't find that" or escalate (`RAG-03`).
- **Context assembly:** dedupe near-identical chunks, order by relevance, cap total tokens, and truncate by dropping whole low-ranked chunks rather than cutting mid-chunk. Placing the most relevant material at the start and end of the context tends to work better than burying it in the middle. Do not stuff entire documents.
- **Citations:** return the chunk/document ids used, and verify cited ids are within the retrieved set (the model can invent a citation).
- **Staleness and conflicts:** include doc date/version in context when it matters; instruct the model how to treat conflicting sources.

## Evaluation (keep it small, keep it real)

- Build a **golden set of 20-50 real questions** with expected source documents and reference answers, drawn from actual user questions. This is the single highest-value quality asset and a perfectly acceptable MVP eval.
- **Measure retrieval and generation separately.** Retrieval: recall@k / hit rate / MRR against expected sources. Generation: faithfulness (is every claim supported by the context?), answer relevance, abstention correctness. A wrong answer with perfect retrieval is a prompt problem; with bad retrieval it is a chunking/embedding/search problem.
- **Re-run on every change** to chunking, embedding model, k, reranker, prompt or model. Tooling options: Ragas, DeepEval, promptfoo, Azure AI Evaluation, Bedrock evaluations, LangSmith/Langfuse - or a 50-line script. The tool matters less than having the set.

## Operations

- Freshness: how stale can an answer be? Is there a scheduled or event-driven re-ingest, and does failure alert someone?
- Backup / rebuild: can the index be rebuilt from source in a documented time? (Often better than backing up vectors.)
- Cost: cache embeddings for unchanged chunks; do not re-embed on every run; cache embeddings of frequent queries if volume warrants.
- Latency budget: embed + search + rerank + generation each get a budget; log per-stage timings.
- Do not load or build the index at import time or per request; load once at startup/warm path.

## Checks

**RAG-01 (P0) Authorization enforced at retrieval.** ACL/tenant filter applied inside the query using the authenticated principal. *Why:* otherwise any user can extract any indexed document by asking.

**RAG-02 (P0) Retrieved content treated as untrusted.** Delimited as data; model has no privileged tools that retrieved text could hijack; see `GOV-03`.

**RAG-03 (P1) No-result / low-confidence path.** Score threshold + abstention behaviour; tested with an off-topic question.

**RAG-04 (P1) Chunking fits the content and metadata is stored.** Source, doc id, version, ACL, timestamps on each chunk.

**RAG-05 (P1) Embedding model and dimension pinned and recorded; index versioned.** A re-embed plan exists.

**RAG-06 (P1) Ingestion is idempotent and observable.** Stable chunk ids; updates and deletes propagate (including erasure requests); failures alert.

**RAG-07 (P1) Retrieval and generation evaluated separately on a golden set.** Re-run on each change. (Small and manual is fine for MVP - record it if absent.)

**RAG-08 (P2) Retrieval tuning considered.** Hybrid search, reranking, k, MMR, query rewriting - chosen, not left at library defaults.

**RAG-09 (P1) Citations returned and verified** against the retrieved set.

**RAG-10 (P1) Context budget managed.** Dedupe, order, cap, truncate by chunk.

**RAG-11 (P0) No unsafe deserialization or remote-code flags; vector store secured.** Flag `pickle.load`, `allow_dangerous_deserialization=True` (e.g. loading a FAISS index of unknown origin), `trust_remote_code=True`. Vector DB / search service requires authentication, is not publicly exposed, encrypted at rest.

**RAG-12 (P2) Freshness SLA, backup/rebuild runbook, embedding cache, latency budget.**

**RAG-13 (P1; P0 for regulated or customer-confidential data) Sensitive data scrubbed or classified before indexing.** Data class of the corpus is documented and matches what the provider/region is approved for (`GOV-02`).

## Common anti-patterns (quick grep list)

- `similarity_search(query)` with no `k`, no filter, no threshold.
- Embedding the corpus (or loading the index) inside the request handler.
- Whole-document context stuffing "because the context window is big".
- Retrieval filter taken from request JSON (`filters=body["filters"]`).
- Citations generated by the model and never checked.
- Different embedding models for indexing and querying.
- Delete/update in the source system with no corresponding index operation.
- `FAISS.load_local(..., allow_dangerous_deserialization=True)` on a downloadable or shared file.

## Acceptable MVP shortcuts (record them)

- Fixed-size chunking with overlap; vector-only search; no reranker (`RAG-04`, `RAG-08`).
- pgvector / in-process store instead of a managed service, if size and tenancy allow.
- Manual golden-set run before release instead of CI (`RAG-07`).
- Full re-ingest nightly instead of incremental updates (`RAG-06`) - but deletions must still propagate.

**Not acceptable to defer:** RAG-01, RAG-02, RAG-11, and RAG-13 for sensitive data.
