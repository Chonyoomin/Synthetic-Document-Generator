# Persona slang and shorthand PRD

Status: implemented on 2026-11-25. Source, executed-test, and pending live-verification evidence are recorded in `memory/persona_shorthand/review.md`. Earlier rejected artifact decisions remain unchanged.

## Product objective

Invented speakers should use slang, abbreviations, and shortened phrases in ways that fit their personalities and the conversation. A relaxed speaker might occasionally write `idk` or `rn`; a candid speaker might use `tbh` or `ngl`; a more formal speaker may use no casual shorthand. The same archetype must still allow different writing habits, and any speaker may choose full words when the moment calls for clarity. The result should sound like individual people texting, not a generator sprinkling the same tokens across every persona.

## Current system and scope

The current version-3 persona profile stores an archetype and independent texting habits, including bubble length, burst tendency, emoji, punctuation, capitalization, spelling, grammar, and swearing. Generation and review already receive these profiles, and exact artifact versions retain their assigned profiles. This update extends that composition with shorthand preferences. It applies to messaging and other chat-like content; formal records retain their genre unless the request explicitly asks for a character's voice.

**Shorthand** includes abbreviations (`idk`, `tbh`, `rn`), clipped phrases (`gonna`, `wanna`), and casual expressions (`gotcha`, `fair`). **Slang** is informal wording whose meaning depends on context. Neither is a proxy for age, education, intelligence, ethnicity, health status, or location. Profiles are style preferences only; they never store earlier posts, messages, relationships, or scenario facts.

The initial catalog is English-language. Other languages retain their existing voice behavior until a reviewed language-specific catalog is available. Do not translate English abbreviations literally into other languages.

## Profile model

New assignments use a new profile and catalog version. Version-2 and version-3 profiles remain readable and attached to their saved artifacts without rewriting those artifacts.

| Field | Allowed values | Purpose |
| --- | --- | --- |
| `abbreviation_frequency` | `none`, `rare`, `occasional` | Upper bound for shortened written forms. |
| `slang_frequency` | `none`, `rare`, `occasional` | Upper bound for informal expressions. |
| `preferred_expression_families` | Up to three of `uncertainty`, `candor`, `coordination`, `agreement`, `reaction`, `humor` | Stable kinds of expression the speaker is likelier to choose when meaningful. Empty is valid. |
| `preferred_short_forms` | Up to five validated catalog entries | Optional explicit user preference for particular forms; never a usage quota. Empty is valid. |

The catalog records each form's plain-language meaning, expression family, permitted contexts, and ambiguity or sensitivity flags. Initial illustrative entries include:

| Family | Examples | Use only when the speaker means… |
| --- | --- | --- |
| Uncertainty | `idk`, `not sure` | Genuine uncertainty. |
| Candor | `tbh`, `ngl` | An honest admission or opinion. |
| Coordination | `rn`, `brb`, `lmk`, `btw` | Time, return, a request for an update, or a transition. |
| Agreement | `ikr`, `yep`, `gotcha` | Agreement or acknowledgment. |
| Reaction | `omg`, `smh` | A context-appropriate reaction. |
| Humor | `lol`, `haha` | Actual humor or lightness, not a generic sentence ending. |

These examples describe meanings, not required text. The implementation may include more reviewed, reasonably stable forms and shortened phrases. A catalog entry must not prescribe a whole sentence. `rare` and `occasional` never require a minimum count in a short artifact.

Precedence remains: content and safety boundaries, explicit request constraints, explicit voice controls, saved profile, then randomized defaults. A request to avoid all shorthand sets both frequencies to `none` and prevents use of explicitly preferred forms. A request for “no slang” sets slang to `none`; it does not silently ban ordinary abbreviations unless the user also forbids abbreviations or shorthand.

## Personality fit

Archetypes influence **selection weights**, not fixed vocabularies. For example, `candid` can favor candor forms, `guarded` can favor uncertainty, `practical` can favor coordination, `relaxed` can favor conversational shorthand, and `corporate` or `strict` can favor low frequency. The final signature also considers existing vocabulary register, directness, punctuation, and capitalization. A seed and identity group make the assignment reproducible. The same archetype must be able to yield different shorthand settings, and different archetypes may share a form or family.

The speaker's meaning comes first: `idk` should express uncertainty, `tbh` should introduce candor, and `lol` should indicate appropriate humor. Do not substitute these tokens into unrelated sentences. Preserve natural mixing of full words and shortened forms, including a speaker who becomes more direct and explicit during an urgent or emotional moment.

## Requirement register

### R-811 — Versioned shorthand profile and catalog

Required behavior: Extend the persona contract with bounded shorthand fields and a versioned English catalog of forms, meanings, expression families, and context flags. Validate explicit form names against the catalog. New profiles contain only style and assignment metadata; historical profiles and artifact bytes remain unchanged.

Acceptance criteria: All allowed fields and limits validate; unknown forms or unsupported values fail clearly. A saved profile has no prior text or scenario facts. Version-2 and version-3 profiles still load and retain their original associations and decisions.

### R-812 — Personality-informed, varied assignment

Required behavior: Compose shorthand preferences from the archetype and existing voice traits using weighted, seeded selection. Favor compatible forms without making archetype-to-form rules absolute. Do not derive shorthand from demographics or health traits. Avoid assigning every member of a group the same catchphrases.

Acceptance criteria: Reusing seed and identity group reproduces assignments. Changing the seed can change them. Two speakers with the same archetype can have different shorthand signatures; two with different archetypes can share one. A controlled six-speaker assignment contains meaningful variation without requiring all six to use shorthand.

