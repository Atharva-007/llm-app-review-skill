# Voice and realtime AI (VOI-xx)

Contents: scope - checks VOI-01..06

Read for speech-to-text, text-to-speech, realtime audio APIs, phone/WebRTC voice agents. Figures and limits below were reported by a research pass on 2026-11-25 from OpenAI Realtime documentation and secondary articles; provider limits change, so verify before quoting (see `volatile-facts.md`).

## Checks

**VOI-01 (P1) A latency budget exists and is measured per stage** (capture, speech-to-text, model, tool calls, text-to-speech, network). A commonly cited target is under about one second to first audio at the median (secondary source); slow tool calls play an acknowledgement instead of silence; echo cancellation prevents the agent interrupting itself.

**VOI-02 (P1) Barge-in is handled.** When the user interrupts, playback stops and the conversation state is truncated to what was actually played (for example `conversation.item.truncate` with the played duration on WebSocket integrations; WebRTC/SIP clients handle this automatically).

**VOI-03 (P1) Sessions have limits and recovery.** Provider session caps (60 minutes reported for one realtime API), reconnect with context carry-over, truncation/retention settings, per-session and per-user cost caps (realtime pricing is per audio token, not per minute).

**VOI-04 (P1; P0 when the agent has tools or sensitive data) Audio and transcripts are untrusted input.** Spoken or hidden-audio prompt injection is a documented risk; gate tools and data access on the same rules as typed text.

**VOI-05 (P1; P0 for outbound calling or recording without consent) Consent, disclosure and retention are handled.** AI-generated voices count as artificial voices for US telemarketing consent rules (FCC 2024); recording-consent laws vary by jurisdiction; EU transparency duties require telling people they are talking to AI at the start (verify dates, see `volatile-facts.md`); recordings and transcripts are personal data with defined retention.

**VOI-06 (P2) Browser clients never hold long-lived provider keys.** Use short-lived (ephemeral) credentials minted by the backend (the exact mechanism varies by provider; unverified for any specific one).
