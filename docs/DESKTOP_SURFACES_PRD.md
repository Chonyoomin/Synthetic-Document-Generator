# Desktop email, application, and webpage surfaces PRD

## Goal

Extend `generate-v2` with recognizable desktop screenshots. Add email client views, desktop application views for supported messaging platforms, desktop browser views for supported social/video platforms, and a generic desktop webpage. Keep existing mobile screenshots, PDFs, authored templates, review/quarantine, local provenance, and exact-version publication behavior intact. Render locally with HTML/CSS and Playwright; never navigate to a live service or load remote assets.

The design reference viewport is 1440 × 900; 1280 × 800 is the minimum tested desktop viewport. These are locally drawn approximations of current interfaces, not live replicas. Visible content must read naturally, use invented identities and reserved `example.com`/`example.org`/`example.net` email addresses or `.example` webpage hosts, and contain no fabrication, sample, or generation-origin cues. Keep provenance in ground truth. The synthetic marker policy for official-looking records remains unchanged.

## Supported surface matrix

| Category | Surface | Platforms or views | Desktop composition |
| --- | --- | --- | --- |
| `email` | `desktop_web` | `gmail`, `outlook`, `hotmail`, `yahoo_mail` | Browser chrome, mail navigation, selected message and message list |
| `email` | `desktop_app` | `outlook`, `apple_mail` | Window chrome, folder/list/reading panes |
| `messaging` | `desktop_app` | `discord`, `telegram`, `whatsapp`, `imessage` | App window, conversation navigation and active thread |
| `messaging` | `desktop_web` | `discord`, `telegram`, `whatsapp`, `messenger` | Browser chrome, service navigation and active thread |
| `social_media` | `desktop_web` | `reddit`, `instagram`, `x` | Browser chrome, platform navigation, post and replies |
| `video_platform` | `desktop_web` | `youtube_comments`, `livestream_chat` | Browser chrome, video/stream context, comments or live chat |
| `webpage` | `desktop_web` | `article`, `landing_page`, `forum_thread`, `support_page` | Browser chrome, invented site navigation and page content |

Hotmail is an alias for the current Outlook.com interface, not a separate retro design. Preserve the requested alias in internal request metadata while using the Outlook web template. Messenger uses a desktop web view; its discontinued standalone desktop app is not presented as current. Existing `corporate/internal_email` PDFs remain a separate category. Existing mobile requests with omitted surface retain their current dimensions and template IDs. Unlisted combinations fail before model calls.

## Data and capture rules

- `visual_parameters.surface` selects `mobile`, `desktop_app`, or `desktop_web`. Desktop defaults to 1440 × 900 if dimensions are omitted, accepts widths 1280–4096 and heights 800–4096, and accepts only `light` or `dark` theme. Explicit invalid dimensions/themes fail before generation. Preserve explicitly supplied supported dimensions.
- Email uses a typed `Content.email` object for sender display name and reserved-domain address, To/Cc recipients, sent time, mailbox, unread count, selected message summary, and bounded adjacent inbox rows. `Content.title` is the subject, `paragraphs` are the selected body, and optional `messages` are a thread. Sender/recipient/subject/body/timestamps must agree between list and reader panes. Reject missing required email fields, duplicate or malformed recipients, and non-example addresses.
- Generic webpages use typed `Content.webpage` metadata: invented site name, `.example` host, short navigation labels, and bounded page sections/cards. `Content.title`, `paragraphs`, `messages`, and `fields` remain visible. Do not accept raw model HTML, CSS, scripts, live URLs, or external images.
- Desktop layouts may show ancillary invented list items for context, but every requested title, body paragraph, field, selected email, message, comment, and reply must be visible in the capture. Label required DOM elements and reject screenshots when they are clipped by an inner scroll pane, fixed control, or viewport. Do not hide requested text to pass overflow checks.
- `template_id`, `template_version`, canonical platform, requested alias, surface, viewport, and local provenance are recorded in ground truth and artifact metadata. Built-in desktop template IDs differ from mobile IDs. Authored desktop templates have surface-specific keys and cannot silently override mobile templates or vice versa. Legacy authored mobile versions still load.

## Requirement register

## R-601
Implement the supported category/platform/surface matrix, including `email` and `webpage` request categories, canonical alias handling, and desktop viewport normalization. The surface is independent of the existing PDF `layout` field. Validate unsupported combinations, conflicting platform/artifact type, themes, and dimensions before the planner or generator. Preserve mobile defaults and existing PDF category behavior. Pass and persist canonical surface/platform and requested alias through generation, rendering, and ground truth.

