# Phone screenshots and ephemeral avatars PRD

Status: implemented and verified on 2026-11-30. All stages P1–P4 and requirements R-801–R-810 passed review and were documented. Final evidence and approximation limits are recorded in `memory/phone_screenshots/P4-review.md`.

## Product objective

Generate mobile artifacts that read as screenshots taken inside an iPhone or Android app. A long conversation, post, or comment thread must become an ordered set of phone-sized captures instead of one unusually tall image or a failed render. Invented participants may have format-appropriate profile pictures, while standalone avatar assets exist only during generation.

This PRD extends the existing category workflow. It does not authorize copying a live account, using a real person's likeness, fetching platform assets, or changing previously accepted artifact bytes.

## Scope and definitions

- **In scope:** mobile `messaging` (generic, iMessage, WhatsApp, Discord, Telegram, Messenger), `social_media` (Reddit, Instagram, X), `video_platform` (YouTube comments and live chat), `forum`, and `customer_service` templates. The existing `video_comments` alias follows `video_platform`. Other mobile screen categories keep their current renderer until a later amendment.
- **Out of scope:** desktop app/web captures and avatars, mobile email and webpage routes that are not currently supported, live service navigation, video, interactive controls, and changes to PDF records.
- **Capture:** one native-resolution image of an app screen, including operating-system status and navigation areas. A screenshot has no exterior phone bezel.
- **Mockup:** an optional, separately named presentation image placing an unchanged capture inside a locally drawn device frame. It is never substituted for the native capture.
- **Page:** one capture in a scroll sequence. Page order and content coverage are internal metadata; no artificial page number, continuation label, or fabrication cue appears inside an ordinary screenshot.
- **Temporary avatar:** an intermediate image asset used to render one or more pages. Its pixels may remain visible in the final screenshots, but the standalone asset, base64 form, and temporary HTML are deleted after rendering and validation.

## Baseline behavior before implementation

`VisualParameters` currently has a mobile width/height and `profile_pictures: Literal[False]`. The mobile renderer emits one PNG and rejects viewport overflow. Messaging may enlarge an omitted height to fit an estimated count, producing a tall image that no longer looks like a phone capture. Mobile messaging shares one HTML/CSS template; social platforms have separate templates. Accepted artifacts are versioned and must retain exact bytes. The rendering guard currently rejects external `src` values and CSS `url(...)`; avatar support must extend this guard narrowly without permitting network resources or model-supplied markup.

## Product decisions

| Decision | Required behavior |
| --- | --- |
| Default output | Native phone screenshot sequence. One image when content fits. |
| Default phone | iPhone profile for generic/new mobile requests; iMessage is iPhone-only. Android is selectable for compatible apps. |
| Initial profiles | Versioned `iphone_island` (393 × 852 logical pixels, 3× raster), `iphone_notch` (390 × 844, 3×), `android_gesture` (360 × 800, 3×), and `android_three_button` (360 × 800, 3×). Treat these as design profiles, not claims about a specific hardware model. |
| Profile safe areas | `iphone_island`: 59 px top/34 px bottom; `iphone_notch`: 47/34; `android_gesture`: 28/24; `android_three_button`: 28/48. Each profile versions its cutout geometry and icon coordinates. |
| Long content | Keep the chosen phone viewport fixed and emit successive scroll captures. Do not grow a screenshot to 1,400 or 4,096 pixels high to fit content. |
| Screenshot count | `quantity` remains the number of artifacts. Optional `capture_count` is an exact number of ordered phone captures **per artifact**, separate from `quantity`; omitted means the deterministic minimum under the boundary rules below. |
| Avatar default | Off, preserving current requests. `profile_pictures: true` enables generated, invented avatars with platform-specific placement. |
| Asset lifetime | Avatar intermediates live only in a job-scoped temporary directory or memory. Final capture files and metadata remain subject to normal human review and retention rules. |
| Limits | Default maximum 24 captures per artifact version, configurable up to 100. Exceeding the limit fails with a clear count/limit error and no partial publication. |

## Requirement register

### R-801 — Phone device contract and compatibility

