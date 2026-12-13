# Output language and persona consistency PRD

Status: implemented and reviewed on 2026-11-30. See `memory/output-language/review.md` and `memory/output-language/standing.md` for execution evidence and retained draft findings.

## Objective

English is the default for generated artifacts. A different output language is used only when the user requests it through a natural-language instruction or a structured `language` field. The visible document or screenshot, including generated text, invented display names, timestamps, navigation, labels, and surrounding context, uses the selected language. Brand names, handles, addresses, codes, and verbatim user-supplied text may retain their required spelling. Speakers have distinct, natural personalities in every supported language without importing English slang into other languages.

## Scope

This release accepts any requested BCP-47 output language. The pipeline uses a language-specific model pass for invented display names and visible interface phrases. Known date locales use native month and relative-time terms; other languages use language-neutral numeric dates and 24-hour time. An explicit output locale remains a formatting preference and does not silently request translation of body prose. Existing saved artifacts remain byte-identical.

The intent-agent-first route, structured request route, LangGraph correction loop, local rendering, provenance, and exact-version human decision gate remain in force. No real names, organizations, data, or quotations are introduced.

## Ordered stages and requirement register

### L1 — Language contract and intent

- **L-101:** Default the output language to English. Accept any valid requested BCP-47 language through an explicit prompted language instruction or structured `language` field. Preserve explicit locale directives independently. Reject malformed codes and conflicting language instructions before generation.
- **L-102:** Carry the selected language into identity generation, time presentation, planning, content generation, quality review, rendering, and saved records. Invent display names appropriate to the selected language. Preserve supplied handles, addresses, codes, and exact quotations.

### L2 — Visible artifact consistency

- **L-201:** Generate the title, narrative, messages, fields, and other free text in the selected language. Review mixed-language prose and route failures through the bounded correction loop.
- **L-202:** Localize deterministic visible interface text and surrounding context in screenshots and document templates through a reviewed language map, including languages without a built-in translation table. A renderer must fail clearly if a non-English route has untranslated built-in interface prose; it must not publish a mixed-language result.
- **L-203:** Keep historical captures and accepted versions unchanged. New results remain pending an exact-artifact human decision.

### L3 — Multilingual persona quality and verification

- **L-301:** Assign distinct deterministic personas to speakers in every requested language. Express their differences through language-appropriate rhythm, directness, warmth, and message length. Do not insert English shorthand in other languages or derive personality from nationality or demographics.
- **L-302:** Add offline tests for English defaults, explicit language routing, supported and unsupported languages, localized names, time and chrome, mixed-language failures, persona distinction, persistence, and unchanged human review. Inspect a normal generated example when available. Record source and execution evidence, review failures, and final standing.

## Acceptance

For an unspecified-language request, a newly generated artifact is English throughout. For a Korean Discord desktop request, speaker names, messages, titles, navigation, surrounding rows, and timestamp presentation are Korean, except the Discord brand and permitted identifiers. An additional requested language outside the built-in locale table reaches the same reviewed rendering path with numeric time. A deliberately mixed-language draft fails review or rendering rather than receiving pending-human-review status. Offline tests pass, and the Documenter records any remaining quality limits.