Acceptance: every matrix row parses; unsupported combinations fail before model calls; omitted mobile surface keeps current 390 × 844 behavior and template selection; desktop defaults to 1440 × 900; explicit 1280 × 800 works; Hotmail resolves to Outlook web while preserving the alias; Messenger desktop app is rejected.

## R-602
Dispatch built-in templates by category, canonical platform, and surface with distinct desktop template IDs and version hashes. Add surface-aware authored-template storage/lookup and validation without disturbing existing mobile catalog paths or pinned versions. Add desktop browser/window chrome as local noninteractive markup. Extend Chromium validation to detect required text clipped within nested panes or covered by fixed controls; preserve global overflow and network blocking.

Acceptance: desktop routes cannot load mobile templates; authored desktop overrides only the matching surface; mobile authored overrides still work; an unseen change to shared desktop CSS changes template version; a deliberately clipped required element fails with no published artifact; desktop browser address text never causes navigation.

## R-603
Add typed email content validation and generation guidance, then render Gmail, Outlook.com/Hotmail, Yahoo Mail, Outlook desktop, and Apple Mail desktop open-message views. Make each client recognizable through its navigation, mailbox/list/reader composition, typography, colors, and controls. Hotmail uses the Outlook.com visual design. Display subject, sender, To/Cc, sent time, body, and consistent selected-row preview; use invented adjacent rows only. Preserve all supplied paragraphs, fields, and thread messages visibly.

Acceptance: all five email platform choices render at their supported surface(s) with distinct IDs; Hotmail and Outlook web share the visual template; required email fields validate, round-trip in ground truth, and appear escaped in HTML/PNG; long subject/multiple recipients do not clip; no real email addresses or origin cues appear in ordinary screenshots.

## R-604
Render desktop messaging for Discord, Telegram, WhatsApp, and Apple Messages as applications, and Discord, Telegram, WhatsApp, and Messenger as desktop web views. Use recognizable platform-specific navigation and conversation composition: Discord server/DM rail, Telegram folders/chat list, WhatsApp chat list, Messages for Mac conversation sidebar, and Messenger web messages. Headers show participants or channels, not a topic summary. Preserve sender names, order, timestamps, and every requested message. Keep fake adjacent conversations deterministic and internally consistent.

Acceptance: each supported combination has a distinct desktop ID and appropriate app or browser frame; screenshots at 1440 × 900 and 1280 × 800 have readable requested messages with no inner clipping; existing five mobile messaging designs and their template IDs remain unchanged; discontinued Messenger desktop app requests fail validation.

## R-605
Render desktop web views for Reddit, Instagram, X, YouTube comments, and YouTube livestream chat. Use browser chrome and platform-specific desktop navigation, sidebars, content columns, and controls. Reddit shows community/post/votes/replies; Instagram shows account and text-first post without invented image media; X shows post and thread with engagement; YouTube comments shows video/channel context and sorted comments; live chat uses a separate chat pane and preserves chronological message order and mode. Preserve all structured post data, fields, comments, and reply relationships.

Acceptance: all five desktop IDs differ from their mobile IDs; subject text is in the post/video, not generic browser header; replies are nested only where appropriate; live chat order is unchanged; all requested values appear escaped and unclipped at both desktop reference sizes; ordinary screenshots have no origin cues.

## R-606
Add a generic desktop webpage category with `article`, `landing_page`, `forum_thread`, and `support_page` views. Render an inert browser address bar and locally authored page structure with site header, navigation, main content and relevant sidebar/cards. Use invented `.example` hosts and structured text; never fetch a real webpage or render model-supplied raw HTML. Preserve all supplied title, paragraphs, fields, and messages.

Acceptance: each view has a fitting desktop composition and distinct template metadata; invalid host, raw HTML, unsupported view, or external asset fails before render; long text either fits or is rejected for revision rather than silently clipped; mobile and PDF categories remain unaffected.

## R-607
Add offline contract/routing/serialization tests, local Chromium clipping and network tests, and representative desktop renders for every supported design at 1440 × 900 plus boundary cases at 1280 × 800 and both themes. Visually inspect a reference contact sheet and individual captures. Run the complete existing test suite, update `docs/generation-scope.md` and operator examples, and record execution evidence plus final project standing through Intake → Coder → Reviewer → Documenter. Do not add code comments or docstrings.

Acceptance: full suite passes; desktop references and hashes are saved under `output/desktop-surfaces/`; all seven requirements receive passing source/evidence review; Documenter records completion with no unresolved issues and states approximation limits.
