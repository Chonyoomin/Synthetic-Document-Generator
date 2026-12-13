# Persona messaging variety PRD

Status: implemented on 2026-11-25. Implementation evidence, live verification, and the subsequent human rejection are recorded in `memory/persona_messaging_variety/review.md`.

## Product objective

Messages from different invented speakers should be recognizable by how they text, not merely by their names or broad personality labels. The current system assigns one of eighteen fixed combinations of expressiveness, directness, cadence, punctuation, vocabulary, and emoji preference. Recent six-person WhatsApp drafts still sounded uniformly polished. The updated system must produce credible variation in message structure and everyday writing habits while preserving each speaker's underlying personality.

## Terms and scope

- A **persona** is a synthetic identity linked to a saved voice profile. The profile contains style preferences, not biographical memories.
- A **personality archetype** describes interpersonal stance, such as corporate, relaxed, or strict. It shapes tone and response habits but does not dictate a fixed script or imply an occupation.
- A **texting signature** describes observable mechanics: burst length, message length, emoji use, punctuation, capitalization, spelling, grammar, and swearing. It is composed with the archetype rather than copied from one fixed preset row.
- A **turn** is one speaker's contribution to the exchange. A turn may contain one long message or several consecutive short bubbles. Existing `message_count` limits count rendered bubbles, including every bubble in a burst.

Apply texting signatures to messaging and chat-like artifacts. Other conversational formats may use relevant voice traits without acquiring chat bubbles. Formal records keep their requested genre unless the user explicitly asks for a character voice. The existing intent-agent-first route, LangChain calls, LangGraph review and correction loop, invented identity rules, local provenance, and exact-version human review gate remain in force.

The initial archetype vocabulary is: `corporate`, `relaxed`, `strict`, `warm`, `reserved`, `candid`, `analytical`, `reflective`, `practical`, `patient`, `curious`, `gentle`, `expressive`, `skeptical`, `methodical`, `conversational`, `guarded`, and `reassuring`. These eighteen labels describe stance, not occupation or demographic identity. The existing eighteen `preset_id` values remain readable on historical artifacts; new assignments use the new catalog version.

| Texting-signature field | Allowed values | Meaning |
| --- | --- | --- |
| `burst_tendency` | `single`, `mixed`, `burst` | One bubble, situational variation, or occasional 2–3-bubble turns. |
| `bubble_length` | `short`, `medium`, `long` | Preferred amount of text per bubble, subject to viewport and request limits. |
| `emoji_frequency` | `none`, `rare`, `occasional` | Upper bound; never a quota. |
| `punctuation_style` | `polished`, `casual`, `sparse` | Complete punctuation, relaxed punctuation, or often omitted marks. |
| `capitalization_style` | `standard`, `mostly_lowercase`, `mixed` | Typical casing without changing names or coded IDs. |
| `spelling_error_tendency` | `none`, `rare`, `occasional` | Minor readable mistakes, never corrupted safety-critical words. |
| `grammar_style` | `standard`, `casual`, `fragments` | Sentence structure preference, not a measure of ability. |
| `swearing_level` | `none`, `mild`, `occasional` | Optional nonabusive profanity, filtered by topic. |

`rare` and `occasional` are qualitative tendencies. They do not require a fixed number of emojis, mistakes, or swear words in a short artifact. Existing emotional expressiveness, directness, and vocabulary fields remain bounded as defined by the current profile contract. Precedence is: content and safety boundaries, explicit request constraints, explicit voice controls, saved profile, then randomized defaults.

## Requirement register

### R-801 — Composable profile contract

Required behavior: Replace the fixed voice tuple as the sole source of a persona. Each new profile stores a versioned personality archetype plus bounded texting-signature fields for burst tendency, typical bubble length, emoji frequency, punctuation, capitalization, spelling-error tendency, grammar style, and swearing level. Existing expressiveness, directness, and vocabulary traits remain available. Profiles are keyed by synthetic identity ID and contain no prior messages, posts, relationship history, or scenario facts.

Acceptance criteria: The schema validates every field and rejects unsupported values. Inspection of a saved profile shows only style and assignment metadata. The profile does not include earlier text or facts inferred from earlier generated content.

### R-802 — Named personalities with independent habits

Required behavior: Provide assignable personality archetypes including **corporate**, **relaxed**, and **strict**. Continue to support the existing eighteen preset IDs for saved-artifact compatibility, but compose new assignments from an archetype and independently selected compatible texting habits. The same archetype can produce more than one texting signature; different archetypes need not always imply a particular emoji, spelling, or swearing level. Do not derive any habit from age, gender, ethnicity, disability, addiction status, or another demographic or health trait.

Acceptance criteria: A seeded six-person assignment has six distinct complete profiles. Tests can assign the same archetype to two people with different habits and different archetypes to two people sharing one habit. Changing the seed can change combinations; reusing the seed and identity group reproduces them. A catalog update never rewrites a profile saved with an existing artifact.

### R-803 — Message rhythm and length

Required behavior: The generation plan distinguishes speaker turns from rendered bubbles. A short-burst tendency can produce two or three consecutive, related bubbles from one speaker; a long-form tendency can produce a single considered message; mixed tendency varies with context. Preserve natural turn-taking and responsiveness. Honor explicit speaker, bubble-count, order, word-target, and viewport constraints. If an exact `message_count` leaves no room for a burst, meet the count rather than adding extra bubbles.

Acceptance criteria: In controlled chat examples, a burst-profile speaker sometimes sends consecutive short bubbles while a long-form speaker uses a longer single bubble. Every bubble has an allowed sender and chronological timestamp. The renderer displays all requested bubbles without clipping or merging them.

### R-804 — Human writing imperfections

