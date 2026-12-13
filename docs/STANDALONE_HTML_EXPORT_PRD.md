# Standalone HTML export PRD

Status: complete (HTML feature scope) — HE1–HE4 reviewed and documented; R-1801–R-1804 pass. The full application suite is not green: 15 PNG-only failures remain separate regression debt. See [final standing](../memory/standalone_html_export/project_state.json) and [completion record](../memory/standalone_html_export/HE4-documenter-closure.md) for that debt and retained historical/database limitations.

## Goal and scope

Allow `synthdoc generate` to produce a downloadable, self-contained `.html` artifact from the same locally authored template and reviewed content used for PNG or PDF. HTML is an explicit output choice; existing defaults stay unchanged. This applies to template-backed artifact categories on supported desktop and mobile surfaces, including a companion HTML view for version-2 phone capture sets. Versioned document and structured-record routes that are PDF-only remain PDF-only until they have an equivalent template-backed HTML route. HTML files are inert local views, not hosted websites or raw model-authored markup.

The visible HTML must contain no fabrication-origin cues or hidden generation metadata. Keep provenance, hashes, and approval decisions in internal records. Preserve historical captures and accepted bytes.

## R-1801 — Request and intent routing

Add `html` to the explicit output-format contract for eligible template-backed artifacts, including mixed `png`/`html` or `pdf`/`html` requests where the template supports both. Keep existing defaults and format order. Natural-language requests must still run the intent agent first; it may select HTML only when explicitly requested. Structured requests retain their stated formats. Reject unsupported combinations before model generation with a clear error. Version-2 phone requests that include HTML retain PNG captures and the normal phone review gate. Do not reinterpret a request for HTML as permission to generate model-authored HTML, scripts, or a hosted site.

**Acceptance:** Contract and intent tests cover HTML-only eligible routes, mixed formats, unchanged defaults, rejected PDF-only routes, and the version-2 phone companion rule.

## R-1802 — Safe, standalone rendering

Export the final template HTML as UTF-8 with inline CSS, escaped content, no scripts, forms, remote requests, local asset dependencies, or navigation. Add an offline content-security policy compatible with inline styling and approved embedded avatar images. Reuse existing presentation, time, activity, language, and visible-content validators. Save atomically and return path, format, template identity/version, viewport/device metadata where relevant, and SHA-256. A phone HTML companion must use the selected profile's dimensions, system UI and safe areas, and let the complete conversation or thread scroll within the phone frame; PNG capture pages retain their current behavior and bytes. Validate the exported file in a local browser with network blocked and detect missing required content.

**Acceptance:** Real local Chromium checks open exported HTML offline for representative desktop, mobile, and phone routes; all expected text appears, network requests are absent, content is escaped, phone geometry is correct, and no visible or accessible origin cue appears.

## R-1803 — Review, persistence, and packages

Treat HTML as a deliverable in draft records, integrity checks, revision history, connected packages, and exact-version human decisions. A generated HTML artifact remains pending with its sibling outputs; accepting a version publishes the same reviewed bytes, while reject/revise leaves old bytes untouched. Detect HTML tampering before approval or package publication. Extend the phone capture manifest and decision integrity checks for an optional HTML companion without weakening capture coverage or avatar cleanup. Do not auto-populate accepted or `output` folders during normal generation.

**Acceptance:** Offline workflow tests prove pending state, hash and manifest validation, acceptance/rejection/revision behavior, package handling, and unchanged previously accepted bytes.

## R-1804 — Operator guidance and final verification

Document how to request standalone HTML in `--prompt` and `--request`, which routes are eligible, the phone companion rule, where pending files appear, and how exact-version acceptance works. Add focused offline tests and run the applicable regression suite. The Intake stage plan assigns R-1801–R-1804 exactly once. Each stage runs Coder → Reviewer → Documenter; a failed review returns through Documenter to Coder within the attempt limit. Intake selects the next stage only after Documenter saves a passing standing. Close this PRD after all stages pass and final standing is saved.

**Acceptance:** Tests and browser checks pass on settled source; stage evidence, review history, and final project standing exist under `memory/standalone_html_export/`.
