# Document AI: OCR and LLM extraction (DOC-xx)

Contents: scope - checks DOC-01..06

Read for invoices, forms, IDs, contracts or any pipeline that turns documents into structured fields (Textract, Azure Document Intelligence, Document AI, OCR libraries, vision-LLM extraction). Sources reviewed in the research pass (2026-11-25): Microsoft Document Intelligence confidence guidance and an AWS Bedrock Data Automation + human-review architecture (partly verified).

## Checks

**DOC-01 (P1) Review thresholds are per field, not per document.** Critical fields (totals, account numbers, dates) use stricter thresholds than easy fields; fields with no confidence score default to human review; a documented route sends low-confidence items to a review queue.

**DOC-02 (P1; P0 when extracted values trigger payment or irreversible action) Deterministic business rules run after extraction.** Totals equal line-item sums, date ranges, checksum validation (IBAN, tax ids), master-data lookups; a failed rule routes to review instead of silently correcting or accepting.

**DOC-03 (P1) LLM-extracted values are grounded.** Each value is checked against OCR text or a bounding box in the source; model confidence alone does not detect fabricated values.

**DOC-04 (P2) Auto-approved documents are sampled for audit** so drift and silent errors are noticed.

**DOC-05 (P1) Size, page and format limits are enforced before the model call;** long documents are chunked; partial failures and retries do not duplicate or lose pages.

**DOC-06 (P1; P0 for regulated data) Personal data in source documents is minimised and retention is defined** (source images, extracted text, logs, evaluation sets); deletion requests reach every copy (`GOV-13`).
