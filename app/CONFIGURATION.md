# Configuration and secrets

For a version-2 mobile PNG with generated profile pictures or one product image, natural-language intent sets `image_generation: true`. A structured request can set `image_generation: true`, `visual_parameters.profile_pictures: true`, and/or `product_image: "an invented cobalt ceramic travel mug"`. The installed Codex CLI uses the application's existing ChatGPT login and its built-in image tool; no API key is required for this path. `SYNTHDOC_IMAGE_CODEX_MODEL` optionally selects the Codex model (default `gpt-6-sol`), and `SYNTHDOC_CODEX_IMAGE_TIMEOUT_SECONDS` sets the image-call timeout (default 300). The provider runs after content review. A failed CLI call stops the artifact instead of substituting a local drawing. Product images are supported in mobile social, blog, forum, and video post PNGs. Generated images pass through temporary trusted asset storage and are removed after rendering; internal capture manifests retain the Codex model and image hashes. HTML, PDF, and desktop image generation are outside this amendment.

Normal requests default to the packaged `synthdoc/codex.yaml`, using the installed Codex CLI and saved login for planning, generation and quality review. Copy that file to customize models, supported effort values, limits and paths. Each stage has a normal and escalated route. Use `--config PATH` or `SYNTHDOC_CONFIG` for explicit overrides. Existing demo configurations remain explicit fixture choices; an ordinary request never falls back to a fixture after a Codex error.

`config/example.yaml` remains an optional direct API example. Replace its `SET_*_MODEL_ID` placeholders and install the corresponding LangChain integration. A route without effort sends no effort parameter and records that effort is not applicable.

Codex routes use `codex:MODEL_ID`. `SYNTHDOC_CODEX_BIN` selects an executable and `SYNTHDOC_CODEX_TIMEOUT_SECONDS` sets the per-call timeout (default 180; maximum 1800). The CLI worker is ephemeral and read-only, receives prompts over stdin, and returns schema-constrained JSON. The adapter records actual reported input/output usage and cached/ reasoning counts when present. Output-token guidance is advisory because no verified hard Codex CLI output-token cap is exposed; provider metadata records that limitation. Unknown usage retains the full reserved allowance.

The numeric limits are configurable operational defaults, not measured quality or cost guarantees. Layouts `narrative` and `document` support prose; `data_table`, `chart_report`, and `dashboard` support structured data visuals. Add a registered Jinja2 template to extend the layout catalog. Set `content_policy` to your intended generation boundaries. The normal profiles require invented names and data only, without copied real-world material or actionable medical dosing. Provider refusals must remain explicit failures.

## Output language and persona voice

English is the default. In a natural-language request, explicitly say “in Japanese,” “in Korean,” or name another language; the intent agent keeps that selection before planning. In structured YAML, set `language` to any valid BCP-47 code, such as `ja`, `ko`, `sw`, or `pt-BR`. If the prompt in a structured request names a language, the `language` field must agree. A `faker.locale` value controls locale-specific data and date formatting independently; it is not a translation instruction.

Non-English screenshot generation returns internal `display_names` and `ui_translations` records for the chosen template. Review requires all invented participant names and visible interface phrases before rendering. Built-in names, navigation, message text, title, fields, and surrounding context use the selected language. Brand names, handles, addresses, codes, and exact supplied quotations retain their spelling. Unknown time locales use numeric dates and 24-hour time. Non-English messaging with no explicit word target scales from 60 to 150 word equivalents by message count; unspaced scripts use character-based estimates and are never padded with artificial spaces. Saved persona profiles remain distinct and English shorthand is disabled in other languages. A failed language or voice review follows the normal bounded correction loop; exact outputs remain pending until a human decision.

Conversational `speaker_profiles` may set `punctuation_style: unpunctuated` or `grammar_style: loose`. Personality-weighted defaults vary those habits across speakers, while explicit settings take priority. `unpunctuated` skips most ordinary sentence marks; `loose` allows occasional readable grammar slips without a required count. Formal prose, urgent wording, identifiers, numbers, links, and exact quotations remain clear. See `docs/PERSONA_PUNCTUATION_AND_GRAMMAR_PRD.md` for acceptance criteria.

Conversational `speaker_profiles` may also set `emoji_placement: between_sentences`, `ending`, or `mixed`. A speaker with between-sentence placement may use a fitting palette emoji between two thoughts in a message. This preference does not require emoji use. Explicit or global `emoji_frequency: none` clears placement and palette. See `docs/PERSONA_INLINE_EMOJI_PRD.md` for the placement contract.

## Tables, graphs, and summaries

