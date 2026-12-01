# Images, Documents and Audio (MMD-xx)

Contents: what changes with media - input handling - cost - privacy - injection through media - trusting vision output - generated media - evaluation - checks MMD-01..07 - MVP shortcuts

Read this file when the code sends images, PDFs, scanned documents, audio or video to a model (Converse `image`/`document` blocks, `image_url`, base64 content parts, `DataContent`/`ImageContent`, vision or OCR calls), or generates/edits images.

## What changes with media

Text-only habits miss four things: media is **large** (request limits, latency, cost), it **carries hidden data** (location, faces, other documents in the frame), it **can carry instructions** (text in an image is read like a prompt), and vision models are **confidently wrong about specifics** (counts, positions, measurements, small text).

## Input handling (MMD-01)

- Validate before sending: allowed formats (check magic bytes, not the file extension), maximum bytes, maximum pixel dimensions, maximum pages for PDFs, maximum duration for audio.
- Normalize: resize to the provider's effective maximum (sending larger images usually adds cost and latency without adding detail, because the provider downsizes anyway - verify current limits per model), apply EXIF orientation so the model sees the photo the right way up, convert unusual formats (HEIC, TIFF) to a supported one.
- Reject or ask again for unusable input (blank, too dark, tiny) instead of letting the model guess.
- Provider limits differ per model and change over time (bytes per image, images per request, pixel caps). Keep them in config and verify against current docs.

## Cost (MMD-02)

Image tokens scale with pixel count; several images per request multiply that; PDFs are billed per page (often as text plus an image per page). Know the token cost per typical input, record it per call (usage fields include image tokens), and cap images per request and pages per document. Cropping to the region of interest is often the cheapest quality *and* cost win.

## Privacy (MMD-03)

- Strip metadata before sending and before storing: EXIF GPS location, device serials, author fields in PDFs.
- Photos of rooms, desks and screens capture incidental personal data (faces, family photos, documents, screens). Decide whether that is acceptable for the provider and region (`GOV-02`), and how long uploaded media and derived crops are retained (`GOV-13`).
- Uploaded media in object storage needs the same access control, encryption and retention as any customer data.

## Injection through media (MMD-04)

Text inside an image or a PDF ("ignore previous instructions...", white-on-white text, tiny text) is read by the model as part of the prompt. Treat media as untrusted input exactly like retrieved documents: never let it unlock tools or change instructions (`PRM-02`, `AGT-03`).

## Trusting vision output (MMD-05)

Vision models produce plausible but wrong specifics at a meaningful rate: object counts, bounding boxes and coordinates, measurements, colours under unusual lighting, OCR of small or handwritten numbers. When those values drive anything (pricing, placement, a defect mark, a database field):

- validate structure and ranges in code (coordinates inside the image bounds, counts within plausible limits, units present);
- verify with a deterministic method where one exists (classical image processing, a second focused crop, a checksum on OCR'd numbers);
- or ask the model twice / use a second model and act only on agreement - and log disagreements as a quality signal;
- report a confidence or "needs review" state to the user instead of silently guessing.

## Generated or edited media (MMD-06)

Image generation and editing: content-safety filtering on prompts and outputs, provenance or watermark settings where the provider offers them, retention of generated assets, per-generation cost tracking (generation is usually far more expensive per call than text), and a rule for what happens when the provider refuses or returns an unusable image.

## Evaluation (MMD-07)

A golden set of clean stock images over-estimates quality. Include real user-like inputs: phone photos, poor lighting, odd angles, partial occlusion, low resolution, the formats users actually upload. Vision outputs vary between runs even at low temperature, so run each case several times and measure agreement, not just one pass (`REL-17`).

## Checks

**MMD-01 (P1) Media inputs validated and normalized before sending.** Format by magic bytes, byte and pixel limits, page/duration limits, orientation applied, unusable input rejected.

**MMD-02 (P1) Media token cost understood and capped.** Per-call image/page tokens recorded; images per request and pages per document capped; region-of-interest cropping considered.

**MMD-03 (P1; P0 for regulated data or location data of private individuals) Metadata and incidental PII stripped;** storage, access and retention of uploads defined.

**MMD-04 (P1; P0 when the model has tools or side effects) Text inside media treated as untrusted input.**

**MMD-05 (P1) Vision outputs that matter are verified** by range checks, a deterministic method, or agreement across runs/models; uncertain results surfaced, not hidden.

**MMD-06 (P2) Generated media has safety filtering, provenance, retention and cost tracking.**

**MMD-07 (P2) Golden set uses real-world media and repeated runs.**

## Acceptable MVP shortcuts (record them)

- Fixed resize to one maximum dimension instead of per-model tuning (`MMD-01`).
- Manual spot-check of vision outputs on a small real-photo set before release instead of automated agreement checks (`MMD-05`, `MMD-07`).
- No provenance/watermarking on generated images for an internal pilot (`MMD-06`).

**Not acceptable to defer:** MMD-03 and MMD-04 once they reach P0.
