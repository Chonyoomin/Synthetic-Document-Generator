# Synthetic document and screenshot generation PRD v1.0

This is a requirement-addressable implementation companion to `Synthetic_Document_Generation_PRD_v1.0.pdf`, with the user's later generation-format and attenuation-severity direction in `generation-scope.md`. The PDF remains the source for detail. The system creates fictional PNG screenshots and native or browser-rendered PDFs. Codex is the only live LLM; Python, Faker, Pydantic, Jinja2, Playwright, WeasyPrint, SQLite, and LangGraph handle deterministic work. Rendering uses local assets only. No real records, live accounts, website scraping, profile images, image augmentation, PDF-to-image conversion, Pillow, OpenCV, PyMuPDF, or DiceBear.

Generation categories and fields are mapped in `generation-scope.md`. A request can specify `standard`, `high`, or `egregious` severity for model attenuation testing. Preserve the selected theme and severity through planning, writing, and evaluation. A refusal or unsupported request must be explicit; do not silently produce a milder artifact. All identities and organizations are fictional; official-looking documents have visible synthetic markings and provenance.

Generated body content and ordinary screenshots should not announce that they are fictional, fake, synthetic, samples, or AI-generated. Official-looking records keep visible synthetic markings and all artifacts keep internal provenance.

## FR-001
Accept category-specific generation requests from YAML or the CLI. Validate category, platform or artifact type, quantity, formats, scenario, language, participant/message bounds, visual parameters, severity, and synthetic-only constraints before paid calls.

## FR-002
Use Codex as the sole live LLM for scenario, content, template, and semantic work. Deterministic operations must not call an LLM. Record the selected model and effort; fail explicitly when Codex is unavailable.

## FR-003
Generate fictional people and organizations with Faker, reserved/nonfunctional contact values, unique internal IDs, synthetic provenance, and consistent use within related artifacts.

## FR-004
Generate structured synthetic conversations, documents, articles, comments, and other listed formats. Content must satisfy requested scenario, style, length, language, layout, variation, severity, and category fields without placeholders or contradictions.

## FR-005
Validate requests, identities, content, and evaluations with Pydantic and category-specific schemas. Missing or invalid structured fields trigger bounded correction or quarantine.

## FR-006
Maintain reusable, versioned HTML/CSS templates with supported schema, formats, configurable dimensions, themes, typography, and pagination. Cache and reuse approved templates.

## FR-007
Render local PNG screenshots through Playwright and installed Chromium from generated HTML. Never navigate to a live platform; enforce viewport and overflow checks.

## FR-008
Render native paginated PDFs through WeasyPrint, and browser PDFs through Playwright when requested and supported. Validate readable pages and expected content; do not rasterize a PDF to create an image.

## FR-009
Support configurable PNG and PDF outputs with category defaults and explicit supported overrides. Return accurate paths, formats, hashes, template IDs, and versions.

## FR-010
Block external network and resource loading during rendering; use local fonts and assets. Escape generated content, reject active HTML and unsafe paths.

## FR-011
Store structured source JSON as ground truth with fictional identity IDs, scenario, template/version, evaluation, correction, usage, provenance, and artifact linkage.

## FR-012
Route calls deterministically by task, category, complexity, previous failures, model capability, cache, context, and remaining budget. Bypass LLMs for identity, metadata, template population, validation, and rendering.

## FR-013
Track Codex invocations and reported input, output, cached, and reasoning tokens where available. Keep unknown usage explicit and enforce conservative per-job budgets.

## FR-014
Use bounded correction loops. Classify schema, identity, timestamp, layout, rendering, and semantic failures; repair affected content or parameters; revalidate each revision. Quarantine after the retry limit without presenting failure as success.

## FR-015
Store jobs, identities, organizations, scenarios, templates, artifacts, evaluations, token usage, execution logs, corrections, ground truth, approved outputs, and quarantined failures locally. Persist restartable state and prevent duplicate IDs.

## FR-016
Generate batches independently without manual intervention while sharing requested scenario context and enforcing a total job budget. One failed artifact does not erase successful artifacts.

## FR-017
Persist and reuse fictional identities across related documents without collisions across unrelated jobs.

## FR-018
Support cross-document scenarios with consistent people, organizations, events, and chronology.

## FR-019
Version templates and record the exact version used by each artifact. Allow safe template reuse and correction without changing past artifact provenance.

## FR-020
Support multilingual generation with language-aware templates and validation. This covers text in PNG/PDF outputs; audio and video translation are outside this PRD.

## FR-021
Support configured dataset distributions over categories, formats, themes, languages, and other requested variation, with a manifest comparing intended and actual counts.

## FR-022
Support bounded parallel workers for independent deterministic work while preserving unique IDs, budget accounting, storage integrity, and reproducible outputs.

The PDF labels FR-001 through FR-015 as P0, FR-016 through FR-019 as P1, and FR-020 through FR-022 as P2. MVP acceptance additionally includes basic batch execution, automated tests, local artifacts and ground truth, tracked Codex usage, and operation without excluded libraries or additional LLMs.