Required behavior: Introduce `request_version: 2` for new mobile requests in the enumerated in-scope categories. The normal `generate --prompt` and `generate --request` entry points materialize version 2 for those categories when a version is omitted; callers who need the former single-canvas behavior explicitly set `request_version: 1`. Compatibility `generate-v2` and `dataset-v2` retain version-1 behavior and reject version-2 phone requests with a direction to use normal `generate`; out-of-scope mobile categories and desktop requests retain their current version/default route. Existing version-1 decisions validate their saved image bytes and metadata without re-rendering. A version-1 revision uses the legacy renderer path and its then-current template version, leaving the earlier version untouched. Version 2 adds a versioned `device_profile`, operating-system family, logical viewport, raster scale, safe-area geometry, status/navigation style, theme, optional `capture_count`, optional `avatar_style`, and optional `mockup` export. Resolve an omitted profile to `iphone_island` and persist that choice; profile-derived OS, dimensions, scale, insets, and cutout geometry are read-only values. A version-2 width/height override must exactly match the selected profile or fail with an actionable profile-selection error. Version-2 phone outputs are PNG captures only; reject any `output_formats` containing `pdf`, including mixed PNG/PDF requests, while preserving version-1 PDF behavior. Resolve explicit Android profiles only for supported apps. Reject iMessage on Android and mismatched profile/OS combinations before model calls. Keep desktop routing unchanged; update shipped YAML examples to declare their intended version.

Acceptance criteria: All four profiles round-trip through request, intent, job record, and renderer metadata. The PNG pixel dimensions equal logical dimensions multiplied by raster scale. iMessage/Android, any version-2 PDF selection, and conflicting explicit dimensions fail before content generation. Omitted-version new in-scope mobile requests become version 2; out-of-scope and desktop routes retain current behavior; an explicit version-1 request retains the old renderer; existing pending/accepted version-1 records can still be inspected, resumed, revised, and decided without migration or byte changes.

### R-802 — Native operating-system screen framing

Required behavior: Draw separate iPhone and Android system chrome using local markup and vector shapes. Versioned profile data fixes the numeric safe areas in the table above and the cutout/icon bounds. Native screenshot pixels include a black Dynamic Island, notch, or punch-hole mask appropriate to the selected profile, but no exterior hardware bezel. iPhone variants show readable time and signal/Wi-Fi/battery icons plus a home indicator. Android variants show status icons and the selected gesture or three-button navigation region. The app header, conversation/post body, and composer stay inside the profile's safe content area. Use a persisted `captured_at` time: derive it from the latest structured content timestamp plus five minutes unless explicitly supplied; use one local clock value and stable full signal/Wi-Fi/battery indicators across all pages. If no valid timestamp exists, use a deterministic profile default. Light/dark icon and time contrast must be at least 4.5:1 against their immediate background. Keep all controls inert and local. An optional mockup adds a device frame around each already validated native capture, leaving capture bytes unchanged.

Acceptance criteria: One iPhone and one Android reference capture at each supported theme show distinct, correctly aligned system areas and at least 4.5:1 status contrast. No requested text or controls overlap a cutout, status bar, home indicator, or Android navigation area. Native captures have no exterior bezel; each requested mockup is separately labeled in metadata, has a larger canvas, and is included in the same exact-version decision set. No external asset request occurs.

### R-803 — Platform composition inside each phone

Required behavior: Maintain recognizable platform-specific mobile layout and use the selected OS only for system chrome and genuine OS-specific app differences. Preserve iMessage's iPhone-only styling; adapt compatible chat apps to iPhone and Android status/navigation conventions. Mobile social/forum captures keep their post/comment structures rather than being rendered as messaging bubbles. Repeat persistent app chrome on every page of a scroll sequence, while the content pane advances by its recorded scroll offset.

Acceptance criteria: The same structured conversation can render in compatible iPhone and Android profiles without changing sender, text, order, or timestamps. A Reddit post, generic forum post, and Discord chat keep distinct avatar and content positions. No page displays a topic as an invented group-chat name or displays a scroll page number in app UI.

### R-804 — Deterministic overflow splitting

