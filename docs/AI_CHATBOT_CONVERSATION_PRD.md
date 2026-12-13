# AI chatbot conversation format PRD

Status: complete — AC1–AC4 implemented, reviewed and documented; R-1601–R-1604 pass. See [final standing](../memory/ai_chatbot_conversation/project_state.json) and [completion record](../memory/ai_chatbot_conversation/AC4-documenter-closure.md) for verification and retained production database/historical-path limitations.

## Purpose

Add a generic desktop AI chatbot conversation screenshot. The format presents one human user speaking with one AI assistant persona in an application window. It does not impersonate a named commercial service or imply that a real service hosted the exchange. Generated content uses invented people and details. Visible captures contain no fabrication-origin labels; provenance and review decisions stay in internal records. Normal outputs remain pending until the user accepts that exact version.

## R-1601 — Route and request contract

Register `messaging/ai_chatbot` as a PNG `desktop_app` format. Natural-language requests for an AI chatbot exchange route through the intent agent to this format before scenario planning. Structured requests can specify it directly. Preserve explicit message counts and the existing eight-message default, including the existing confirmation gate for requests above 20 messages. Accept an optional assistant persona with a display name and concise voice guidance; use `Assistant` and a clear, helpful voice by default. Reject unsupported surfaces, output formats, participant counts, and conflicting persona settings. Existing messaging platforms retain their routes.

**Acceptance:** Offline contract and intent tests cover explicit and default routes, persona fields, conflicting inputs, unsupported surfaces, and regression for ordinary messaging.

## R-1602 — Conversation roles and content

Plan one user and one assistant speaker. A normal thread begins with the user and alternates user/assistant for the requested visible message count. The assistant's replies follow the selected persona, address the preceding user message, and read as AI responses rather than human texting. The visible sender labels are `You` and the persona display name. Validate the message count, sender sequence, and roles locally and include these checks in quality review. Keep scenario and identity details internally consistent; retain the project's invented-data and safety constraints.

**Acceptance:** Offline planning, content-validation, and review tests reject wrong speakers, ordering, or counts and verify that persona guidance reaches generation and review.

## R-1603 — Desktop presentation

Render a dedicated, generic AI assistant desktop application interface with a conversation sidebar, active thread, distinct user and assistant messages, and a composer. The UI should show a plausible application capture without a browser address or fabrication-origin labels. Escape untrusted text, block external resources, and fail when required conversation text is clipped. Keep internal provenance and hashes outside the PNG. Do not alter existing templates or accepted artifact bytes.

**Acceptance:** An offline fixture renders to PNG at the default desktop viewport; inspect the image and verify every message is visible. Existing desktop messaging rendering still passes focused tests.

## R-1604 — Documentation and release verification

Document the route, assistant persona input, defaults, supported surface, and review gate in the operator guidance and generation scope. Add focused offline tests for routing, planning, validation, rendering, and regressions. Intake must assign every requirement exactly once to ordered stages. Run Coder → Reviewer → Documenter for each stage; Documenter records issues and standing before Intake selects the next stage. Close only after all stages pass review and final standing is saved.

**Acceptance:** Tests and visual inspection pass on final source, and durable stage plan, reviews, issues, and standing exist under `memory/ai_chatbot_conversation/`.
