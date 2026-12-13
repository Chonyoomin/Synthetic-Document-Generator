# Slack, Discord, and Microsoft Teams desktop app formats PRD

## Goal

Extend the local screenshot generator with recognizable Slack and Microsoft Teams desktop application conversations, and make the existing Discord desktop application format an explicit, verified member of the same operator workflow. These are inert local HTML/CSS approximations rendered by Playwright. Preserve all current mobile, desktop web, email, webpage, PDF, authored-template, review, and provenance behavior. Ordinary screenshots contain no fabrication-origin label; internal ground truth retains provenance. Use invented people and organization names.

Official interface references: [Slack sidebar](https://slack.com/help/articles/212596808-Adjust-your-sidebar-preferences), [Slack conversation windows](https://slack.com/help/articles/4403608802963-Open-separate-windows-in-Slack), [Teams combined chat and channels](https://support.microsoft.com/en-us/teams/teams-channels/explore-the-new-chat-and-channels-experience-in-microsoft-teams), and [Discord desktop threads](https://support.discord.com/hc/en-us/articles/4403205878423-Threads-FAQ). Layouts are approximations, so controls are visible but noninteractive and no service is contacted.

## Supported routes

| Category | Surface | Platform | Layout |
| --- | --- | --- | --- |
| `messaging` | `desktop_app` | `slack` | Workspace navigation, channels/DMs, selected conversation, message composer |
| `messaging` | `desktop_app` | `discord` | Server rail, channel/DM list, selected conversation, message composer |
| `messaging` | `desktop_app` | `microsoft_teams` | App rail, combined chat/channels navigation, selected conversation, message composer |

`teams` is an input alias for `microsoft_teams` on `desktop_app`; the canonical platform and requested alias are preserved separately in internal metadata. Slack and Microsoft Teams desktop web/mobile routes are outside this change. Keep all previously supported messaging routes unchanged.

## Data and capture rules

- Use the existing `Content.messages`, `identity`, `identities`, title, paragraphs, and fields. Headers display a participant or explicit Channel field, never the topic title. An optional Workspace or Team field may supply the invented navigation name; otherwise use a stable invented default. Do not invent more active participants. Adjacent conversation rows may be deterministic context.
- Preserve every requested sender, message, timestamp, title, paragraph, and field in the screenshot. Mark required text for clipping/overlay checks. A message that cannot fit at the selected viewport fails capture validation; no hiding, ellipsis, or inner scrolling may silently omit it.
- Desktop defaults remain 1440 × 900, with 1280 × 800 minimum and light/dark themes. Built-in IDs are distinct per canonical platform. Shared CSS and parent-template changes affect versions. Authored templates override only the matching platform/surface.

## Requirement register

## R-701
Add `slack` and `microsoft_teams` to the desktop-app messaging contract, with `teams` as a canonicalizing alias. Keep Discord's existing desktop-app route and all other routes stable. Validate unsupported surface/platform combinations and conflicting platform/artifact type before model calls. Propagate canonical platform, requested alias, surface, viewport, template ID/version, and provenance through rendering and ground truth. Update intent guidance and operator examples so a natural-language request for any of the three apps selects the desktop-app route.

Acceptance: each canonical route and the Teams alias parse and render; alias metadata round-trips; Slack/Teams desktop web or mobile requests fail; existing Discord desktop web/mobile behavior remains unchanged; existing templates and output formats remain stable.

## R-702
Implement distinct Slack and Microsoft Teams desktop app templates and validate the Discord app layout. Slack shows a workspace switcher/navigation rail, channel and DM sections, selected conversation, and chronological messages. Teams shows an app rail plus the current combined chat/channels organization, selected conversation, and chronological messages. Discord keeps its server and channel/DM composition. Each app frame is visually recognizable, uses only local assets/system glyphs, has a participant/channel header, and preserves all requested content. Light and dark palettes must keep requested text readable.

Acceptance: all three app screenshots differ in meaningful navigation/composition; six-message fixtures at 1440 × 900 and 1280 × 800 fit with full timestamps and no clipping; explicit oversized text is rejected; no remote request, script, or visible fabrication-origin cue appears. A channel example and a direct-message example both retain header semantics.

## R-703
Add offline routing, alias, serialization, template-version, browser clipping/network, and visual contrast tests. Save representative local PNGs for all three apps at 1440 × 900 light and 1280 × 800 light/dark, plus a contact sheet and SHA-256 manifest under `output/workplace-chat-apps/`. Visually inspect individual boundary captures and the sheet. Update `docs/generation-scope.md`, `app/CONFIGURATION.md`, and operator YAML examples. Run the full existing test suite and record evidence through Intake → Coder → Reviewer → Documenter. Add no code comments or docstrings.

Acceptance: all tests pass; reference dimensions, current template versions, IDs, hashes, and alias equivalence verify; Reviewer passes all requirements with source/runtime evidence; Documenter records completion with no unresolved issues and notes local approximation limits.
