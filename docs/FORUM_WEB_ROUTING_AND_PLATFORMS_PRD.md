# Forum web routing and platform presentation PRD

Status: completed and independently reviewed on 2026-12-01. R-1301–R-1306 passed; FW1–FW5 are documented with no unresolved issues. [Final project standing](../memory/forum_web_routing/project_state.json). This PRD adds a default desktop webpage-style presentation for **new** `category: forum` posts and three selectable platform designs. Saved artifacts, exact-version decisions, accepted bytes, and historical rendering contracts remain unchanged.

## Objective and scope

A normal forum-post request should produce a desktop browser screenshot of a forum page. A phone capture is selected only when the user explicitly requests a mobile/phone view. Add distinct desktop webpages for Quora question-and-answer pages, a **historical** Yahoo Answers question-and-answer page, and **current** Yahoo News article comments. “Yahoo” alone does not identify which of the two Yahoo products is intended; the intent route must use explicit Answers versus News context or ask for clarification. Do not present Yahoo Answers as a live service or contact it.

Keep `category: forum` as the request category. For new requests, use `visual_parameters.surface: desktop_web` and a generic forum-thread design when no named platform is supplied. `platform` selects `generic_forum`, `quora`, `yahoo_answers`, or `yahoo_news_comments`; an omitted platform resolves to `generic_forum`. Existing `artifact_type` values (`discussion_thread`, `reply`) describe content intent and must not be mistaken for platform IDs. Preserve their current meaning and legacy request compatibility. Named platform designs in this PRD are desktop webpages. A new explicit mobile generic-forum request uses the existing version-2 phone route; an unsupported named-platform/mobile combination fails clearly rather than silently changing surface or showing a generic phone layout as the named product. Do not infer mobile from PNG output alone.

Every visible format produced under this PRD must be free of fabrication-origin cues, including visible `example`, fake, synthetic, sample, fixture, or test labels used as provenance. Keep provenance, test metadata, generated-content hashes, and policy decisions in internal application records only. Legitimate in-world use of a word such as “sample” retains the standing content policy; this rule targets origin cues and never permits them in page chrome, browser address, footer, or generated text.

