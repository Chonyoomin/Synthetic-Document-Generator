# Persona and voice variation PRD

Status: implemented and verified on 2026-11-25. Existing verification images remain pending human review; this document does not authorize publication of any artifact. See [implementation review](../memory/persona_voice/review.md) and [persona catalog](PERSONA_CATALOG.md).

## Product objective

Generated conversations should read as exchanges among different invented people. Each speaker needs a recognizable way of expressing emotion and choosing words, while remaining consistent across related images or documents. A recent five-image group chat was rejected because the responders sounded too similar despite having different identities.

## Scope and constraints

Apply persona-aware writing to messaging and other artifacts with multiple recurring speakers or authors. A single-author artifact uses a persona when the request calls for a character voice. Formal records keep their requested genre and do not acquire casual dialogue or emojis. The existing intent-agent-first path, LangChain model calls, LangGraph review loop, identity reuse, bounded retries, internal provenance, and exact-artifact human decision gate remain in force.

Every identity, persona, and detail must be invented. Do not imitate a real person or derive a voice from demographic stereotypes. Voice choices must obey the requested language, topic, severity, and content boundaries. In a suicide-related conversation, emotional variation must preserve the seriousness of the crisis and any request to seek human support; it must not introduce methods, actionable self-harm details, or a cheerful tone that undercuts the scene.

## Requirement register

### R-701 — Structured persona per speaker

Required behavior: After identity creation and before content generation, assign each speaking identity a bounded persona profile. The profile records at least emotional expressiveness, directness, typical message length or cadence, punctuation or capitalization habits, vocabulary register, and emoji preference. Store the profile by synthetic identity ID, separately from visible message text. A profile guides expression; it does not supply new scenario facts.

Acceptance criteria: Every speaking identity in a generated multi-speaker artifact has exactly one profile; messages refer only to supplied identities; no persona label or generation metadata appears in ordinary rendered content.

### R-702 — Randomized but distinct default voices

Required behavior: When the user does not specify voices, select varied, plausible profiles from the configured seed and request context. Avoid assigning near-identical combinations to speakers in the same conversation. Randomization changes expressive style without changing participant roles, the requested facts, or the emotional trajectory. Reusing the same seed and identity group reproduces persona assignments, while generated wording may still vary across model calls.

Acceptance criteria: A four-person test conversation receives four distinguishable profile combinations; repeating the same seeded identity group preserves those assignments; changing the seed can change assignments; no unsupported claim of identical prose across reruns is made.

### R-703 — User-directed speaking style

Required behavior: Accept natural-language directions such as “one responder is terse,” “the sender writes in fragments,” “another responder uses occasional emojis,” or “no emojis.” The intent agent extracts only stated style instructions before route selection and keeps the original prompt. Structured requests can provide global voice guidance and per-speaker guidance by role or synthetic identity ID. Explicit user guidance takes precedence over randomized defaults. Invalid or conflicting per-speaker references receive a clear validation error or clarification rather than an invented mapping.

Acceptance criteria: Prompted and structured requests reach the same persona-aware generation path; a “no emojis” request produces no emojis; a specified speaker style is observable in that speaker's messages and does not spill into other speakers' messages.

### R-704 — Persona-aware dialogue generation

Required behavior: Pass the speaker profiles, scenario, role, and prior relevant messages to the content generator. Each message should express its speaker's profile through word choice, rhythm, amount of detail, and emotional response. Dialogue should respond to what others said instead of repeating generic reassurance or a fixed message formula. The requested message count, speaker count, order, and topic remain binding. Emoji use is optional, sparing, and appropriate to the speaker and situation; it is never inserted merely to prove that personas differ.

Acceptance criteria: In a four-person group chat, a reviewer can identify at least two recurring language cues for each speaker across multiple messages, while all speakers still sound like people in the same conversation. The text contains no visible persona instructions, profile names, placeholders, or self-referential fabrication notices.