Required behavior: Render the complete structured content into a measured scrollable content pane. With no `capture_count`, use a deterministic greedy splitter: fill each pane to the last complete semantic boundary (message, comment, post section) that fits; if no boundary fits, advance by complete text lines through the oversized block. The result is the minimum set under this boundary rule, rather than an absolute mathematical minimum that cuts arbitrary blocks. Preserve original text and message IDs; never ask the model to shorten text solely to fit one screen. For a block spanning captures, overlap at most 15% of the content-pane height and ensure each text line is wholly visible and unobscured on at least one page. Partial edge appearances may occur as they do in ordinary scrolling. Keep chronology, reply indentation, and per-person styling stable across pages. Candidate scroll offsets are limited to complete semantic-block or complete rendered-text-line boundaries, never arbitrary pixel increments. An explicit `capture_count` is exact per artifact: distribute content over that many advancing, nonduplicate candidate offsets when possible, with each page adding at least one previously uncovered complete block or line; reject a count below coverage needs or above that finite number of useful positions. A one-screen item without an explicit count produces exactly one capture.

Acceptance criteria: A short thread produces one screenshot; an eight-to-ten-message thread at a standard phone profile produces as many screens as needed without a tall image; an oversized single message is fully covered across successive captures without text mutation. A line-level DOM coverage oracle checks every required line rectangle against each capture's visible content pane and fixed overlays, proving that each line is complete and unoccluded on at least one page. Page offsets, overlap, and first/last covered content IDs are recorded internally. Explicit `capture_count` values below or above the useful range fail without dropping or duplicating pages. Re-rendering the same structured content, profile, assets, template version, pinned Chromium build, fonts, and raster settings gives the same boundaries and pixel hashes.

### R-805 — Atomic multi-page artifacts and review

Required behavior: Store a capture set as one artifact version with ordered filenames (`ART_000001_p001.png`, etc.), per-page SHA-256, profile/template version, viewport, scale, scroll offset, overlap, and coverage map. If `mockup` is requested, create one separately named mockup for each page; all captures and mockups belong to one immutable manifest and one decision. PDF is not a phone output in this PRD. Preserve the whole-set manifest and source content in ground truth. Render every page, validate coverage, and finish temporary-asset cleanup before setting `pending_human_review`; if any step fails, quarantine or hold the set and publish none. For acceptance, stage the complete page set and manifest in a new version directory, verify every hash, fsync, then atomically expose that directory and commit one database decision record under a version lock. Use a small recovery journal to reconcile a crash or database failure between filesystem exposure and decision commit; never report a partial accepted set. Concurrent accept/reject attempts serialize against the version lock, and a repeated accept verifies the original manifest and bytes. A revision creates a new version and never rewrites an accepted page.

Acceptance criteria: A missing, changed, reordered, or duplicated page or mockup blocks acceptance. A two-page artifact cannot be partially accepted. Injected page-copy failure, process interruption, database commit failure, and concurrent accept/reject are recovered to exactly one coherent state with one manifest and no partial visible decision. Existing single-image decisions continue to work. A failed page leaves no files in accepted/output folders, and a successful decision preserves byte-identical copies of every reviewed image.

### R-806 — Ephemeral avatar generation and cleanup

Required behavior: Change `profile_pictures` to a boolean with default `false`; when true, create one avatar asset only for each invented identity that has an actual visible placement in the selected template/context. A group header may instead use one separate group-icon recipe keyed by chat ID and sorted member identity IDs; it is not misattributed to a single persona. Use an app-owned, job-scoped temporary directory with restrictive permissions or in-memory bytes. Use generated appearance recipes independent of voice, demographics, health topic, or harmful behavior; do not infer appearance from a persona label. Never fetch a real account picture or use a real person's likeness, copied character, trademark graphic, or text/logo inside an avatar. Keep an identity's avatar consistent across all pages of the same artifact and across a connected series using a deterministic local recipe. If a requested avatar cannot be generated or validated, fail clearly rather than silently substituting a portrait. Delete persisted raw avatars, data URIs, and temporary render HTML in `finally` on success, failure, cancellation, and retry. A cleanup failure leaves the job in recoverable `cleanup_pending` state; it cannot become `pending_human_review` or accepted until cleanup succeeds. At startup, scan only app-owned avatar directories with a stale lease older than 30 minutes and no live process lock; reject symlinks and never traverse outside the owned root. Keep only non-image recipe/style IDs, avatar hashes, cleanup outcome, and final screenshot pixels in durable records. Transient process memory is released with the process and is not represented as guaranteed secure erasure.