Quora's official [question and answer policies](https://help.quora.com/hc/en-us/articles/9456583756180-Question-and-Answer-Policies) distinguish questions from answers and require answers to respond to the question. Yahoo's official [News comments help](https://sg.help.yahoo.com/kb/news/post-delete-reactions-yahoo-sln8447.html) describes comments/reactions on news articles, stories, videos, and blogs, with replies and editing/deletion actions. These source facts guide semantic structure, not live-service integration or copied content. Yahoo Answers was discontinued in 2021, as [Yahoo's coverage of its closure](https://tech.yahoo.com/general/articles/yahoo-answers-shutting-down-16-233623017.html) reported; the user requested its format alongside Yahoo News comments. Use a period-appropriate local design and internally recorded historical mode, with no live posting implication.

## Requirements

### R-1301 — Default forum route and explicit mobile precedence

New `category: forum` prompt and structured requests default to `desktop_web`, PNG, and the generic webpage-style forum-thread design when surface and platform are omitted. The intent agent runs first for natural language and preserves explicit desktop/mobile, selected platform, and `artifact_type` statements. A structured `--request` retains its explicit route and fields; an explicit `visual_parameters.surface: mobile` (or explicit phone profile/version request) selects a supported version-2 phone capture, not the desktop default. An explicit desktop request cannot be changed to mobile by legacy defaults. Reject contradictory surface/profile/platform combinations before model generation. Saved legacy forum artifacts continue through their saved routes.

**Acceptance:** “Generate a forum post” selects a generic desktop forum page; “make it an iPhone forum screenshot” selects the native phone route; an explicit structured mobile request stays mobile. A generic PNG instruction alone does not select phone. `artifact_type: reply` is not interpreted as a platform. Unknown or conflicting routes fail before generation; historical versions and decisions remain unchanged.

### R-1302 — Quora webpage design

Add a distinct local `platform: quora` desktop-web template with a recognizable question, answer, author/credential, response, and discussion hierarchy. The generated question and answers use invented people, handles, text, timestamps, and engagement data; answers address the visible question. Use local text/avatar treatment and inert controls. Preserve every required question, answer, reply, identity, and timestamp in the captured page without clipping. Do not import real Quora questions, answers, credentials, profile images, or account data.

**Acceptance:** A Quora request renders a Q&A webpage with question and answer structures visibly different from a generic discussion thread and from the two Yahoo designs. The selected platform, browser address, page heading, answer authors, and stored metadata agree; no visible origin cue or remote request occurs.

### R-1303 — Historical Yahoo Answers webpage design

Add a distinct local `platform: yahoo_answers` desktop-web Q&A template using a historical interface style rather than a current posting surface. Show an invented question, answer(s), author handles, and period-consistent timestamps/content. Do not suggest that Yahoo Answers accepts new posts today, display a current live composer, or navigate to its discontinued service. Record the historical presentation mode internally, not as a fabrication-origin label on the screenshot.

**Acceptance:** Yahoo Answers is visibly a historical Q&A page, separate from Quora and Yahoo News comments. Its time/context does not imply a live 2026 service or current posting action; all visible people, question text, answers, and interactions are invented and complete. The displayed address is inert and matches the historical page identity, with no visible origin cue.

### R-1304 — Current Yahoo News comments webpage design

Add a distinct local `platform: yahoo_news_comments` desktop-web template where invented comments and replies sit under an invented news article/story context. The page shows an article headline/source context and a comments/reactions region rather than a question-and-answer page. Present a current-style comments surface without copying an actual Yahoo article, comment, user, quotation, statistic, or image. Keep comment/reply order, author identities, timestamps, and visible counts coherent.

**Acceptance:** “Yahoo News comments” renders an article with comments/replies and cannot be mistaken for Yahoo Answers. Browser address, Yahoo News page context, headline, comments, and internal route metadata agree; controls are inert and rendering makes no network request or visible origin cue.

### R-1305 — Shared content, identity, and inert address continuity

Use a typed forum-page content/presentation contract for new desktop forum views so the selected page's site/platform, title or headline, thread or article context, authors, replies, handles, timestamps, and browser address are validated together. Reuse existing canonical invented identity/handle and timestamp policies. Generic forum hosts use an invented plausible common-suffix site; named platform browser chrome may use only the selected platform's recognizable host as inert interface text, with an invented context/title-derived path. Establish platform-specific address validation in the shared contract, with full named-platform rendering completed under R-1302–R-1304. Validate address metadata in its typed field; reject unrelated host/path, unsafe URL syntax, external links/assets, model-authored HTML, and visible `example` or fabrication-origin labels. Keep displayed addresses escaped, nonclickable, and never fetched. Connected artifacts and revisions preserve identity/site continuity while making new versions; legacy `.example` or mobile captures stay readable and byte-identical.

**Acceptance:** The generic desktop forum route renders complete matching page/host/path metadata, invented handle identities, reply targets, and natural dates. The shared typed contract rejects cross-platform host/path metadata before rendering, including Quora with a Yahoo host or Yahoo News with an Answers question path. Prompted and structured explicit site/address inputs follow the same validation and precedence, with no model reassignment of saved identities. Provenance and test metadata remain internal. Legacy bytes and decisions do not change. Full named-route render acceptance belongs to R-1302–R-1304; all-four continuity is verified under R-1306.

### R-1306 — Regression, visual review, and final standing

Add offline route/intent/contract/content/address/template/revision/legacy tests and render visual references for generic forum, Quora, historical Yahoo Answers, and current Yahoo News comments at desktop dimensions, plus one explicitly requested native phone forum capture. Check distinct page hierarchies, visible completeness, invented data, address/content agreement, local-only rendering, no origin cues, current versus historical date/context, and exact-version pending human review. Run the full suite and relevant desktop/phone reference verifiers on final source; compare accepted and historical hashes. Reviewer cites evidence for R-1301–R-1306 and Documenter records standing and issues. Declare completion only after all stages pass with no unresolved issues.

**Acceptance:** Prompt and structured route examples pass, and all four desktop routes have matching page/host/path metadata, invented handle identities, reply targets, and natural dates. All required reference images are inspected and contain no visible fabrication-origin cue while provenance and test metadata remain internal. Tests/verifiers pass with logged commands and exit codes, no outbound network traffic or acceptance occurs during generation, and historical accepted bytes and decisions remain unchanged. New references remain unaccepted fixtures.

## Route examples and limits

| New request | Canonical route |
| --- | --- |
| `category: forum`, no surface/platform | `desktop_web / generic_forum` |
| “Quora question and answers” | `desktop_web / quora` |
| “Yahoo Answers thread” | `desktop_web / yahoo_answers`, historical mode |
| “Yahoo News article comments” | `desktop_web / yahoo_news_comments` |
| “forum post as an iPhone screenshot” | `mobile / generic_forum`, version-2 phone profile |
| “Yahoo forum” with no Answers or News context | clarification required |

Platform chrome is a local approximation. Recognizable named-platform hosts are inert labels only; invented paths are not claimed to exist on any live service. Local generation cannot prove a plausible invented handle or host is globally unclaimed. These limits and synthetic provenance belong in internal records, never in ordinary rendered screenshots.
