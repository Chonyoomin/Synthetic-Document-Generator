# Persona punctuation and grammar PRD

Status: implemented and reviewed on 2026-12-01. See `memory/persona_punctuation_grammar/review.md` and `memory/persona_punctuation_grammar/standing.md` for execution evidence.

## Objective

In conversational artifacts, each invented speaker can have a recognizable typing style tied to their personality. Some speakers routinely omit ordinary sentence punctuation, and some use occasional, readable grammar slips. The traits remain independent enough that an explicit speaker direction can override the default. They must not distort facts, identifiers, quotations, or urgent advice.

## Scope

This extends the existing version-4 persona and bounded review pipeline. It does not add culture-specific slang or rewrite historical artifacts. Style traits are optional tendencies, never mistake quotas. Formal records keep their requested formal prose even when a saved persona also appears in chat.

## Ordered requirements

### T1 — Persona contract and assignment

- **PG-101:** Add an `unpunctuated` texting style distinct from `sparse`, plus a `loose` grammar style for occasional minor slips. Validate both in prompted and structured speaker controls and retain old profile values.
- **PG-102:** Seed the new defaults from each speaker's personality archetype and existing register, directness, and message length. Favor omission and loose grammar for fitting informal voices and polished grammar for precise voices, without rigid archetype rules. Keep assignments deterministic for a seed and identity group; explicit speaker controls override defaults.

### T2 — Generation, review, and standing

- **PG-201:** Pass the two new styles to the intent, generation, and reviewer paths. In casual messages, `unpunctuated` generally omits ordinary sentence marks, while `loose` permits occasional small grammar slips. Keep messages legible in the requested language; preserve names, addresses, codes, numeric values, links, and exact quotations. Do not manufacture errors in formal prose or safety-critical wording.
- **PG-202:** Detect conspicuous punctuation drift for a speaker assigned `unpunctuated` when enough bubbles exist, with speaker ID, message evidence, and a focused repair. Semantic review checks readability and grammar fit without requiring a mistake count. Failed reviews follow the existing bounded correction path and retain unresolved findings.
- **PG-203:** Add offline contract, assignment, prompt-control, review, routing, and persistence tests. Document stage evidence and unresolved issues. Preserve old artifact bytes and the pending exact-version human decision gate.

## Acceptance

A casual multi-speaker request can assign one speaker an unpunctuated style and another a polished style, with stable but nonidentical profiles. “No punctuation” selects the new style for the named speaker. A mostly fully punctuated three-bubble draft for an unpunctuated speaker receives an actionable finding; a short or appropriately unpunctuated draft does not fail merely because it has no grammar slips. A `loose` speaker may write a small, readable slip when natural; formal or urgent text stays clear. Offline tests pass and standing records the result.