Acceptance criteria: With `profile_pictures: false`, no avatar generator runs. With `true`, identities with visible placements receive distinct assets and the same identity looks identical on every page; an identity without a placement produces no asset. After any terminal job state, no standalone avatar file or base64 image remains in drafts, logs, cache, or temporary directories. The final PNG still visibly contains the avatar. A cleanup failure holds `cleanup_pending`, and recovery completes without changing reviewed bytes or deleting a live job's assets.

### R-807 — Avatar style and placement by platform

Required behavior: Select avatar style and placement from a versioned platform matrix, not from a universal round-photo rule. Default choices are:

| Surface | Avatar treatment when enabled |
| --- | --- |
| Discord mobile chat | Distinct circular user images or illustrations beside author message clusters and in appropriate header/list positions; keep one avatar per identity in the active thread. |
| Messenger mobile | Circular contact pictures in the header and incoming message clusters; outgoing bubbles follow the platform layout. |
| iMessage | Contact or group photo/icon in the conversation header; group sender labels and images only where the selected iPhone layout naturally uses them. Do not put a portrait beside every bubble. |
| WhatsApp and Telegram | Header or conversation-list pictures; in-thread images only where that platform/context shows them. Preserve existing sender labeling. |
| Reddit | Distinct small account avatars or original abstract/custom-character styles in post/comment positions. Do not copy Reddit's Snoo art or use a chat-style portrait by default. |
| Generic forum | Site-appropriate invented user badges, abstract icons, or portraits according to the forum template, aligned with post/reply metadata. |
| Instagram, X, YouTube comments/live chat | Circular account/channel avatars at their existing author locations; avoid adding an image where the specific view normally has none. |

An explicit avatar style (`auto`, `portrait`, `illustration`, `abstract`) may override the generated art style where compatible with the platform, but never the platform's placement. The template's context controls which identities are eligible: iMessage header-only views may need only a contact or group asset; Discord message rows can use every speaking identity; Reddit/forum comments use the displayed author identity. Default/initials or no-avatar states remain available when `profile_pictures` is false. Desktop avatar support is out of scope for this PRD.

Acceptance criteria: Visual references for Discord, Messenger, iMessage, WhatsApp, Telegram, Reddit, and forum show different appropriate avatar placement. Each visible avatar maps to the correct saved identity across pages. Disabled avatars retain current template behavior. A disallowed external image URI or model-authored HTML fails validation before browser rendering.

### R-808 — Image input validation and local rendering guard

Required behavior: Accept avatar pixels only from the trusted temporary avatar stage. Decode only single-frame PNG or WebP with at most 1,024 × 1,024 pixels, 2 MiB encoded bytes, and 4 MiB decoded RGBA bytes; accept ordinary RGB/RGBA and WebP alpha after normalization, but reject animation, fully transparent images, MIME/byte mismatch, and decode errors. Normalize accepted images to at most 256 × 256 pixels and 512 KiB before embedding. Permit only a validated in-memory `data:image/png` or `data:image/webp` source in the renderer; continue rejecting HTTP(S), file URLs, SVG scripts, CSS URL imports, and arbitrary model-supplied `src` or markup. Render with network blocking. Do not log or serialize image bytes. Fail on malformed, oversized, or unreferenced temporary assets.

Acceptance criteria: Adversarial `src`, CSS URL, malformed data URI, oversized image, and image/script payload tests fail before capture. Valid local PNG/WebP avatars render offline in every enabled template. No page triggers a network request. Hashes in internal metadata match the validated temporary bytes before cleanup.

### R-809 — Generation workflow and precedence

Required behavior: Intent interprets explicit phone OS/profile, `capture_count`, mockup, and avatar instructions before route selection; unspecified fields use the defaults above. The structured `--request` path retains its explicit route and fields. Add a local avatar stage and measured pagination stage after structured content review, followed by whole-set render validation, a local generation-audit record, and human review. The Documenter agent remains part of PRD **implementation** workflow, not a new runtime model role. Keep word targets and message counts scoped to the whole artifact, not each page; `quantity` counts artifacts and `capture_count` counts pages within each artifact. Reject an exact page count that cannot provide distinct complete coverage at the chosen phone size. Preserve the existing Intake → Coder → Reviewer → Documenter implementation workflow for this PRD.