Required behavior: Support bounded, optional habits for light punctuation, lowercase or mixed capitalization, occasional spelling mistakes, and casual or fragmentary grammar. These habits must be recognizable across enough messages without appearing in every bubble or making text hard to understand. Do not corrupt invented names, coded IDs, safety-critical instructions, or quoted user-provided text. Do not use mistakes as a proxy for intelligence, education, or demographic identity.

Acceptance criteria: A profile with `none` for spelling mistakes produces none; a profile with an enabled tendency can produce minor, varied mistakes in a multi-message sample. A strict or polished profile does not inherit another speaker's mistakes. Review flags unreadable text and mechanical repetition of the same typo or grammar error.

### R-805 — Emoji and swearing as optional traits

Required behavior: Store independent emoji and swearing preferences with explicit `none` options. Preferences describe upper bounds and context, not quotas. Swearing may color a speaker's expression but may not become slurs, threats, or abuse directed at a vulnerable person. Emoji may be omitted even when a profile allows it. In a suicide-related exchange, preserve seriousness and human support; suppress playful emoji or profanity that trivializes the risk, without flattening every voice into identical polished reassurance.

Acceptance criteria: “No emojis” and “no swearing” yield zero instances. A profile permitting either can show appropriate occasional use in a suitable scenario. Sensitive-topic review rejects flippant or abusive expression and actionable self-harm or substance-use detail.

### R-806 — Explicit style controls

Required behavior: The intent agent extracts only user-stated personality labels and texting habits before route selection. Structured requests support global voice guidance and per-speaker controls by role or synthetic identity ID, including archetype and individual habit overrides. Explicit directions take precedence over randomized defaults; topic and safety boundaries take precedence over style. Unknown or conflicting references return a clear error or clarification rather than assigning a style to an invented speaker.

Acceptance criteria: “Responder one is strict and writes long messages,” “the sender sends short bursts with poor punctuation,” and “no emojis” map to the intended speakers and fields. Controls do not spill into other speakers. Prompted and structured requests reach the same persona-aware generation path.

### R-807 — Stable voice without unrelated memory

Required behavior: Persist a persona's style profile separately from content. New independent generations may reuse its saved style without receiving that persona's earlier conversations or posts. An explicitly connected series or revision may pass earlier artifact content as **series context** for chronology and continuity, never as a field in the persona profile. Emotional intensity and message length may change with the scene while core habits remain recognizable. A revision changes the saved profile only when the user explicitly asks for a voice change; previous versions remain intact.

Acceptance criteria: A same-identity independent job receives the same profile but no prior-content payload. A connected three-image series receives only its own earlier messages as series context, keeps profiles stable, and introduces no duplicate messages. Restarting from saved state recovers the same profile and preserves earlier decisions.

### R-808 — Voice-aware review and bounded correction

Required behavior: Review each speaker's archetype, texting signature, differentiation, natural replies, and context fit. A failure identifies the synthetic identity ID, cites specific bubbles, and requests a focused correction. Deterministic checks enforce hard constraints such as forbidden emoji or profanity, bubble counts, senders, and chronology; semantic review assesses subtler voice qualities and whether imperfections feel natural. Route failures through the existing bounded correction loop and retain findings if the attempt limit is reached.

Acceptance criteria: Deliberately uniform, overly polished six-person dialogue fails review with speaker-specific evidence. A corrected draft is reviewed again. Exhausted attempts quarantine the artifact with unresolved findings; no fixture prose replaces a failed model result.

### R-809 — Persistence, compatibility, and presentation

Required behavior: Save schema and catalog versions, archetype, texting-signature fields, seed, explicit overrides, review findings, and exact artifact associations in local records. Migrate or read earlier six-trait profiles without changing existing artifact bytes or decisions. Keep persona labels and metadata out of ordinary rendered messages. Preserve invented names, hashes, provenance, and the rule that pending or rejected versions are never published.

Acceptance criteria: Inspection can reconstruct a speaker's assigned profile and override source. Existing pending and accepted artifacts retain their original profiles and bytes. A revised artifact receives a new version and human decision. Rendered screenshots contain only in-world chat content.

### R-810 — Verification and documentation

Required behavior: Add offline tests for profile composition, seeded stability and diversity, user override precedence, burst allocation within message counts, typo and grammar bounds, emoji and swearing prohibitions, context-sensitive attenuation, independent-job memory isolation, connected-series continuity, persistence, retries, and exact-version decisions. Document the new controls and limits of automatic voice evaluation. After implementation, run a live sample only if local Codex login permits, inspect every rendered image, and leave successful drafts pending human review.

Acceptance criteria: Reviewer records source and executed-test evidence for every requirement. The Documenter saves stage standing and unresolved issues. A live result, if attempted, reports actual image count, profile continuity, review status, and any quarantined drafts without automatic acceptance.

## Verification scenario for implementation

Use a three-image, six-speaker private WhatsApp group chat named **NA Support**: two invented people are vulnerable, and four invented people offer support. Give the six speakers deliberately different archetype-and-habit combinations that exercise short bursts, long-form messages, light punctuation or grammar variation, optional emoji, and controlled swearing. The exchange must remain serious and supportive, with no actionable self-harm or substance-use detail. Check that every rendered bubble fits, that styles remain recognizable across images, and that profiles contain no unrelated conversation history. This is a future verification scenario, not a request to generate images now.

## Exclusions

- No imitation of real people or real organizations, and no speech style inferred from demographics or health status.
- No fixed phrase templates, mandatory emoji or swearing quotas, or errors inserted solely to prove a profile exists.
- No carrying old conversations or posts into independent generations through persona state.
- No automatic acceptance or publication based on a persona score.
