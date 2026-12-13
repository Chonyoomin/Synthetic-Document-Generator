# News-informed HTML generation pipeline PRD

Status: planned

## Goal

Give standalone HTML builds a dedicated generation path, separate from conversation generation. The shared Intent agent interprets natural-language requests first, then hands an explicit HTML brief to an HTML Builder agent. An HTML Eval agent reviews the rendered page for generic or implausible visual design and sends actionable changes back to the builder within a bounded loop. Preserve the existing pending human review, exact-version decision, internal provenance and offline export guarantees.

Use current article pages from [NPR](https://www.npr.org/2026/12/08/nx-s1-6069286/alexandria-ocasio-cortez-to-run-for-senate), [Fox News](https://www.foxnews.com/politics/alexandria-ocasio-cortez-announces-senate-campaign), [BBC News](https://www.bbc.com/news/articles/cm3wg2131z7yo), and [The Washington Post](https://www.washingtonpost.com/politics/2026/12/08/ocasio-cortezs-senate-decision-threatens-fracture-progressive-path-presidency/) as internal design references, inspected on 2026-12-08. Reference observations are design evidence only. Do not import their text, photos, logos, CSS, fonts, scripts, or other assets into generated files. Visible publisher names, authors, URLs, and story details remain invented and internally consistent under the standing project rules.

## R-1901 — Reference-driven news designs

Record a compact reference profile for each named publisher: masthead and navigation hierarchy, article column geometry, headline/deck/byline/date treatment, section labels, related-story modules, advertisement spacing, typography and restrained palette. Build distinct local news article styles from those profiles, plus a neutral editorial fallback. Keep URLs consistent with the invented visible publisher and article title. Support desktop and responsive narrow layouts without clipping required text. Never ship downloaded source assets or live-site dependencies. Avoid a single generic card-heavy design, arbitrary gradients, excessive rounding, decorative AI imagery, or a saturated palette unsupported by the chosen reference.

**Acceptance:** Source-attributed internal reference notes and local templates exist for all four styles; offline browser renders show distinct article compositions at desktop and narrow widths, readable text, consistent invented addresses, no external assets or origin cues, and no changes to historical captures.

## R-1902 — Intent collaboration and pipeline separation

For `synthdoc generate --prompt`, run Intent before any planning, building, or evaluation. For structured `--request`, preserve explicit category, content and format fields. Route a request containing HTML to a dedicated `HtmlWorkflow` LangGraph; do not invoke the conversation `ArtifactWorkflow` graph or its scenario, persona, turn-planning, conversation generation or conversation review nodes. Requests without HTML retain existing routes and defaults. Intent supplies the HTML Builder with the user's topic, page purpose, requested publisher reference (if any), page type, viewport, tone, content constraints, format order and visual priorities. An explicit publisher reference selects that internal design profile; an omitted reference selects a fitting neutral profile. Mixed HTML/PNG/PDF requests use one reviewed HTML source and preserve requested output order. Reject unsupported combinations before model work.

**Acceptance:** Offline routing tests prove Intent-first prompt behavior, structured-request authority, HTML isolation from conversation graph calls, unchanged non-HTML routing, explicit/omitted reference selection, and mixed-format order.

## R-1903 — HTML Builder agent and safe output

Implement an HTML Builder model call through the existing LangChain backend. The builder creates a structured page draft and design specification from the Intent brief, with invented content only and no real-world source material. A local trusted renderer composes its HTML/CSS using the selected design profile; untrusted model HTML, scripts, external resources, and navigation remain rejected. The independent HTML graph handles content generation, build, local validation and rendering without relying on conversation pipeline state. Keep the standalone file self-contained, accessible, UTF-8, offline, with the existing restrictive CSP, required-text verification, SHA-256 and internal template/brief provenance. Keep all generated files pending human review.

**Acceptance:** LangChain call and LangGraph node tests cover builder inputs/outputs, invented-content guards, news styles, mixed exports, malformed drafts, safe escaping, no network, and draft metadata. A real local Chromium check verifies representative results.

## R-1904 — HTML Eval and bounded visual repair

Implement a separate HTML Eval agent in the HTML graph. It reads the builder brief, final HTML and local Chromium observations or screenshots, then produces structured, evidence-based findings for AI-looking visual artifacts and request mismatches. Check typography hierarchy, spacing, alignment, density, palette, component shape, image treatment, site consistency, responsive fit, and visible origin cues. Pair model judgment with deterministic checks for external resources, hidden/clipped required text and exact content. Feed actionable findings back to the builder for at most the configured attempts; persist each attempt, finding and fix. Failed attempts stay drafts/quarantined with unresolved issues, and no failed version can be accepted. A clean result proceeds to existing exact-version human review; approval still requires the user's explicit decision.

**Acceptance:** Offline tests demonstrate an obviously generic/AI-looking draft is revised, a good editorial page passes, a persistent defect stops at the limit with saved issues, and HTML Eval never substitutes for human approval.

## R-1905 — Integration, guidance and final verification

Make `generate`, `orchestrate --plan-only`, inspect, revise, accept/reject and connected package flows recognize the separate HTML path and its exact reviewed bytes without changing already accepted artifacts. Document supported requests, publisher reference selection, the builder/evaluator loop and pending paths. Run focused offline contract, intent, graph, renderer, decision and package tests plus local Chromium checks. Record any unrelated full-suite failures separately without claiming a green global suite. Intake assigns R-1901–R-1905 exactly once in ordered stages. Each stage runs Coder → Reviewer → Documenter; failed review returns through Documenter to Coder within the attempt limit. Intake advances only after a documented pass. Completion requires all five requirements to pass and final standing saved under `memory/news_html_pipeline/`.

**Acceptance:** Final applicable tests pass on settled source, real browser checks cover all four news designs and responsive layouts, exact-version integrity checks pass, accepted historical bytes remain unchanged, and durable standing records the result and limits.
