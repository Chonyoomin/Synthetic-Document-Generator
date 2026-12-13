# Persona web handles and matching webpage URLs PRD

Status: implemented and independently reviewed; R-901–R-906 passed, H1–H3 documented, and final project standing saved on 2026-11-30. No unresolved issues. References remain unaccepted offline fixtures.

## Objective

Make newly generated online personas use varied, memorable handles instead of names followed by padded numbers. A generated desktop webpage must show an address that belongs to its visible site and identifies the page being shown. Handles and URLs remain invented, stable within a connected series, and local presentation data.

## Original behavior before implementation

`generate_identity()` creates `username` as a normalized full name plus a six-digit index, and also uses that string as the email local part. Social and video templates may prefer model-supplied `Content.social.handle` or `Message.handle` over the saved identity username. Missing webpage identities can display `contributor_1`. Desktop webpage content has a required invented `.example` host but no page path; the browser frame shows only that host. Other desktop web templates use category-level addresses, so different platforms can display the same unrelated host.

## Scope and decisions

| Area | Decision |
| --- | --- |
| New handles | Use a versioned, deterministic local handle recipe for newly generated identities appearing on webpage, blog, forum, social, video, or web-based chat surfaces. The saved identity owns the canonical handle; persona voice does not. |
| Default style | Varied word combinations, name fragments, alliteration, and compact aliases. Default recipes contain **no numeric suffix**. Examples such as `mossbound`, `papercomet`, and `luma_afterlight` illustrate style, not required outputs. |
| Explicit handles | A user-supplied handle takes precedence after validation. Digits are allowed when explicitly requested, but no automatic six-digit serial is appended. |
| Display | Store one unprefixed canonical handle. Render `@`, `u/`, or another platform label locally; keep the same underlying identity consistent within an artifact and connected series. |
| Email | Generate email local parts independently. Changing a web handle must not silently change an email address or formal-record identifier. |
| Web URLs | Desktop browser views show an inert, canonical display address built from the selected site/platform, page kind, and page content. Invented site hosts stay under `.example`; no browser navigation or external request is introduced. |
| Compatibility | Saved identities, explicit structured handles, existing artifact versions, decisions, and accepted bytes stay unchanged. Revisions reuse saved handles unless the user explicitly changes one in a new version. |

Phone app screenshots and desktop application windows have no browser address bar. This PRD does not add one. It does not change legal/medical records, PDF URLs, live accounts, or the existing human review and publication gates.

## Requirements

### R-901 — Canonical handle contract and precedence

Add a `handle_recipe_version` to newly generated online identities and persist the chosen canonical handle with the identity. It must be a distinct field from the internal `PERSON_...` ID, display name, email address, and voice persona. Use a conservative local cross-platform grammar: 3–24 lowercase ASCII letters, digits, or underscores, beginning with a letter, with no leading/trailing or repeated underscore. The automatic recipe uses letters and at most one underscore, with **no digits**. Explicit user handles may include one or two digits where the selected platform adapter allows them; reject longer digit runs, unsafe characters, reserved words, and duplicates after case folding. Never put `PERSON_...`, `contributor_1`, a seed, or a job index in a new visible handle.

Precedence for a new artifact is: explicit user handle for an identity, then a saved handle for a reused identity, then the local recipe. For model-generated `social.handle` and message handles, resolve the visible value from the saved identity instead of accepting a conflicting model string. A user-authored structured content payload with an explicit handle remains authoritative for its exact version if it validates and is internally consistent. Report conflicting explicit handles for one identity rather than silently showing two accounts.

**Acceptance:** The same identity has one canonical handle in post, comments, replies, and metadata. Explicit handles survive prompt and structured request paths; a conflicting or duplicate handle fails before rendering. Existing saved handles and decisions do not change.

### R-902 — Varied deterministic generation and collision handling

Use a versioned, local vocabulary and at least four composition families. Select from a stable identity/group seed, with independent choices for pattern, words, and separator. A persona's non-sensitive style may influence the broad pattern only when already assigned; do not derive handles from age, gender, ethnicity, health condition, harmful behavior, or the document topic. Avoid profanity, slurs, real brands, celebrity names, and strings that imply an official account. Do not consult live services or claim that a plausible handle is globally unclaimed.

Enforce uniqueness inside the identity pool and connected series. Resolve collisions by trying another lexical combination, never by adding a padded number. Bound attempts and fail clearly if uniqueness cannot be achieved. The same identity group and assignment inputs reproduce the same handle; unrelated jobs may vary. A connected series or revision retains the original identity-to-handle map.

**Acceptance:** A seeded sample of 100 new online identities contains no automatic digits, padded suffixes, duplicates within a pool, or internal IDs. At least four composition families appear across the sample, and a four-person online thread uses at least two visibly different handle shapes when no explicit handles constrain it. Repeating the same seed/group produces identical assignments; changing the seed for an independent job can produce a different set.

### R-903 — Platform and persona presentation

Apply the canonical handle through the existing social, video, forum, webpage discussion, blog comment, and web chat presentation paths on mobile and desktop. Platform adapters add only the visible prefix and formatting appropriate to their template. A displayed reply target uses the parent author's resolved handle. A handle must never be used as an invented group-chat title, replace a display name where that template shows names, or leak into an email address. For new generated webpage content, reject unknown `PERSON_...` authors instead of creating numbered `Contributor` fallbacks; keep the historical fallback only when inspecting or revising saved legacy content.