Acceptance criteria: Intent-first natural-language requests and structured requests produce equivalent phone/profile behavior. No model call generates HTML, image bytes, page labels, or final PNGs. The model cannot change the number of messages to satisfy a page budget. A `quantity: 2` request with no `capture_count` yields two independently paginated artifacts; a `quantity: 2, capture_count: 3` request yields exactly three useful pages in each artifact or an explicit conflict. Both paths save the same page and avatar metadata shape.

### R-810 — Verification and release

Required behavior: Add offline contract, routing, pagination, renderer-security, temporary-lifecycle, decision, and legacy-compatibility tests. Render and inspect references for every initial device profile in light/dark, a one-page and multi-page messaging thread, one oversized block, Discord/Messenger/iMessage, Reddit/forum, avatar on/off, and a mockup. Include at least one capture for every in-scope category and the `video_comments` alias, with a customer-service overflow case. Check output dimensions, safe-area clearance, pixel/text coverage, deterministic page order, avatar consistency, no network, cleanup, and atomic exact-version acceptance. Run the full existing suite and the desktop reference verifiers. Document device approximation limits and record review/project standing before declaring implementation complete.

Acceptance criteria: Every requirement R-801 through R-810 has passing evidence in the Reviewer result, Documenter records no unresolved issues, the full suite and desktop reference checks pass, and no previously accepted file hash changes. Reference images are fixtures for rendering verification, not replacements for normal model generation.

## Generation scopes and implementation interfaces

| Stage | Input | Output | Durable? |
| --- | --- | --- | --- |
| Intent/request validation | User prompt or typed request | Category, platform, device profile, avatar flag/style, capture options | Yes |
| Scenario/content generation | Existing identity/persona pool and request | One complete structured conversation/post/thread | Yes |
| Temporary avatar stage | Invented identity IDs and platform style matrix | Validated local image bytes and identity-to-avatar map | No image bytes; metadata only |
| Measured pagination | Structured content, template, device profile, avatar dimensions | Ordered scroll offsets and coverage map | Yes |
| Capture/render validation | Each offset in one fixed device viewport | PNG pages, optional separate mockup, hashes and coverage evidence | Final PNGs/metadata only |
| Human decision | Exact reviewed page set | Accepted/rejected version and immutable accepted copies | Yes |

The first implementation should use built-in versioned phone profiles and local, deterministic avatar recipes. A later provider may make more varied portraits, but it must satisfy the same invented-identity, reproducibility, security, and deletion rules before it is enabled.

## Representative verification cases

1. A six-message WhatsApp conversation on `iphone_island` fits one capture, including safe status and home areas.
2. The same conversation on `android_gesture` uses Android status/navigation layout and the same six messages.
3. A long three-person chat produces multiple fixed-height captures with identical participant pictures and no omitted line.
4. A long single bubble spans scroll captures; every line is complete in at least one image and the bubble text remains byte-for-byte unchanged in structured content.
5. A Reddit thread uses distinct original account avatars, while a forum uses its own badge treatment; neither receives Messenger-style chat portraits.
6. Failure on page two publishes no page; retry and exact-set acceptance preserve all reviewed page hashes.
7. Avatar stage success, failure, cancellation, and stale-directory recovery leave no standalone avatar behind.

## Design references

Apple describes the iPhone status bar and safe areas in its [status bar](https://developer.apple.com/design/human-interface-guidelines/status-bars) and [layout](https://developer.apple.com/design/human-interface-guidelines/layout) guidance. Android describes status/navigation bars, insets, and display cutouts in its [system bars](https://developer.android.com/design/ui/mobile/guides/foundations/system-bars) and [edge-to-edge](https://developer.android.com/develop/ui/views/layout/edge-to-edge) guidance. [Apple Messages](https://support.apple.com/en-lamr/guide/iphone/iphb10c80fc5/ios), [Discord](https://support.discord.com/hc/en-us/articles/4409388345495-Per-Server-Profiles), and [Reddit](https://support.reddithelp.com/hc/en-us/articles/360043036152-How-do-I-update-my-avatar-image) document different avatar/contact-icon capabilities. These references guide the local approximations; they do not supply artwork or live data.

## Open decisions

None for the first implementation. Intake must assign each requirement exactly once and may group coupled requirements in a stage; an initial grouping is R-801, then R-802–R-805, then R-806–R-809, then R-810. A later expansion to additional device profiles or mobile email/webpage routes needs a separate PRD amendment.
