# Image generation in phone artifacts

Status: implemented with the Codex CLI image tool, 2026-12-08. This revision replaces the initial API provider.

## Product objective

When a user requests profile pictures or a product image in a phone screenshot, the natural-language intent agent identifies that need and the pipeline generates the image before rendering the final artifact.

## Scope

Version-2 mobile PNG captures are the initial target. Profile pictures use the existing avatar placements. A product image appears once in the post body of a social, blog, forum, or video-platform capture. Structured requests may set the same fields directly. Existing requests without image intent retain their current rendering. HTML, desktop, PDF, and multiple distinct product images are future scope.

## Requirements

### IMG-001 — Intent and request contract

The intent agent extracts explicit profile-picture and product-image requests. It sets `image_generation: true` for those requests, enables `visual_parameters.profile_pictures` for profile pictures, and passes a concise `product_image` description for a requested product. The request contract accepts these fields only for version-2 mobile PNG captures; a product image requires a supported post category. Unsupported combinations fail before content generation. An omitted image request does not trigger image generation.

### IMG-002 — Image provider and trusted assets

For `image_generation: true`, call the installed Codex CLI's built-in image generation tool using the application's existing Codex login. No API key is required for this path. Do not fall back to locally drawn avatars after a CLI failure. Accept only a fresh PNG beneath Codex's generated-image directory, read and delete that temporary file, normalize and validate its bytes, then use the existing trusted asset capability and temporary lease. Keep raw image data out of persisted records; retain the Codex model, asset role, dimensions, and SHA-256 hash internally.

### IMG-003 — Placement and review

Show generated profile images in established avatar positions and the requested product image in the post body. Preserve native phone capture dimensions, pagination, image source validation, cleanup, and human review. A failed image call or cleanup blocks review and acceptance.

## Stages

1. `IMG-S1` — Contract and intent: IMG-001.
2. `IMG-S2` — Provider and asset path: IMG-002.
3. `IMG-S3` — Placement and verification: IMG-003.

## Verification

Use offline fake CLI responses to test intent, routing, product and avatar placement, rejected paths, internal hashes, and cleanup. Verify the CLI with a live call under the installed ChatGPT login when the runtime permits it.
