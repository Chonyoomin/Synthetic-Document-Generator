# Reusable persona catalog

The generator keeps profiles internal. New assignments use persona catalog version 4 and English shorthand catalog version 3: a named archetype plus varied texting habits, shorthand preferences, and emoji palette. Punctuation and grammar defaults are personality-weighted; explicit controls can select them independently. Earlier shorthand catalog versions 1 and 2, version-2 and version-3 persona profiles, and the eighteen preset IDs below remain readable on historical artifacts. Saved artifact profiles stay attached to their exact versions. Profiles hold style and assignment metadata, never prior conversation or post content.

## Current archetypes and texting signatures

Archetypes: `corporate`, `relaxed`, `strict`, `warm`, `reserved`, `candid`, `analytical`, `reflective`, `practical`, `patient`, `curious`, `gentle`, `expressive`, `skeptical`, `methodical`, `conversational`, `guarded`, and `reassuring`. They describe interpersonal stance, not occupation or demographic identity.

| Field | Values |
| --- | --- |
| `burst_tendency` | `single`, `mixed`, `burst` |
| `bubble_length` | `short`, `medium`, `long` |
| `emoji_frequency` | `none`, `rare`, `occasional` |
| `emoji_placement` | `ending`, `between_sentences`, `mixed`; absent on older profiles or when emoji is disabled |
| `emoji_palette` | Up to three reviewed emoji chosen from the speaker's archetype; empty when emoji frequency is `none` |
| `punctuation_style` | `polished`, `casual`, `sparse`, `unpunctuated` |
| `capitalization_style` | `standard`, `mostly_lowercase`, `mixed` |
| `spelling_error_tendency` | `none`, `rare`, `occasional` |
| `grammar_style` | `standard`, `casual`, `fragments`, `loose` |
| `swearing_level` | `none`, `mild`, `occasional` |
| `abbreviation_frequency` | `none`, `rare`, `occasional` |
| `slang_frequency` | `none`, `rare`, `occasional` |
| `preferred_expression_families` | Up to three of `uncertainty`, `candor`, `coordination`, `agreement`, `reaction`, `humor` |
| `preferred_short_forms` | Up to five validated English catalog entries |

A seed and identity group reproduce assignments. Archetypes, register, directness, and bubble length weight punctuation and grammar choices without fixing them to one archetype. Explicit `speaker_profiles` fields and stated voice guidance override defaults. `unpunctuated` usually omits ordinary sentence marks in casual bubbles, while `sparse` omits some. `loose` permits occasional small, readable grammar slips but never requires them. Links, identifiers, numbers, exact quotations, formal prose, and urgent wording remain clear. Global prohibitions such as “no emojis” or “no swearing” override permissive speaker preferences. The turn plan allocates each rendered bubble within `message_count`; a burst uses two or three consecutive short bubbles when the count allows. The model may omit allowed emoji, mistakes, or profanity. Review checks hard bans and some surface patterns, then uses model judgment for naturalness and context. Short samples may not reveal every trait.

## Shorthand meanings and limits

The versioned catalog in `app/synthdoc/shorthand.py` records each form's meaning, expression family, kind, permitted contexts, and sensitivity. For example, `idk` conveys uncertainty, `tbh` introduces candor, and `lol` expresses genuine humor. `rn` means “right now”; `gonna` and `wanna` are informal shortened phrases. Version 2 adds `bro` as familiar address, `bruh` or `bruhhh` for surprise or frustration, and `girllll` as playful emphatic address. These forms depend on the speaker's relationship and the moment; `girllll` does not establish anyone's gender. Archetypes influence selection weights rather than fixing vocabulary. A candid speaker may favor candor forms, but can still use full words or other meaningful forms.

Version 3 adds `ttyl` for ending a chat, `lmao` for strong genuine laughter, `imo` and `imho` for opinions, `tbf` for a fair qualification, `wdym` for clarification, `iykyk` for shared knowledge, and `fr` for sincere agreement or disbelief. `Lmao` also counts as mild profanity, so a no-swearing profile cannot prefer or use it. Serious conversations reject flippant laughter and ambiguous signoffs. The versioned guide supplies meanings to the generator and reviewer; the forms are optional, and a speaker may use full words instead. A restriction on one speaker does not become a group-wide ban.