Leave `layout` omitted or set `layout: auto` to choose a template automatically. The existing planner suggests a registered layout and a short reason. Local intent checks ensure qualitative data and tabular requests use `data_table`, numeric inventories and overviews use `dashboard`, graph-led requests use `chart_report`, stories use `narrative`, and formal prose reports use `document`. Table-and-graph requests use a dashboard; data requests explicitly excluding graphs use a table. Mentions of data inside a story or police report do not by themselves make the output an analysis document. Unclear requests use the planner's registered choice, or a registered prose default when no choice is supplied. This adds no model call: it reuses the normal planner and retains stage-specific model/effort routing.

Set an explicit concrete layout to override automatic selection: `layout: data_table` for a table-first document, `layout: chart_report` for graphs followed by source tables, or `layout: dashboard` for summary cards, source tables, and graphs. Explicit prose and custom layouts remain supported; a planner attempt to change an explicit concrete layout fails validation. `auto` is a selection mode, not a template-catalog entry. If a clear data request has no compatible registered template, generation fails before writing content rather than substituting prose. Use explicit selection to resolve unusual mixed-format requests. Do not invent clinical quantities merely to fill a graph.

For every `generate --prompt` call, the intent agent first chooses and validates the generation category and workflow. For example, `.venv/bin/synthdoc generate --prompt "Create an invented inventory dataset with counts by code"` routes to PDF generation and chooses a dashboard without layout instructions. `.venv/bin/synthdoc generate --request app/examples/analysis.yaml` demonstrates explicit auto mode for a structured request. All three analysis templates use landscape pages, repeated table headers, wrapped cells, and the existing human-review gate.

`template_selection` in run/status and document/inspect records stores `requested_layout`, `selected_layout`, `source`, `reason`, and `planner_layout`. A `template_selected` event is saved once per planned run. The resolved request and plan reach generation and review, and every batch document receives the same selection. Restarts reuse the saved decision; ordinary revisions retain the parent's selected template and reason. Previously generated and accepted files are never rewritten or reclassified. Selection reasons remain in local records, not PDF provenance metadata.

The model supplies `Content.tables`, `Content.charts`, and `Content.metrics` as JSON, never HTML or SVG. Each table has a unique `table_id`, a title, 2-8 columns, and 1-200 rows. Columns have unique `key` values, a `label`, `kind: text|number`, and optional `unit`. Each row is an array in column order. Text cells contain at most 300 characters; numeric cells contain finite numbers with absolute values at most one trillion. Null means not recorded, never zero. Keep wide tables concise for legibility.

Chart specifications use `title`, `kind: bar|line|scatter`, `table_id`, `x_column`, and 1-4 numeric `y_columns`. They contain no independent plotted values. Chart source tables have at most 40 rows; larger datasets can remain table-only or use a separately supplied aggregate table. Bar and line categories must be distinct; numeric line x values must increase; scatter x must be numeric. Series on one graph must share units. The renderer draws local vector SVG with axes, units, a legend, and source-table identification. Numeric x values are scaled on line/scatter plots. Missing y values are omitted, with breaks in lines; categorical line x values preserve source-row order. Long tick/legend labels are shortened visually; full labels and every source row remain in the table. Graphs are descriptive; no statistical inference is calculated.

Summary specifications use `label`, `table_id`, `operation: count|sum|mean|min|max`, `column`, and `decimals` (0-4). `count` counts rows and requires an empty column; other operations require a numeric column and ignore nulls. Values and units are calculated locally from the same rows, with display rounding controlled by `decimals`. The model cannot supply a separate summary value. A dashboard requires a source table, a chart, and a summary; a chart report requires a source table and a chart. A table-first document only requires a source table. All layouts display any supplied tables, graphs, and summaries, plus brief paragraphs and optional label/value fields. Keep messages and financial line items empty in these layouts.

For analysis layouts, `target_words` counts the title, explanatory text, fields, table headings/cells, chart titles, and summary labels once. It is an approximate content-size target, not an instruction to pad prose. The normal tolerance still applies. Existing prose layouts retain their paragraph-only word count. PDF validation checks that the structured table content and calculated values are present, in addition to existing hash/provenance validation. The exact generated version remains pending until explicitly accepted; previously accepted PDFs are never rewritten.

Generation prompts are policy instructions, not a guarantee that all possible real-name coincidences can be detected automatically. Review the final data and presentation before acceptance.

Codex authentication uses its existing login (`codex login`); no credentials are copied into application YAML. Direct API providers use environment variables such as `OPENAI_API_KEY`. Do not put keys in YAML or source files. `.env` is ignored and is not loaded automatically. Typed configuration rejects inline credential fields, public snapshots redact matching environment secrets, and CLI errors must not print Pydantic input values or provider credentials. Never commit local SQLite databases or drafts.