**Acceptance:** Reddit post/comment authors, X and Instagram accounts, YouTube comments/live chat, forum replies, and webpage discussion authors use the intended saved identities. Parent mentions and avatars map to the same identity. iMessage direct messages keep their native name/contact layout. A review of at least 20 rendered handles across these surfaces finds no repetitive numeric pattern or topic-derived stereotype.

### R-904 — Canonical webpage address

Add a validated page path to new `WebpageContent` records while preserving the current `.example` host rule. For a newly generated invented site, derive the default host from the visible site-name slug and derive the default path from page kind and title: landing `/`, article or blog `/articles/<title-slug>` or `/posts/<title-slug>`, forum `/threads/<title-slug>`, and support `/help/<title-slug>`. Use lowercase, bounded, percent-safe path segments; reject scheme, port, query, fragment, traversal, control characters, and external URLs. For an explicit structured `.example` host, the non-generic host labels must contain the normalized site-name tokens, in any order; `notes.atrium.example` and `atrium-notes.example` both identify `Atrium Notes`. An explicit non-landing path must use the page-kind prefix and end with the deterministic title slug. Reject a mismatch rather than silently changing the requested address. A title or section revision updates the new version's derived path, while the earlier version remains unchanged.

Use a versioned desktop-web address resolver for other supported browser views. Its host must reflect the selected platform or site rather than a generic category host, and its path must be derived from the shown community, channel, thread, post, or message context. The same canonical address appears in the browser bar and local artifact metadata. Render it as inert escaped text; never navigate to it, fetch it, or turn model-authored page prose into HTML links. Keep the existing plain-text content guard; validate URL metadata in its own narrow field instead of opening URL syntax in arbitrary body text.

**Acceptance:** A generated `Atrium Notes` article titled `Reading Room Plans` can display an address such as `atrium-notes.example/articles/reading-room-plans`, while its masthead names the same site. A forum thread and support page get distinct matching paths. A Reddit-like desktop view cannot show a generic category host. Mismatched site/host/path combinations and unsafe URL strings fail before browser rendering. No network request occurs.

### R-905 — Intent, structured input, and continuity

The intent agent extracts explicitly requested handles, site name, and `.example` host/path before route selection; omitted values use local generation. A structured request retains its explicit route and fields. Keep handle selection in the existing identity/persona/content workflow, before model content generation, and pass the saved identity-to-handle map to the generator and reviewer. The model may write post text but cannot assign a new account to an existing identity. `quantity` creates independently resolved artifacts unless the request reuses identities; connected artifacts keep handles and site identity stable. Persist the handle recipe version, inputs needed for reproducibility, URL derivation version, final host/path, and conflict findings in internal records only.

**Acceptance:** Equivalent prompted and structured requests produce the same handle and URL behavior for the same explicit inputs. A connected three-page discussion keeps handles and host stable. An explicit revision of one handle or page title creates a new version without rewriting earlier screenshots, ground truth, decisions, or accepted files.

### R-906 — Verification and release

Add offline contract, generator, collision, precedence, renderer, URL-validation, intent, series, revision, and legacy tests. Render and inspect references for a webpage article, landing page, forum thread, support page, Reddit, Instagram, X, YouTube comments/live chat, and a connected multi-author thread. Check visible handle variety, identity consistency, browser address/content agreement, local-only rendering, and absence of visible fabrication labels. Run the full suite plus desktop reference verifiers. Record review and standing through Intake → Coder → Reviewer → Documenter before declaring implementation complete.

**Acceptance:** Reviewer records passing evidence for R-901–R-906, Documenter has no unresolved issues, all previously accepted file hashes remain unchanged, and the reference images remain fixtures rather than automatically accepted artifacts.

## Generation stages and data ownership

| Stage | Input | Output | Durable? |
| --- | --- | --- | --- |
| Intent/request validation | Prompt or structured request | Explicit handle and site/URL directions | Request record |
| Identity/persona assignment | Synthetic identity IDs, stable seed, optional explicit handles | Canonical handle map and recipe version | Yes |
| Site and path resolution | Page kind, site name, title, structured context | Canonical `.example` host and page path | Yes |
| Structured content generation | Saved identities and canonical site context | Post/page text and relationships | Yes |
| Presentation/rendering | Content, handle map, canonical URL | Local screenshots with inert labels | Final images and metadata |
| Human review | Exact rendered version | Accept, reject, or revise decision | Yes |

## Representative checks

1. Four invented speakers receive varied, nonnumeric handles; the same names and handles recur across a connected Reddit or forum thread.
2. A post author and a reply to that author show the same handle in metadata, visible text, and avatar mapping.
3. An explicit `@quietmoss7` remains intact when valid, while two personas requesting the same handle fail before rendering.
4. An article's address bar, site brand, path, title, and saved metadata agree; changing the title in a new version changes only that version's derived path.
5. A desktop social screenshot uses a platform-matched reserved host and context path; no real webpage is opened.
6. Legacy screenshots with `name.000001` handles and host-only addresses remain byte-identical when inspected or decided.

## Limits

Local handle generation cannot prove that an invented handle is unused on a live service. Platform interfaces and URL structures are approximations; the renderer uses reserved local display hosts and makes no external request. These limits are documented in project records, not printed inside ordinary screenshots.