Meanings were checked against [Oxford's TTYL entry](https://www.oxfordlearnersdictionaries.com/us/definition/english/ttyl), [Cambridge's LMAO](https://dictionary.cambridge.org/us/dictionary/english/lmao), [IMO](https://dictionary.cambridge.org/us/dictionary/english/imo), [IMHO](https://dictionary.cambridge.org/dictionary/english/imho), [TBF](https://dictionary.cambridge.org/dictionary/english/tbf), and [IYKYK](https://dictionary.cambridge.org/dictionary/english/iykyk) entries, plus Dictionary.com's [WDYM](https://www.dictionary.com/culture/acronyms/wdym) and [FR](https://www.dictionary.com/browse/fr) entries. These references establish meaning, not a claim that every speaker uses each term.

`abbreviation_frequency` and `slang_frequency` are independent upper bounds. `none` prohibits that kind of recognized shorthand; `rare` and `occasional` never impose a quota. “No shorthand” bans both kinds, while “no slang” leaves abbreviations available. Explicit preferred forms are validated and remain optional. In serious exchanges, joking forms such as `lol` are suppressed and urgent safety wording stays clear. The catalog is English-only; other languages retain their existing voice behavior. Local checks catch catalog bans, repeated or crowded abbreviations, unsupported known tokens, and risky sensitive-context forms. Semantic review assesses meaning and tone, but cannot guarantee every phrase sounds natural.

An emoji-friendly profile gets a seeded palette and placement preference suited to its archetype and typing style: warm voices tend toward caring symbols, expressive or relaxed voices toward animated reactions and between-sentence placement, and formal voices toward restrained acknowledgment at message ends. `between_sentences` permits a fitting emoji between two thoughts in one casual bubble; `mixed` varies position, and `ending` favors a closing reaction. These are tendencies, not rigid scripts or quotas. An explicit placement request enables rare emoji use when frequency was otherwise unspecified. A `none` frequency or global “no emojis” instruction clears placement and palette. Serious conversations avoid playful reactions, and formal prose remains emoji-free. Profiles still do not remember earlier messages or posts.

## Historical preset IDs

## Replacements for the original eight presets

| Preset | Personality | Emotion | Directness | Cadence | Punctuation | Vocabulary | Emoji |
| --- | --- | --- | --- | --- | --- | --- | --- |
| quietly_curious | quietly curious | reserved | balanced | measured | questions | plain | none |
| warmly_decisive | warm and decisive | open | direct | brief | complete | gentle | rare |
| patient_observer | patiently observant | steady | indirect | measured | minimal | plain | none |
| frank_reflector | frank and reflective | reflective | direct | detailed | fragments | precise | none |
| lightly_social | social and approachable | open | balanced | brief | questions | casual | occasional |
| careful_planner | careful and methodical | reserved | direct | detailed | complete | precise | none |
| steady_companion | steady and considerate | steady | balanced | measured | complete | gentle | rare |
| introspective_listener | introspective and attentive | reflective | indirect | brief | minimal | gentle | none |

## Ten added presets

| Preset | Personality | Emotion | Directness | Cadence | Punctuation | Vocabulary | Emoji |
| --- | --- | --- | --- | --- | --- | --- | --- |
| candid_explainer | candid and expressive | open | direct | measured | complete | plain | rare |
| measured_skeptic | measured and questioning | reserved | indirect | detailed | questions | precise | none |
| gentle_questioner | gently inquisitive | open | indirect | measured | questions | gentle | rare |
| plainspoken_ally | plainspoken and reliable | steady | direct | brief | fragments | casual | none |
| thoughtful_connector | thoughtful and sociable | reflective | balanced | detailed | complete | casual | occasional |
| calm_analyst | calm and analytical | steady | balanced | detailed | minimal | precise | none |
| expressive_observer | expressive and observant | open | indirect | brief | fragments | plain | occasional |
| deliberate_helper | deliberate and considerate | reserved | direct | measured | questions | gentle | none |
| curious_realist | curious and pragmatic | reflective | direct | measured | minimal | plain | rare |
| animated_collaborator | energetic and collaborative | open | balanced | detailed | fragments | casual | occasional |

These descriptors guide expression only. They do not assign demographic traits, scenario facts, or fixed dialogue.