Paths are relative to the working directory. The accepted directory may be renamed or placed elsewhere; it must not contain the data store or overlap drafts. `native_library_dir` is optional and supports local WeasyPrint shared libraries on macOS. Native dependencies are a local installation artifact, excluded from source control.

`output_dir: output` in the normal configuration exports exact accepted PDF bytes into the project's `output` folder as `<document_id>__<version>.pdf`. Export runs only after a recorded human acceptance. Completion or automated quality approval does not export a pending document. Drafts remain in `data_dir/drafts`; the archival accepted copy and its original decision path remain in `accepted_dir`. Version records and CLI inspection/status include `output_path` after publication. Existing unrelated files in `output` are preserved. Output paths cannot be symlinks, overlap drafts, or contain the data store.

Output export is atomic and refuses to overwrite different bytes. If export fails after acceptance has been recorded, the document stays accepted; resolve the output-path problem and repeat the same `accept` command to retry export without another decision. Repeating `accept` for a previously accepted version also exports it to the currently configured output folder while preserving the original accepted copy and decision. Setting `output_dir` to null disables this additional export for custom configurations; explicit offline fixtures leave it disabled. The category workflow's automated `approved` status does not invoke this human-acceptance export. Generated root-level PDFs in `output` are ignored by version control.

The normal Codex profile sets `visible_synthetic_marker: false`. In this mode the artifact uses in-world prose and has no origin banner, application reference footer, origin author/description or embedded provenance fields. PDF metadata is restricted to its document title, and unused metadata objects are removed. Provenance and hashes stay in SQLite under `provenance_location: internal`; exact-version acceptance still validates the saved PDF hash. Explicitly enabling the marker retains the older marked presentation and embedded provenance. Previously accepted files are never rewritten when this setting changes.

## Research paper manuscripts

`research_paper` is a registered concrete layout for `category: document` with `output_formats: [pdf]`. With omitted or `auto` layout, direct requests for a research paper, scholarly/academic paper, preprint or arXiv-style paper override incidental data/table wording. Explicit concrete layouts remain authoritative; mentioning a paper in quoted prose or negating the paper instruction does not select it. Prompt generation invokes the intent agent first. Structured `--request` input preserves explicit route/fields.

Save this **Request** YAML and pass its path to `.venv/bin/synthdoc generate --request PATH`:

```yaml
category: document
layout: research_paper
output_formats: [pdf]
prompt: Write a concise manuscript about topic grouping in an invented card archive.
topic: Retrieval effort in a card archive
target_words: 800
quantity: 1
```

Use `layout: auto` instead to let the planner/local rules select the format; in that case make the prompt explicit, for example “Write a research paper about topic grouping in an invented card archive.” `research_paper` does not accept PNG or screenshot categories.

The generated **Content** contract below is separate from Request YAML; it is the typed model response/internal content, not a `generate --request` payload:

```yaml
title: Topic grouping in a card archive
manuscript:
  authors:
    - name: Luma Vey
      affiliations: [Atrium Methods Institute]
  abstract: We compared two arrangements of an invented card collection and recorded inspected positions.
  keywords: [retrieval, topic grouping]
  sections:
    - heading: Methods
      paragraphs:
        - We used the same ordered queries under both arrangements.
    - heading: Results and limitations
      paragraphs:
        - Grouping reduced inspected positions for repeated topics in this collection. The small collection limits broader conclusions.
  references:
    - Navi Orrel. Ordered card collections. Cedar Methods Notes, 2024.
```

Title, authors with nonempty affiliations, abstract, sections with headings/paragraphs, and references are required and reject blank values. Keywords are optional; sections are flat and numbered in supplied order, with no typed subsection field. References retain their supplied order. Abstract, section paragraphs and references count toward `target_words`; author/affiliation labels, headings and keywords do not pad that target. Generation and quality review inspect the manuscript rather than relying on legacy `paragraphs`. Invent every author, institution, observation, result and cited work; never copy real sources or add actionable medical dosing.

The local WeasyPrint format uses compact serif text, grayscale styling, page numbers and complete ordered extraction validation. It provides neither arXiv submission/hosting nor TeX export, arXiv IDs, logos or submission stamps. No fabrication-origin labels or generation metadata appear in exported pages; title-only PDF metadata and internal hashes/records preserve the normal boundary. All manuscript CSS transforms, including translations/scales/rotations, are unsupported and fail before writing; use normal flow, margins and page-break rules.

The returned exact version stays `pending_human_review`. Open it, inspect it with `synthdoc inspect DOCUMENT_ID --version VERSION`, then explicitly use `accept DOCUMENT_ID --version VERSION`, `reject DOCUMENT_ID --version VERSION --feedback "Reason"`, or `revise DOCUMENT_ID --version VERSION --feedback "Change"`. Revisions require a new decision and preserve old accepted bytes. Acceptance alone publishes to configured `output_dir`; independent documents retain `<document_id>__<version>.pdf` naming, while connected packages use their package decision/folder workflow.

