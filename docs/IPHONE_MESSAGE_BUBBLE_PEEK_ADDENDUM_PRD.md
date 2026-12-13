# iPhone message-bubble peek addendum PRD

Status: completed and independently reviewed on 2026-12-01. R-1201–R-1203 passed; BP1/BP2 are documented with no unresolved issues. [Final project standing](../memory/phone_bubble_peek/project_state.json). This addendum amends the **new version-2 iPhone messaging screenshot** presentation in `PHONE_SCREENSHOTS_AND_EPHEMERAL_AVATARS_PRD.md` and `MESSAGING_COUNTS_AND_PHONE_PAGINATION_PRD.md`. Before this addendum, the renderer hid an ordinary message block unless it fit wholly on that capture. The later user instruction takes priority for this narrow visual behavior.

## Objective and scope

When a conversation continues below an iPhone screen, show the **start of the next message bubble peeking at the bottom of the scrollable conversation**, naturally cut by the fixed content-pane edge above the composer. The next ordered capture continues that same bubble. This should resemble a real phone screenshot while keeping every required message and text line complete somewhere in the capture set.

Apply this to newly rendered iPhone-profile messaging captures that need more than one screen. A final page with no next message has no peek requirement. The explicit 15-message conversation used for acceptance stays exactly 15 visible sent messages in the structured source. The default-eight rule, >20-message confirmation gate, Android presentation, other content categories, fixed device profile, and exact-version human review are unchanged. Historical screenshots, accepted files, manifests, decisions, and ground truth remain byte-identical.

## Requirements

### R-1201 — Natural next-bubble peek on iPhone

For each nonfinal capture of a new multi-page iPhone messaging conversation where another message begins below the fully shown content, leave a clearly visible top portion of that next bubble at the bottom edge of the conversation pane. Let the fixed pane/composer viewport clip the rest naturally. Do not hide the whole ordinary bubble, paint an artificial cut edge, add a continuation badge or page number, move the composer, extend the canvas, or render content over system safe areas. The following capture must show the same message continuing at a later scroll position; a partial top edge on that following capture is allowed as natural scrolling. Keep platform styling, sender identity, and fixed system/app chrome stable.

**Acceptance:** An exact 15-message iPhone conversation produces ordered native-size captures; each eligible nonfinal capture visibly previews the next bubble at the pane edge, and the next capture continues that same message. The partial bubble is a real portion of the rendered message block, not duplicated model text or a decorative placeholder. The final page does not need an artificial peek.

### R-1202 — Complete content and capture-set continuity

Choose useful advancing scroll offsets that permit the R-1201 peek without losing the existing whole-set coverage guarantee. Each required rendered text line must be fully visible and unobscured on at least one capture, even if a line or rounded bubble edge is partially cut in another. Preserve all 15 original `Content.messages` items, text, IDs, order, sender styling, and timestamps; keep `quantity` separate from page count. Omitted `capture_count` uses a deterministic useful set; an explicit count is exact only when useful advancing offsets can satisfy both the peek and complete-coverage rules, otherwise report a clear conflict. Preserve fixed iPhone dimensions and the configured capture limit; never shorten text, silently drop a message, or produce a tall replacement image.

**Acceptance:** The saved manifest maps the 15 source messages and every required line to complete coverage across pages, and each previewed bubble ID matches the continuing bubble on the next page. Re-rendering the same structured source/profile/template/browser inputs yields the same offsets and PNG hashes. Impossible exact page counts or resource limits fail without a partial pending/accepted set.

### R-1203 — Visual, regression, and historical verification

Add focused offline pagination/render tests and visually inspect a new exact 15-message iPhone capture set, including each nonfinal bottom edge and following page. Check native pixels, safe areas, natural clipping at the composer edge, source/line coverage, page order, deterministic hashes, no remote requests, and pending human review. Recheck a short one-page iPhone chat, an oversized bubble, Android messaging, and legacy inspection/decisions to ensure this visual change stays scoped. Run the relevant phone suite and full suite on the final source; compare historical accepted/output hashes. Reviewer records R-1201–R-1203 evidence; Documenter saves standing and unresolved issues. Declare completion only after passing review and final standing.

**Acceptance:** Visual and automated evidence confirms the peek and continuation, full text coverage, exactly 15 source messages, unchanged Android/one-page behavior, no network calls, and unchanged historical bytes. New references remain unaccepted fixtures under the normal exact-version human decision gate.

## Current implementation seams

`app/synthdoc/phone_rendering.py` measures message blocks and required text lines, then its capture oracle currently sets `visibility: hidden` on an ordinary block that is partly outside a page. A measured case already places the next bubble's top at about 607 pixels in a 637-pixel pane, but the oracle masks it and leaves a blank bottom edge. `app/synthdoc/phone_pagination.py` selects measured advancing offsets and checks useful coverage. `app/synthdoc/templates/phone.css` has a fixed `#phone-pane` and composer. The new iPhone behavior should preserve the line-level oracle and atomic capture-set manifest while allowing the visible partial next bubble. Existing messaging count and confirmation behavior lives in `contracts.py`, `personas.py`, and `new_workflow.py` and is not changed by this addendum.
