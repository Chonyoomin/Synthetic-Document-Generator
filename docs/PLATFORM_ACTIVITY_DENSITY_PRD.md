# Platform activity density PRD

Status: complete — AD1–AD4 implemented, reviewed and documented; R-1701–R-1704 pass. See [final standing](../memory/platform_activity_density/project_state.json) and [completion record](../memory/platform_activity_density/AD4-documenter-closure.md), including verification scope and the separate malformed production database limitation.

## Purpose and scope

Make generated interactive screenshots feel populated rather than repeatedly showing three or four neighboring items. Apply to supported email inboxes (Gmail, Outlook, Hotmail alias, Yahoo Mail, Apple Mail), messaging and AI chatbot desktop sidebars (including Slack, Teams, Discord, Telegram, WhatsApp, Messenger and Messages), forum threads (generic forum, Quora, Yahoo Answers and Yahoo News comments), social posts (Reddit, Instagram and X), and YouTube comments and livestream chat. Include mobile versions where those platforms already have a phone route. Ordinary noninteractive documents, articles, and landing pages are outside this activity change.

Activity is invented in-world content. Do not show fabrication-origin labels. Preserve internal provenance, hashes, the exact-version human decision gate, fixed phone profiles, and historical artifact bytes.

## R-1701 — Deterministic activity plan

For each new artifact, select a bounded activity level and platform-specific target counts from the job ID, artifact/story index, seed, surface and viewport. Vary counts and composition across artifacts but make a saved request reproducible. Persist the selected plan internally so generation, local validation, review, rendering and revisions use the same targets. An explicitly requested comment, reply, chat-message, or inbox-row count takes precedence; never inflate the selected conversation or requested post body. Keep `quantity`, message-count confirmation above 20, and phone `capture_count` semantics separate. Do not infer extra activity for noninteractive formats.

**Acceptance:** Offline tests prove deterministic replay, variation across seeds/artifacts, explicit-count precedence, unsupported-route isolation and saved-plan reuse on repair/revision.

## R-1702 — Populated and coherent content

For an unspecified count, request more surrounding activity than the current three-to-four-item default: varied inbox rows, nearby conversations, and platform-appropriate comments, answers or live-chat entries. Use several invented authors and varied wording, times and engagement figures. Email rows must have distinct sender/subject/summary combinations and remain consistent with the selected email and unread count. Forum and social replies must keep valid parent links, chronology, handles, platform-specific Q&A metadata and visible totals. For Yahoo Answers, preserve its historical date window and period-consistent UI. Avoid repeated filler and prevent counts from claiming fewer items than the displayed thread. Make local checks enforce the selected target and coherence; include the plan in generation and quality-review context.

**Acceptance:** Focused offline generation/review tests cover default varied activity and failures for missing/duplicate entries, inconsistent counts, invalid reply links or chronology, while explicit user counts remain unchanged.

## R-1703 — Platform presentation and capture fit

Populate the supported desktop sidebars and inboxes with the planned neighboring activity and show platform-appropriate engagement cues. Preserve the selected item as the visual focus. Render planned comments and replies with readable attribution, timestamps and hierarchy. Use existing native-size phone pagination for long mobile threads. On desktop, fit the selected activity within the requested viewport or fail clearly; never silently drop required entries, hide requested text, shrink it to illegibility or make a visible total contradict the content. Keep templates inert, escaped and free of external resources and fabrication cues. Do not change historical captures or unrelated templates.

**Acceptance:** Real local Chromium captures in light/dark and boundary viewports show populated activity on representative email, messaging, forum, social and video routes; clipped/overflow cases fail, and baseline captures remain byte-identical.

## R-1704 — Operator guidance and final verification

Document activity defaults, deterministic variation, explicit-count precedence, viewport limits, pending review and how to request a quieter or busier result. Add focused contract, workflow, persistence, renderer and regression tests. Intake assigns R-1701–R-1704 exactly once in ordered stages. For each stage run Coder → Reviewer → Documenter; failed reviews return through Documenter to Coder, and Intake chooses the next stage only after a documented pass. Close this PRD only after all four requirements pass and Documenter saves final standing.

**Acceptance:** The final applicable test suite and Chromium checks pass on the settled source; review and issue evidence plus durable standing exist under `memory/platform_activity_density/`.