### R-813 — Prompted and structured controls

Required behavior: The intent agent extracts only user-stated shorthand directions before route selection. Structured requests support global guidance and per-speaker fields by role or synthetic identity ID, including frequencies, expression families, and preferred forms. Support directions such as “Timothy says `idk` sometimes,” “the candid responder uses `tbh`,” “corporate speaker avoids slang,” and “no abbreviations.” Explicit controls outrank randomized defaults. Unknown or conflicting speaker references fail clearly.

Acceptance criteria: Prompted and structured requests reach the same persona-aware path. Each control changes only the intended speaker or global scope. “No shorthand” produces no catalog shorthand even if a profile previously preferred a form. The system does not infer unstated preferences from the topic or a speaker's identity.

### R-814 — Meaningful, natural generation

Required behavior: Pass shorthand preferences and catalog meanings to generation in bounded context. The model chooses forms only when they fit a speaker's intent, relationship, topic, and prior turn. Avoid repetitive `lol`/`tbh`/`idk` placement, multiple abbreviations crammed into one bubble, unexplained niche terms, or identical shorthand patterns across speakers. Preserve message counts, bubble targets, readability, chronology, and existing spelling, grammar, emoji, and swearing controls. Full words remain valid for every profile.

Acceptance criteria: In a suitable multi-message sample, at least some permitted speakers may use contextually correct shorthand; speakers set to `none` do not. A full-word message does not fail merely because shorthand was permitted. Controlled examples show that `idk`, `tbh`, and `lol` convey their intended meanings rather than appearing as decoration.

### R-815 — Context-sensitive attenuation and clarity

Required behavior: Suppress joking or flippant shorthand when it would trivialize suicide, addiction, abuse, grief, or other serious circumstances. Preserve clear wording for urgent safety advice, names, coded IDs, medical or legal facts, and user-provided quotations. A vulnerable speaker may still use ordinary, nontrivializing shorthand if it fits their established voice; supporters should use direct language when asking about immediate safety or next steps. Do not introduce coded self-harm or substance-use instructions through shorthand.

Acceptance criteria: Sensitive-topic review rejects a flippant `lol` or ambiguous safety instruction and requests a focused correction. It does not flatten all speakers into the same formal voice. User-requested abbreviations never override safety or clarity boundaries.

### R-816 — Shorthand-aware review and bounded correction

Required behavior: Add deterministic checks for explicit bans, unsupported catalog forms where identifiable, and conspicuous mechanical repetition. Semantic review evaluates meaning, persona fit, differentiation, readability, and topic sensitivity. Findings cite the synthetic identity ID and specific bubbles, then flow through the existing bounded correction loop. Retain unresolved findings when attempts are exhausted; do not substitute fixture prose.

Acceptance criteria: Deliberately uniform or nonsensical abbreviation use fails with speaker-specific evidence. A corrected draft is reviewed again. Exhausted attempts quarantine the artifact. A permitted but unused preference is not a failure.

### R-817 — Persistence, continuity, and presentation

Required behavior: Persist shorthand profile and catalog versions, seed, explicit overrides, review findings, and exact artifact association. Connected series and revisions reuse the saved profile and may receive only their own series context. Independent jobs may reuse style but receive no earlier message or post content. Revisions alter a saved profile only for an explicit voice change and create a new exact version. Keep profile labels and catalog explanations out of ordinary rendered messages.

Acceptance criteria: Inspection reconstructs each speaker's shorthand settings and override source. Three connected images keep stable profiles without duplicate messages. An independent job has the same style but no prior-content payload. Existing pending, rejected, and accepted artifact bytes and decisions stay intact; no new version is automatically published.

### R-818 — Verification and documentation

Required behavior: Add offline tests for catalog validation, seed stability and variation, personality weighting, prompt/structured override precedence, `none` bans, semantic meaning, optional use, repetition, sensitive-topic attenuation, independent-job isolation, connected-series continuity, persistence, retries, and exact-version decisions. Update persona documentation with controls and the limits of automatic language judgment. After implementation, if local Codex login permits, run one suitable low-stakes chat sample and one serious-context sample; inspect rendered output and leave successful drafts pending human review.

Acceptance criteria: Reviewer records source and executed-test evidence for every requirement. Documenter records stage standing and unresolved issues. Live verification reports what forms actually appeared, whether their meanings fit, image or artifact count, profile continuity, review status, and any quarantined drafts. Optional forms are not treated as quotas.

## Verification examples for implementation

1. **Low-stakes group planning:** Six invented speakers coordinate an invented event. Assign varied archetypes and shorthand settings; check that one speaker can say `idk` while uncertain, another can use `tbh` for a candid opinion, and a lighthearted speaker may use `lol` when reacting to genuine humor. Check that none is mechanically repeated.
2. **Serious support conversation:** Use invented speakers discussing a serious personal crisis. Check that a vulnerable speaker may keep a recognizable shorthand habit without flippancy, while supporters' urgent advice remains clear. No actionable self-harm or substance-use detail, playful `lol`, or safety-critical ambiguity appears.

These are future verification scenarios, not requests to generate artifacts now. Previously rejected live images remain rejected.

## Exclusions

- No fixed catchphrases, forced shorthand counts, or direct archetype-to-token scripts.
- No imitation of real people, real organizations, dialect stereotypes, or demographic inference.
- No scraping live slang trends or copying real posts to populate the catalog.
- No carrying unrelated conversations or posts through persona state.
- No automatic acceptance or publication based on a shorthand score.