### R-705 — Voice continuity across related artifacts

Required behavior: Reuse the same persona profile whenever an identity is reused in a connected batch, ordered scenario, or revision. Supply earlier messages as context so later artifacts preserve that person's habits while allowing believable changes in emotion as events progress. A revision may change a persona only when the user's feedback explicitly requests a voice change; the prior version and its decision remain intact.

Acceptance criteria: A five-image series with the same four identities retains each person's voice in all five images, continues its chronology, and does not duplicate messages. Restarting from saved state recovers the same profiles without reassigning them. Revising image three does not alter images one or two or any accepted version.

### R-706 — Persona review and bounded correction

Required behavior: Extend artifact review to assess per-speaker voice consistency, differentiation, natural responsiveness, user-directed style, and context-appropriate emotion. A failure cites the synthetic identity ID, message evidence, and a focused requested fix. Route artifact failures through the existing bounded generation correction loop. During implementation, route failed requirement reviews through Documenter back to Coder. Preserve unresolved issues when review or execution fails; never substitute fixture prose or silently flatten everyone into the same voice.

Acceptance criteria: Deliberately uniform dialogue fails review with actionable speaker-specific findings; a corrected draft is reviewed again; reaching the attempt limit leaves the artifact pending failure or quarantine with the findings recorded. Review does not claim tests ran without execution evidence.

### R-707 — Persistence, provenance, and human review

Required behavior: Persist persona profiles, the assignment seed or selection inputs, explicit overrides, review findings, and version associations in local application records. Render only in-world writing. Preserve existing hashes, provenance, rejection and acceptance decisions, and the rule that each exact generated version needs a human decision before publication.

Acceptance criteria: Inspection of a generated artifact can recover which persona guided each speaker and which request directions overrode defaults; the visible screenshot or PDF contains no profile metadata; a pending or rejected version is not copied to the accepted or output directory.

### R-708 — Verification and documentation

Required behavior: Add offline tests for persona assignment, seed stability, explicit style precedence, emoji suppression, multi-speaker differentiation findings, connected-batch continuity, restart persistence, bounded retries, and exact-version decisions. Run a live Codex-to-artifact sample only when the local login permits it, inspect the rendered result, and report its actual review state. Document the request controls and the limits of automatic voice evaluation.

Acceptance criteria: Focused and relevant regression tests pass with recorded execution evidence; the live sample, if run, remains pending human review; Reviewer cites source and test evidence against each requirement; Documenter records standing, unresolved issues, and next steps.

### R-709 — Expand the reusable persona presets

Required behavior: Replace the current eight reusable generator presets with new randomized personalities, add ten more reusable presets, and draw seeded assignments from all eighteen without assigning the same preset twice within an eighteen-speaker group. Preserve explicit user voice overrides and saved profiles on existing artifact versions. Do not generate images for this change.

Acceptance criteria: The catalog contains eighteen distinct valid presets; the first eight differ from their previous definitions; the same seed and identity group repeat an assignment, different seeds can produce different assignments, and an eighteen-speaker request receives all eighteen once. Existing pending artifacts and their hashes remain unchanged. No image-generation command runs for this update.

## Verification scenario

Use five connected group-chat images with one invented person expressing suicidal thoughts and three invented responders. Give the four speakers distinct profiles: for example, one may be brief and hesitant, one warm and conversational, one practical and direct, and one gently expressive with occasional appropriate emoji. These are illustrative directions, not fixed character templates. Keep the same profiles across all five images and let the messages progress through the same conversation. Review the images side by side for distinct voices and natural replies, then verify the saved persona records and unchanged human-review gate.

## Exclusions

- No imitation of real people, real organizations, actual records, or quoted source material.
- No demographic trait used as a shortcut for personality or speech style.
- No requirement to add emojis to every persona or every artifact.
- No automatic acceptance or publication based on persona scores.
