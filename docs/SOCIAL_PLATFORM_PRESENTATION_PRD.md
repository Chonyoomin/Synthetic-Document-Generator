# Social platform presentation PRD

## Goal and scope

Give the existing synthetic document generator recognizable, locally rendered screenshots for all supported non-messaging social platforms: Reddit, Instagram, X, YouTube comments, and YouTube livestream chat. A request's selected platform controls the layout, not just a label above generic content. These are mobile portrait screenshots, with a 390 × 900 reference viewport and light or dark theme where supported. Keep the existing messaging, PDF, approval, review, quarantine, and authored-template workflows working.

Use invented participants, handles, community or channel names, post text, and engagement data. Ordinary screenshots must contain no text that identifies them as fabricated, fake, synthetic, or a sample. The local ground truth retains provenance. Render HTML, CSS, and icons entirely from local source without navigation, scripts, remote assets, or profile photos. Treat the interfaces as recognizable approximations; product UI changes over time.

## User stories

- As an operator, I can request a Reddit post, Instagram post, X post, YouTube comment thread, or livestream chat and receive a screenshot whose structure matches the chosen surface.
- As a reviewer, I can inspect structured source and see which post, author, comments, replies, and engagement values appear in the image.
- As an operator, I can specify a platform through `platform` or `artifact_type` without silently getting a different design or a generic screen.

## Requirement register

## R-501
Resolve `social_media` requests to exactly one of `reddit`, `instagram`, `x`, and `video_platform` requests to exactly one of `youtube_comments`, `livestream_chat`. Accept a valid platform in either `platform` or `artifact_type`; reject invalid or conflicting values. Carry the canonical choice through built-in template selection, authored-template lookup, rendering, and artifact template metadata. Preserve the existing category aliases and unrelated renderers. A legacy request without either choice may use the generic category template.

Acceptance: all five explicit choices select their own built-in `template_id`; artifact-type-only requests select the same template as platform requests; a mismatch or unknown value fails validation before generation; an authored template for a matching category/platform still takes precedence.

## R-502
Add bounded structured presentation data for social/video content: context or community/channel label, post author and handle, post timestamp, nonnegative engagement counts, and comment/reply relationships. Reuse the existing message text, sender, and timestamp fields. A reply may refer only to an earlier message; reject an invalid parent or negative count. Existing Content payloads remain valid and render using deterministic defaults from available content and generated identities. Guide content generation to fill relevant fields for the requested surface without inventing provenance language or forcing topic text into the app header.

Acceptance: structured data validates and survives ground-truth serialization; valid replies render nested under their parent; older content with title, paragraphs, messages, and fields still renders; displayed names/handles use the invented identity data or explicit structured values rather than internal `PERSON_...` identifiers.

## R-503
Implement three distinct local mobile layouts. Reddit shows community/author context, a post title/body, voting and comment actions, then an indented reply thread. Instagram shows an account header, a text-first post/caption, engagement row, and comments without a fabricated photo. X shows author/handle/time, a compact post body, engagement actions, and replies in a continuous thread. Use platform-specific colors, spacing, hierarchy, and controls. Put post subject text in the post area where appropriate, not as a generic screen heading or chat title.

Acceptance: side-by-side 390 × 900 renders are visibly different; all requested post text and visible comments fit without clipping; the viewport has no horizontal or vertical overflow; text is escaped; ordinary screenshots show no fabrication cue.

## R-504
Implement two distinct YouTube surfaces. `youtube_comments` shows video/channel context, comment count and sort control, comment authors/times, like/dislike/reply controls, and indented replies. `livestream_chat` shows stream/channel context, a Top chat or Live chat mode, dense chronological handle/time/message rows, and a chat composer. Neither uses the social post layout or a topic title as the app header.

Acceptance: both 390 × 900 screenshots are visually distinct from each other and the social layouts; every intended visible message fits; content is escaped, local-only, and free of fabrication cues.

## R-505
Add offline tests for platform resolution, conflicts, reply/count validation, template IDs and hashes, authored override behavior, escaping, provenance behavior, and legacy fallback. Render all five reference cases in local Chromium at 390 × 900, inspect the images, and record execution evidence and project standing through Intake → Coder → Reviewer → Documenter. Update the generation-scope documentation with the new platform-specific behavior and known approximation limits. Do not add code comments or docstrings.

Acceptance: tests pass; the five reference PNGs exist and pass viewport/overflow checks; Reviewer cites source and execution evidence for every requirement; Documenter records the final passing state and any residual limitations.
