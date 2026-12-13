# Persona inline emoji PRD

Status: implemented and reviewed on 2026-12-01. See `memory/persona_inline_emoji/review.md` and `memory/persona_inline_emoji/standing.md` for execution evidence.

## Objective

In conversational artifacts, invented speakers may place an emoji at a natural break between sentences or thoughts within one message. Emoji placement should express the speaker's personality and typing habits without appearing mechanically at the end of every bubble.

## Scope

This extends the existing version-4 persona profile, emoji frequency, reviewed emoji palette, intent-first generation, bounded review loop, and exact-version human decision gate. Placement is a preference, not a required emoji count. Formal records and serious or urgent wording retain their appropriate tone. Prior saved profiles and artifact bytes stay unchanged.

## Ordered requirements

### E1 — Placement contract and assignment

- **IE-101:** Add a validated per-speaker emoji placement preference for message ending, between sentences, or mixed placement. Keep older profiles without this field readable. Accept explicit structured overrides and clear speaker-specific free-text guidance.
- **IE-102:** Assign placement deterministically from the speaker's seed, personality, emoji frequency, message length, and punctuation style. Favor between-sentence placement for fitting expressive or conversational voices without tying a style rigidly to an archetype. An explicit placement request may enable rare emoji use when frequency was otherwise unspecified; an explicit or global no-emoji setting always wins.

### E2 — Generation, review, and verification

- **IE-201:** Pass placement through intent, generator, and reviewer context. Permit an emoji from the saved palette at a meaningful boundary between two thoughts, including an unpunctuated chat style, while preserving readable wording, exact quotations, links, identifiers, numbers, and the selected language. End and mixed preferences remain available. Avoid fixed patterns, emoji quotas, playful serious-context reactions, and emoji in formal prose.
- **IE-202:** Review context, profile fit, and differentiation without treating a valid middle emoji as an error. Retain the existing deterministic no-emoji ban and bounded correction route with identity-specific findings. Preserve pending, rejected, accepted, and historical exact-version behavior.
- **IE-203:** Add offline tests for contract validation, deterministic personality weighting, explicit precedence, prompt controls, inline emoji acceptance, no-emoji rejection, persistence, and workflow routing. Document source and execution evidence, stage progress, and unresolved issues.

## Acceptance

A casual two-speaker chat may show one speaker writing a message such as “Meet at noon 🌊 I’ll bring the bag” while another prefers an end reaction or no emoji. The middle emoji is optional and must fit the speaker's palette and meaning. An explicit “uses emojis between sentences” instruction reaches the saved profile; “no emojis” still forbids all emoji. A suitable inline draft can pass review and remain pending human decision, while a prohibited emoji produces an actionable correction. Offline tests pass and Documenter saves final standing.
