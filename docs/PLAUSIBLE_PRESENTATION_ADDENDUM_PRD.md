# Plausible generated presentation addendum PRD

Status: new user request; planning only. Applies to future generated versions after implementation. This addendum supersedes the visible `.example` address and email decisions in R-904/R-905 of `PERSONA_WEB_HANDLES_AND_URLS_PRD.md` where they conflict. The user's later instruction to remove visible `example` and other fabrication cues takes priority. R-901–R-903 handle ownership and the completed historical work remain intact.

## Objective and boundary

New generated screenshots and other rendered artifacts should read as ordinary in-world material. The connected forum reference exposed `.example` in its browser bar; similar cues exist in desktop browser chrome, email addresses, fixtures, and some optional template labels. Keep scenario details invented, preserve provenance in internal records, and keep all rendering local and inert.

This changes presentation, validation, and generation inputs for **new artifact versions**. It does not rewrite accepted or previously saved bytes, change human acceptance/publication gates, create live accounts, send email, navigate to displayed addresses, fetch remote assets, or require a live domain-availability check. Earlier versions remain inspectable and decidable with their saved rendering contracts. A revision creates a new version and applies this policy to its new output while preserving the earlier version's bytes and decisions.

## Requirements

### R-1001 — Visible origin-cue policy

For new rendered screenshots, HTML, and PDF pages, remove system-added labels and boilerplate that signal fabrication, including visible `example`, `fake`, `synthetic`, `fictional`, `sample`, `demo`, fixture, training, or AI-generation wording when used as an origin cue. Apply this to browser bars, email addresses, headers, footers, badges, placeholder cards, and generated content. Do not show the literal word `example` anywhere in a new artifact; reject an explicit request that requires that word rather than silently changing requested prose. Other words remain allowed when they have a genuine in-world meaning, such as a medical specimen called a “sample”; they must not appear as provenance labels. Keep the rendered output free of hidden origin metadata where export formats expose it to ordinary document inspection; retain provenance, hashes, recipe versions, and decisions in local application records. The existing `visible_synthetic_marker: false` rule remains enforced.

**Acceptance:** New reference renders across screenshot and PDF/HTML paths contain no visible `example` or system origin cue in visible text, exported metadata, or the accessible presentation layer. Legitimate in-world prose with other words is preserved; generated origin disclaimers receive a targeted revision or failure rather than silent deletion.

### R-1002 — Plausible inert browser and email addresses

Version the address policy for new outputs. An invented site's display host is derived from its invented site name under a familiar public-style suffix (`.com`, `.org`, or `.net`) with a short, readable, bounded label and a page path matching the displayed page kind, title, and site. New email addresses use independently generated local parts and a coherent invented organization or mail host under the same public-style suffixes. Screen candidate hosts against a bundled offline denylist of known brands and reserved words, while recording that no offline list can prove uniqueness. A named platform's browser chrome may show that selected platform's recognizable host as interface context only; its displayed path must still agree with the shown community, channel, thread, post, or message. No new visible host, mailbox, or URL may contain `example`, `test`, `invalid`, `localhost`, a serial placeholder, or an origin cue. Do not copy a real person's address or imply that an invented account exists on a live service.

Treat all displayed addresses as **escaped inert text**, with no click, navigation, DNS query, HTTP request, email send, remote asset, or HTML interpolation. Validate explicit structured or prompted address inputs before rendering: reject unsafe schemes, ports, queries, fragments, traversal, control characters, unrelated site/host/path combinations, and reserved or cue-bearing domains. Do not silently rewrite an explicit `.example` request for a new version. Keep the separate plain-text body guard; address syntax belongs only in typed address/email fields. The common-suffix strategy improves appearance but cannot prove that a locally invented host or path is unregistered or unclaimed without a live lookup; record that limit internally and make no such claim in the artifact.

**Acceptance:** A new forum page, article, support page, social/video browser capture, email client view, and generic desktop web view show plausible, mutually consistent host/path or sender/recipient addresses with no visible `.example`. Prompt and structured explicit-address precedence is consistent. No network or mail action occurs. A saved legacy `.example` artifact remains byte-identical when inspected or decided.

### R-1003 — Natural localized timestamps

Keep canonical ISO 8601 timestamps, time zones, and message order in structured content and internal records. For new screenshots, format visible times at presentation time using the selected locale, time zone, capture time, and platform style: e.g. relative age where that platform uses it, clock times in chat, and readable date/time for article or email details. Do not show raw ISO strings, fixed fixture-era dates, contradictory relative ages, future-looking “ago” labels, or mixed time zones in one connected view. Preserve full machine timestamps for audit and series/revision checks. An explicit user date/time remains authoritative after validation and is displayed in a natural equivalent form.

**Acceptance:** A connected discussion has monotonically ordered stored timestamps and internally consistent visible ages and dates; phone system time, chat list time, post time, and desktop views agree with the capture time. At least two supported locales/time zones and the day boundary are checked. Historical captures keep their original text and bytes.

### R-1004 — New-version routing and continuity

Update prompt intent, structured contracts, generation instructions, versioned address and email creation, content validation, and rendering so R-1001–R-1003 apply to new versions on supported phone and desktop screenshots and normal PDFs. A revision of a saved `.example` artifact uses the new policy only for the new version, without changing identity-to-handle mapping or the prior version's ground truth, decisions, accepted bytes, and provenance. Persist the chosen address and timestamp presentation policy versions and any explicit-input conflict in internal records. Legacy saved artifacts use their saved contracts and stay readable. Keep normal generation through the current intent-first route and the Intake → Coder → Reviewer → Documenter workflow.

**Acceptance:** Equivalent prompt and structured inputs resolve to the same new policy; connected artifacts retain site, identity, handle, address, and chronological continuity. New versions have no visible origin-cue address or label; old versions and acceptance decisions remain unchanged.

### R-1005 — Verification and release evidence

Add focused offline tests for cue detection, address/email validation and consistency, no-network/no-send behavior, timestamp localization, intent precedence, connected series, revision, and legacy byte preservation. Render and visually inspect a connected forum discussion plus article, landing, support, Reddit, Instagram, X, YouTube comments/live chat, desktop email, generic webpage, phone capture, and normal PDF/HTML examples. Run the complete suite and relevant desktop, workplace, phone, and historical artifact verifiers on the final source snapshot. Reviewer cites requirement-specific source and render evidence; Documenter saves final standing with no unresolved issues before completion.

**Acceptance:** All required checks pass with recorded commands and outcomes; visual and extracted-text audits find no origin cues in new artifacts, address and time facts agree, no external I/O occurs, and previously accepted hashes remain unchanged. Reference renders remain unaccepted fixtures until the normal human review decision.

## Implementation boundaries and known source locations

`app/synthdoc/web_addresses.py`, `addressing.py`, `contracts.py`, `intent_agent.py`, and `new_workflow.py` currently enforce `.example` hosts and email fields. `fixtures.py` creates `@example.com` identity addresses. `rendering.py` and desktop templates display browser addresses; email templates display sender/recipient addresses. `social_presentation.py`, `webpage_presentation.py`, `chat_presentation.py`, `phone_rendering.py`, and platform templates select visible times. `templates/base.html` and optional marker blocks contain origin wording; `pdf.py` and `config.py` control exported provenance and visible markers. Use existing versioned rendering and legacy inspection paths rather than rewriting old artifacts.

## Release limits

Local generation cannot guarantee that a plausible public-style domain, mailbox, handle, or platform path is unclaimed. Display-only strings are never used to contact those endpoints. The limitation and synthetic provenance remain in internal records, not in the rendered artifact.