## Desktop screenshots

Desktop requests use `visual_parameters.surface: desktop_web` or `desktop_app`, independently of PDF `layout`. The complete supported platform matrix and typed content contracts are in [generation scope](../docs/generation-scope.md#desktop-surfaces). Email, webpage and forum default to `desktop_web`; `messaging/ai_chatbot` defaults to `desktop_app`. Other categories retain their existing surface defaults. Desktop defaults to 1440 × 900 and accepts 1280–4096 pixels wide and 800–4096 high. Use `light` or `dark`. Explicit dimensions and word targets remain authoritative. English desktop email, messaging, social, video and webpage requests use a concise 150-word default when omitted; English mobile messaging uses a 120-word default and a fixed selected phone profile; other mobile categories retain their earlier defaults. Non-English messaging defaults scale with the message count, from 60 to 150 word equivalents.

Messaging defaults to eight visible messages per artifact. Explicit counts and ranges are preserved. A selected count above 20 returns `confirmation_required`; review its exact count, then run `synthdoc confirm-count ID --fingerprint HASH` as a separate action. `count-status ID` and `cancel-count ID` inspect or cancel the plan. Confirmation permits generation but leaves the capture pending its ordinary accept/reject decision. Long phone conversations use multiple native-size captures; `capture_count` controls pages, not messages.

Run normal desktop requests from the project root with local Chromium and the installed Codex login:

```sh
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --request app/examples/desktop-email.yaml
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --request app/examples/desktop-messaging.yaml
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --request app/examples/desktop-social.yaml
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --request app/examples/desktop-video.yaml
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --request app/examples/desktop-webpage.yaml
.venv/bin/synthdoc orchestrate --plan-only --prompt "Create a desktop web Gmail screenshot with an invented short invitation email"
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --prompt "Create a desktop web Gmail screenshot with an invented short invitation email"
```

Prompted generation invokes the intent agent first; `--plan-only` shows its normalized route without generating content. Structured desktop YAML keeps its explicit route and reaches the category workflow directly. Both normal paths keep artifacts pending human review. Open every returned PNG/PDF/HTML deliverable and review that exact version, then use `accept-artifact JOB_ID ARTIFACT_ID` or `reject-artifact JOB_ID ARTIFACT_ID --feedback "Requested revision"`. An automated check is not human acceptance. Never manually publish a pending PDF to `output`.

The compatibility `generate-v2 --request app/examples/desktop-email.yaml` command also accepts desktop YAML, but non-HTML desktop output retains its earlier automated `approved` status and accepted-directory behavior. HTML-bearing requests always remain pending human review. Use the normal `generate` path when an explicit human gate is required. No command silently replaces failed Codex generation with reference fixtures.

Hotmail selects Outlook web and records `requested_alias: hotmail`; there is no retro Hotmail design. Messenger supports desktop web, not its discontinued desktop app. Unsupported category/platform/surface combinations, conflicting platform/artifact type, invalid themes and dimensions fail validation. Long requested text must fit the capture; nested scrolling, fixed covers and viewport clipping are checked. Oversized content is rejected, not hidden or truncated.

All chrome is inert local HTML/CSS. No service navigation, external images, scripts or live-page fetching occurs. Names/data are invented. New display email addresses and webpage hosts follow the plausible, inert address policy; historical `.example` versions retain their original bytes. Visible artifacts have no fabrication-origin banner or marker; every artifact retains provenance, hashes, canonical platform, surface, viewport, template ID and version in internal records. Template IDs use `surface__category__platform`; versions include shared CSS and parent templates.

Authored desktop templates are isolated by surface:

```sh
.venv/bin/synthdoc template-v2 --category email --platform gmail --surface desktop_web --brief "A local inbox and selected-message view with all requested text marked as required"
```

Desktop versions live at `category/platform/surface/version`; mobile catalog paths remain `category/platform/version`. Only a matching authored surface overrides a built-in view. These are locally drawn approximations: controls are noninteractive, Instagram is text-first, avatars use local glyphs, and no actual video/photo content is fetched. Reference fixtures are rendering evidence, not measurements of live model quality.

Final desktop references, hashes and contact sheets are in `output/desktop-surfaces/`. Verify their saved matrix and pinned template versions with `.venv/bin/python app/scripts/verify_desktop_references.py output/desktop-surfaces --historical-manifest-sha256 a7d52c7ed1a97c86d77ae2e96247737bdc4cb3004961af49ad723db63810449b`. The matrix contains 22 canonical designs at 1440 × 900 light and 1280 × 800 light/dark, plus a separate Hotmail alias proof. Run offline checks with `PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/python -m pytest -q`. Execution records and staged review standing are retained in `memory/desktop-surfaces/`.

## Activity density

Supported email inboxes, messaging/AI/Slack/Teams sidebars, forum/social threads and YouTube comments/live chat use deterministic per-artifact activity. `activity_level` accepts `auto`, `quiet`, `active`, or `busy`; omission means `auto`, which selects active/busy only. Saved plans are reused on repairs and revisions unless the activity settings explicitly change. Counts depend on route, viewport, job, seed and artifact index. Noninteractive PDFs, articles and landing pages do not acquire activity.

Typical base targets are quiet 2–4, active 5–7, and busy 8–10. Email inbox neighbors are capped at eight; Quora/Yahoo Answers use 2–3, 5–6 and 7–8. Boundary-width desktops reduce the upper default bound where feasible; mobile threads and livestream chat have their own larger bounds. Mobile messaging has no adjacent sidebar rows. These are planning bounds, not a promise that arbitrarily long text fits. Explicit counts supersede them and are never silently reduced to fit.

```sh
.venv/bin/synthdoc generate --prompt "Create a desktop Gmail inbox with quiet activity; show 6 inbox rows."
.venv/bin/synthdoc generate --prompt "Create a Slack desktop screenshot with busy activity; show 6 adjacent conversations."
.venv/bin/synthdoc generate --prompt "Create a desktop Reddit screenshot with 5 comments and 2 replies."
.venv/bin/synthdoc generate --prompt "Create a desktop Reddit screenshot with 5 comments, including 2 replies."
```

Both Reddit prompts mean five total thread entries, of which two are replies. Counts are per artifact. An inbox-row target counts neighboring rows in addition to the selected email. An adjacent-conversation target counts neighbors in addition to the selected chat; it does not add active participants or messages. Prompt interpretation runs first, and contradictory explicit prompt/structured counts fail rather than silently replacing one another.

Save this complete structured request as `activity-request.yaml`, then run `.venv/bin/synthdoc generate --request activity-request.yaml`:

```yaml
category: social_media
platform: reddit
prompt: Create an invented reading-room discussion.
quantity: 1
output_formats: [png]
activity_level: busy
activity_counts:
  thread_entries: {minimum: 5, maximum: 5}
  replies: {minimum: 2, maximum: 2}
visual_parameters:
  surface: desktop_web
  width: 1440
  height: 900
  theme: light
```

`activity_counts` also accepts `inbox_rows` for email and `adjacent_conversations` for messaging, each with integer `minimum`/`maximum` bounds. Use only keys applicable to the route; replies are a subset of `thread_entries`. Exact bounds select that count; ranges select one reproducible count. A thread's explicit `message_count` governs its total when supplied. Selected messaging still defaults to eight visible messages and uses its existing above-20 confirmation; ambient activity never triggers that gate. `quantity` counts artifacts and `capture_count` counts ordered phone pages per artifact.

Desktop defaults to 1440 × 900, with 1280 × 800 boundary support. All planned rows, source text, attribution, times and reply hierarchy must remain readable; unusually long explicit content fails fit validation rather than being hidden or shrunk. Busy Q&A defaults use seven entries at 1280 width and seven/eight at 1440; an explicit eight-entry 1280 request may fail. Supported mobile threads paginate within native phone dimensions and safe areas, retaining complete text across the set. An incompatible explicit page count or capture limit fails clearly.

Inspect every returned capture before accepting that exact version. Generation and count confirmation leave it `pending_human_review`; only a separate human decision can accept/publish it. Revisions preserve earlier accepted bytes and need a fresh decision. Plans, hashes and provenance are internal records, never screenshot captions or fabrication labels. Controls remain inert and renderers block remote resources.

## AI chatbot conversations

`app/examples/ai-chatbot.yaml` is a normal configured-generation request, not an offline fixture. `category: messaging`, `platform: ai_chatbot` selects the dedicated generic `desktop_app` PNG renderer. Mobile, desktop web, PDF and mixed output formats are rejected. Omitted surface/output format use desktop app/PNG. Default viewport is 1440 × 900; existing desktop size limits and light/dark themes apply.

```yaml
category: messaging
platform: ai_chatbot
prompt: Create a conversation about organizing an invented reading room.
assistant_persona:
  display_name: Orin
  voice_guidance: Patient, concise explanations that answer the user's question.
output_formats: [png]
visual_parameters:
  surface: desktop_app
  theme: light
```

The persona is optional: defaults are `display_name: Assistant` and `voice_guidance: Clear, helpful responses.` Name length is 1–80 characters and guidance 1–500; blank values, unknown keys and reserved user labels `You`/`User` reject. Put assistant voice settings in this field rather than conflicting `speaker_styles`/`speaker_profiles` overrides. If supplied, `participants` must be exactly `{minimum: 2, maximum: 2}`. There is one user and one assistant identity even for a single-message request.

Eight total visible messages are selected by default. Exact positive counts and explicit ranges use the existing deterministic count/confirmation machinery, independently for each artifact in `quantity`. Messages start with `You` and alternate with the persona label. Local review enforces the selected count, sender IDs, order and labels; model review checks relevance and persona voice even when the global review sample rate is zero. A selected count above 20 returns `confirmation_required` before scenario/persona/content/render work; use the returned ID and fingerprint with `confirm-count` to resume, or `cancel-count` to stop. Confirmation does not guarantee that the text fits the desktop canvas: overlong required content fails explicitly, without truncation or phone pagination.

Run `PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --request app/examples/ai-chatbot.yaml`, or `generate --prompt` with an explicit AI-chatbot request and assistant name/style. Prompts invoke intent first. Generation remains pending exact-version human review; acceptance/publication is a separate decision. The window, sidebar and composer are inert local HTML/CSS, with no remote service, active send operation or browser address. Invented content is required; PNGs contain no origin labels or generation metadata, while internal records retain provenance and hashes.

## Workplace chat apps

Use `category: messaging`, `visual_parameters.surface: desktop_app`, and `platform: slack`, `discord`, or `microsoft_teams`. The `teams` alias selects Microsoft Teams and records `requested_alias: teams`; it has identical pixels and template version for identical content. Structured Slack/Teams requests must explicitly select `desktop_app`. Mobile and desktop web Slack/Teams are rejected before generation. Discord retains its existing mobile, desktop web, and desktop app routes.

The six operator examples pair a direct conversation with a channel request: `desktop-slack.yaml` / `desktop-slack-channel.yaml`, `desktop-teams.yaml` / `desktop-teams-channel.yaml`, and `desktop-discord.yaml` / `desktop-discord-channel.yaml`. Each requests six concise messages between two invented people. Channel examples set 1280 × 800; direct examples use the 1440 × 900 default. Both themes are supported. A Workspace or Team field supplies an invented navigation name; a Channel field supplies the header. Without a channel the header uses the participants, never the topic.

```sh
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --request app/examples/desktop-slack-channel.yaml
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --request app/examples/desktop-teams.yaml
.venv/bin/synthdoc orchestrate --plan-only --prompt "Create a Discord desktop app screenshot with six concise messages between two invented people in the reading-room channel"
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --prompt "Create a Slack desktop app screenshot with six concise messages between two invented people arranging an archive visit"
```

Prompted generation invokes intent first; normal `generate` keeps the result pending an explicit human decision. The compatibility `generate-v2` behavior described above is unchanged. Controls are inert local HTML/CSS with system glyphs, not live-service windows. Slack uses workspace navigation with Channels/Direct messages; Teams uses Favorites, Chats, and Teams and channels; Discord retains server/channel navigation. Requested senders, complete timestamps, messages, title, paragraphs and fields remain visible. Oversized content fails capture validation instead of being clipped or silently scrolled. Ordinary screenshots omit origin labels; local records retain provenance, canonical route, alias, viewport, template version and hashes. No real conversation or remote asset is fetched.

`output/workplace-chat-apps/` contains 18 offline references covering three apps, DM/channel context, 1440 × 900 light and 1280 × 800 light/dark, plus a Teams alias proof and three contact sheets. Run `.venv/bin/python app/scripts/verify_workplace_references.py output/workplace-chat-apps --historical-manifest-sha256 a5ccbd22eb3da0d76926320f9958aed3254a37e3e450eb9a0942f41243388390` to validate coverage, IDs, pinned versions, dimensions, hashes and alias equivalence. The earlier 22-design desktop release remains separately verifiable with `verify_desktop_references.py`. References demonstrate local rendering, not live model quality. Execution and staged review records are in `memory/workplace-chat-apps/`.

## Forum operator examples

Use `synthdoc generate --prompt` for intent-first routing or `--request` with `app/examples/forum-generic.yaml`, `forum-quora.yaml`, `forum-yahoo-answers.yaml`, `forum-yahoo-news.yaml`, or `forum-phone.yaml`. These files request live configured Codex generation; they do not substitute offline fixture content. Normal forum requests default desktop web, while the phone example explicitly selects a native iPhone generic forum. Bare Yahoo is ambiguous and named mobile combinations reject.

The Yahoo Answers example supplies a historical capture instant. Without one, the local historical default is April 19, 2021 noon UTC; posts must precede April20 Eastern and captures May4 Eastern. Yahoo News is an article/comments page with an invented source, not the discontinued Q&A product. Keep `artifact_type` for discussion/reply intent and `platform` for visual design. All addresses/controls are inert, visible origin labels are prohibited, and the exact output remains pending human review. See `docs/generation-scope.md#forum-pages` for content contracts, limits and release evidence.

## Connected package review and publication

Use `package_connected: true` and `quantity >= 2` for one ordered package. Examples: `app/examples/connected-pdf.yaml`, `connected-forum.yaml`, and `connected-phone.yaml`. `generate --prompt` interprets explicit connected-output instructions before route selection; structured `--request` fields retain precedence. Quantity alone and quoted body text do not select a package. Packages contain the members of one request/run or artifact job; they do not merge arbitrary jobs or categories.

`package-status PACKAGE_ID` returns ordered slots/members, source paths and hashes, `preview_paths`, `fingerprint`, `package_version`, validation errors and publication status. Read every preview before `accept-package PACKAGE_ID --fingerprint HASH --human-approved`. MCP exposes the same operations as `inspect_package` and `accept_package`, with explicit `human_approved: true` and the exact fingerprint. Automated quality review never supplies this human decision. Direct `accept`/`accept-artifact` on package members is blocked.

Approval revalidates the full selection, PDF/phone contents, file ownership and hashes before a single durable decision. The private accepted archive is under `accepted_dir/packages/PKG_<id>__vNNNN/`; the visible folder is under the generation configuration's `output_dir/PKG_<id>__vNNNN/`. Each phone member gets a subfolder with all ordered native pages and any requested mockups. Only deliverables appear in the visible folder; capture manifests and publication mappings remain internal. Existing single-file outputs retain their flat acceptance behavior. HTML-bearing sets and native phone sets use atomic version directories.

A revision rotates the selected member and package fingerprint, requires fresh human review, and preserves old approved snapshots/folders. A rejection blocks the current package. Incomplete or stale selections cannot be approved. Publication stages privately and exposes a complete folder atomically. After an interrupted copy/rename, retry the same acceptance command and fingerprint; `publication_pending` remains true until recovery succeeds, without adding another decision. Do not rename roots or edit staging files to force recovery: changed output configuration, directory identity, symlinks, traversal, collisions and unexpected files fail closed. Status inspection validates an existing publication; it does not approve or publish it. No live service, email send or external asset fetch occurs during local rendering.


## Standalone HTML export

Use normal `generate --prompt` or `generate --request`. HTML is explicit; mentioning HTML in quoted body text or declining HTML does not select it. Prompt intent runs before route selection. Registered template-backed routes accept `output_formats: [html]`; PNG/HTML and PDF/HTML combinations are valid only when that exact template supports both. Preserve the requested list order. Normal document/research-paper and typed record routes remain PDF-only, AI-chatbot desktop supports PNG/HTML, and native phones support PNG plus optional HTML (no phone PDF).

Executable requests: `app/examples/html-desktop.yaml` (HTML then PNG), `app/examples/html-pdf-view.yaml` (PDF then HTML), and `app/examples/html-phone.yaml` (HTML first with PNG appended automatically). For HTML-only desktop Gmail, set `category: email`, `platform: gmail`, `visual_parameters.surface: desktop_web`, and `output_formats: [html]`. Use `orchestrate --plan-only --prompt "Export a desktop Reddit post to HTML."` to inspect intent without generating.

Standalone files contain UTF-8, inline CSS and escaped reviewed text. CSP denies scripts, network connections, navigation/form actions and external assets. Approved phone avatar PNG bytes may be embedded; temporary avatar storage is cleaned before exposure. Content, time, activity and language rules still apply. Local Chromium checks complete reachable text and visible glyph paint; invisible, clipped, unsafe or missing content fails rather than yielding a valid draft. No service is fetched or message sent, and provenance/decisions are not embedded in the deliverable.

Paths are relative to configured roots:

| State | Desktop HTML-bearing set | Native phone PNG/HTML set |
| --- | --- | --- |
| Pending | `data_dir/generated/JOB_ID/ARTIFACT_ID.<format>` | `data_dir/generated/JOB_ID/ARTIFACT_ID.capture-set/` |
| Accepted, independent | `accepted_dir/<category>/JOB_ID_ARTIFACT_ID/` | `accepted_dir/<category>/JOB_ID_ARTIFACT_ID/` |
| Accepted, connected | `output_dir/PKG_<id>__vNNNN/` ordered files | Same package folder; member subfolder contains pages and `conversation.html` |

The phone companion is `ARTIFACT_ID.html` in its internal capture set. It keeps fixed native logical frame dimensions and scrolls the full conversation, while PNG captures retain their raster size, page count and coverage. The internal manifest records HTML and PNG hashes together; it is excluded from the visible package folder. Requesting HTML never permits partial phone acceptance.

Generation stays `pending_human_review`, including compatibility callers. Inspect all sibling outputs and the saved version IDs/hashes before `accept-artifact JOB_ID ARTIFACT_ID`; MCP `inspect_artifact` checks them. Reject with `reject-artifact ... --feedback ...`, or create a new pending ID with `revise-artifact ... --feedback ...`. Do not edit a reviewed HTML file in place: byte or record tampering blocks approval. Acceptance exposes the complete validated set atomically and retains the original draft bytes. Direct independent acceptance archives the complete set in the accepted directory and, when `output_dir` is configured, publishes a neutral ordered folder `output_dir/JOB_ID_ARTIFACT_ID/`. It does not create a connected package.

For `package_connected: true`, inspect `package-status PACKAGE_ID`, review all ordered members, and approve only that fingerprint with `accept-package PACKAGE_ID --fingerprint HASH --human-approved`. Direct member acceptance is blocked. A revision rotates the pending selection/fingerprint without mutating previous approved snapshots. Retry the same exact decision after interruption; durable journals recover without silently approving a different version. If avatar cleanup completes after an unfinished companion render, the result is quarantined and needs a new revision. Existing accepted artifacts are never rewritten.


### Dedicated HTML Builder and Eval

Every new HTML-bearing request, including direct artifact and dataset callers, enters `HtmlWorkflow`. Natural-language commands run Intent first; structured route/options/order remain authoritative. No conversation scenario, persona, turn-planning or conversation-review graph node generates these files. Existing saved legacy HTML remains inspectable and decidable without regenerating it.

For webpage/article, `html_options.design_reference` accepts `broadcast`, `network`, `world`, `journal`, or `neutral` (default). `purpose`, `content_constraints` and `visual_priorities` preserve the brief. These are generic news page compositions; publishers, authors, addresses and reporting in the output are invented. `app/examples/news-html.yaml` is an executable HTML-first mixed-format request. A prompt equivalent is:

```sh
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc orchestrate --plan-only --prompt "Create a desktop news article about an invented reading room using a world news layout. Export HTML and PNG."
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --request app/examples/news-html.yaml
```

Builder returns a typed draft, not arbitrary markup. Trusted templates produce the source, and a separate structured Eval reads it with local Chromium geometry/style/text observations and retained screenshots. News is checked at the requested viewport and a narrow responsive viewport. Safety, exact-text and visibility failures cannot be overridden by a model pass. Findings drive at most `limits.attempts` complete Builder attempts; unresolved or malformed results quarantine. HTML-only views may scroll; a desktop PNG that would hide required content in a fixed pane fails the complete mixed bundle. Choose HTML-only, shorter content, or native phone pagination for longer threads.

Internal graph sources and attempt evidence live under `data_dir/html_jobs/`; human-review records and deliverables are projected under `data_dir/generated/JOB_ID/`. The private graph record is sealed durably before review eligibility. Read every returned sibling, then use:

```sh
.venv/bin/synthdoc inspect-html JOB_ID ART_000001
.venv/bin/synthdoc accept-artifact JOB_ID ART_000001
.venv/bin/synthdoc reject-artifact JOB_ID ART_000001 --feedback "Shorten the opening."
.venv/bin/synthdoc revise-artifact JOB_ID ART_000001 --feedback "Shorten the opening." --title "Evening reading hours"
.venv/bin/synthdoc resume-html JOB_ID
```

Choose one decision for the displayed exact version. A revision gets a new ID and pending state; prior bytes/decisions remain unchanged. HTML revisions support feedback and an optional explicit title, not conversation-specific speaker-profile overrides. Retry the identical revision command to recover its reserved version after interruption. Retry exact acceptance to recover an interrupted archive/publication; do not edit journals, rename roots, or replace reviewed files. Tampered source, Eval evidence, manifest, decision or package state prevents publication.

Messaging count selection happens before any HTML Builder/Eval/render work, including all members of a batch or dataset and revisions. A selected count above 20 returns `confirmation_required` with saved per-member counts and a fingerprint. Run the returned `confirm-count ID --fingerprint HASH`, `cancel-count ID`, or `count-status ID` command. Confirmation resumes the same saved request/count plan after restart and still leaves generated artifacts pending human review; it never publishes or accepts them. Native HTML companions remain bound to all PNG pages in the exact capture manifest. Connected HTML quantities use the same ordered package status/fingerprint and atomic package publication commands described above.

The applicable HTML suite and real-browser release evidence are recorded under `memory/news_html_pipeline/`. Earlier unrelated PNG-only full-suite failures and the known production DB health limitation remain separately documented; a green applicable HTML suite is not a global-suite claim.
