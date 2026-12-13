# Messaging counts, long-chat confirmation, and phone pagination PRD

Status: completed and independently reviewed on 2026-12-01. R-1101–R-1105 passed; M1–M4 are documented with no unresolved issues. [Final project standing](../memory/messaging_counts/project_state.json). This PRD supersedes the variable 1–10-bubble **messaging default** in `docs/generation-scope.md`. It retains the existing phone-capture and exact-version human-review contracts in `docs/PHONE_SCREENSHOTS_AND_EPHEMERAL_AVATARS_PRD.md`.

## Objective and vocabulary

When a messaging count is unspecified, generate **exactly eight visible sent messages per artifact**. A user may request any positive count. A request whose selected count exceeds 20 visible messages waits for a separate, explicit user confirmation before expensive generation or rendering. Long mobile conversations remain in the selected phone profile's fixed native frame and continue across natural scroll captures with no dropped text.

One visible sent message is one `Content.messages` item and one chat bubble (or the platform's equivalent sent row). In user-facing messaging requests, an unqualified “exchange,” “turn,” “text,” “message,” or “bubble” means **one** such item. Thus “eight total exchanges” means eight visible messages, not eight sender–reply pairs. Internal `turn_plan.turns` are contiguous same-speaker runs; a burst may contain two or three bubbles and still contributes two or three to the visible count. Only an explicit “N back-and-forth pairs” in a two-sided chat means `2 × N` messages. A group or one-sided “pair” request that does not identify its intended structure requires clarification rather than an invented multiplier. Counts apply per artifact, not across `quantity`, and never count phone captures, adjacent sidebar previews, or UI chrome.

This PRD applies to `category: messaging` on supported mobile, desktop-app, and desktop-web routes. Other categories keep their current count defaults. Normal `generate --prompt` still invokes intent interpretation first; structured `--request` retains explicit fields. Keep existing invented-content, provenance, pending human review, and no-network rules. Saved versions, accepted bytes, and decisions remain unchanged.

## Requirements

### R-1101 — Exact eight-message default and count interpretation

If a new messaging request omits `message_count` or supplies null, normalize it to exact bounds `{minimum: 8, maximum: 8}` before turn planning. Apply this to prompt and structured requests, every artifact in `quantity`, and desktop as well as phone messaging. The default remains eight even if personas use bursts; only an explicit user count changes it. Interpret unqualified requested exchanges/turns/messages/texts/bubbles as visible message items. Interpret explicitly requested back-and-forth pairs as two items per pair only for a two-sided chat. Preserve one-sided chat instructions without inventing replies. Do not conflate `message_count`, `turn_plan.turns`, `quantity`, or `capture_count`.

**Acceptance:** Omitted/null messaging counts produce exactly eight `Content.messages` items and a saved `turn_plan.bubble_count` of eight. “Eight exchanges” and “eight turns” each yield eight items; “eight back-and-forth pairs” yields sixteen in a two-sided chat. A burst still counts each bubble. Two artifacts default to eight messages each. Other categories are unchanged.

### R-1102 — Explicit counts, feasibility, and continuity

Honor any explicit positive exact count or bounded range, including counts above 20, subject to R-1103 confirmation and existing render/resource checks. Resolve a range deterministically to one exact per-artifact count before generation; save that selection and enforce it through generator, local review, correction retries, connected parts, and unchanged-count revisions. An explicit revision count edit supersedes the prior selection in a new version. Reject contradictory participant minimums, one-sided/pair semantics, invalid ranges, and impossible layout/page limits with an actionable error; do not silently clamp to eight, 20, or a renderer limit and do not shorten requested messages merely to fit.

**Acceptance:** Exact 1, 12, 20, and 21-message requests retain those counts (21 after confirmation). Explicit ranges select reproducibly and remain stable through retries. An unchanged revision retains the saved count; an explicit count revision changes only its new version. Participant conflicts fail before content generation. Prior versions and decisions retain their bytes.

### R-1103 — Explicit confirmation above 20

After prompt intent or structured validation and exact count selection, but before scenario/persona/content model calls or rendering, compare each selected messaging count with 20. For any count above 20 without a matching **separate user action**, return a durable `confirmation_required` result containing the normalized request identity, selected per-artifact counts, and a clear way to confirm or cancel. The initial high count instruction itself, model text, a previous unrelated approval, or elapsed time is not confirmation. A later explicit confirmation is bound to that normalized request and the selected count(s), recorded internally, and permits generation to resume without selecting new counts. Reuse the saved confirmation across correction retries, resume, and revisions that keep the count and request identity; a count increase or materially changed request requires a new confirmation. A direct structured/API route must use the same gate as the CLI, so callers cannot bypass it. No artifact is accepted or published by this confirmation; exact-version human review remains separate.

**Acceptance:** A 20-message request starts without this confirmation; 21 messages returns `confirmation_required` before costly work and creates no rendered artifact. Confirming the displayed plan starts the same selected count; canceling leaves no generated artifact. Confirmation survives resume/retry and unchanged-count revision, while a changed count or request cannot reuse it. Prompt, structured, batch, and direct workflow paths enforce the same gate.

### R-1104 — Natural fixed-phone pagination for long chats

For new version-2 mobile messaging captures, render all selected messages and text into the existing selected iPhone or Android profile at its fixed native dimensions. Use the measured scroll-content splitter: prefer complete message boundaries; split an oversized message only at complete text-line boundaries; repeat fixed system/app chrome; preserve original text, message IDs, order, sender styling, and timestamps across captures. With omitted `capture_count`, use the deterministic minimum useful set under those rules. With an explicit count, require exactly that many distinct advancing useful captures or report a conflict. `quantity` still counts artifacts, and `capture_count` counts ordered pages per artifact. Existing resource limits may reject an oversized request with a clear limit reason, but may never truncate content or produce a tall substitute canvas.

**Acceptance:** A short eight-message conversation takes the useful number of fixed-size captures. A confirmed chat above 20 messages and an oversized single bubble produce successive native-size phone images with every required line complete and unoccluded on at least one capture, no missing or duplicated structured messages, and stable chrome/identity. An impossible exact `capture_count` or capture-limit conflict fails clearly. Historical phone captures retain their bytes.

### R-1105 — Verification and workflow standing

Add offline contract, intent, turn-planner, confirmation, resume/revision, participant-conflict, phone-pagination, and legacy tests. Exercise normal prompt and structured generation with offline model responses and local renderers; inspect a default eight-message artifact, exact/ranged counts, 20/21 boundary, a confirmed long phone chat, and an oversized bubble in iPhone and Android profiles. Verify source `Content.messages`, saved count/confirmation records, page manifest, line coverage, image dimensions, no-network behavior, pending human decision, and unchanged historical accepted hashes. Run the full suite and relevant desktop/phone reference verifiers on the final source. Reviewer reports requirement-specific evidence; Documenter saves standing. Declare completion only when all stages pass and no unresolved issues remain.

**Acceptance:** Tests and visual checks pass with recorded commands, exit codes, reference paths and hashes. No long chat generates before confirmation, no content is clipped or silently reduced, and historical accepted artifacts remain byte-identical. New references are unaccepted fixtures pending the normal exact-version human decision.

## Existing implementation seams

`app/synthdoc/contracts.py` currently fills a missing messaging `message_count` with 1–10 bounds; `intent_agent.py` documents that default. `personas.plan_turns` selects a bubble count and groups bubbles into internal turns. `new_workflow.py` enforces the selected `bubble_count`, saves turn plans, and handles revisions; `__main__.py` exposes normal prompt/request generation and resume commands. `phone_pagination.py` and `phone_rendering.py` already measure semantic/line boundaries inside fixed profiles and apply a configured capture limit. Extend these paths and update `docs/generation-scope.md` only after stage implementation passes review.

## Scope limits

This PRD does not redefine non-messaging social comments, email threads, customer-service tickets, or video chat counts. Confirmation for generation length is distinct from the later accept/reject/revise decision for an exact rendered artifact. Rendering remains local; no live messaging service or remote asset is used.
