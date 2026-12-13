# Image generation implementation standing

Date: 2026-12-08. Source PRD: `docs/IMAGE_GENERATION_PRD.md`. Intake assigned IMG-001 to IMG-S1, IMG-002 to IMG-S2, and IMG-003 to IMG-S3 exactly once. Each stage was reviewed after implementation; no stage was advanced on a failed review. This is the project standing for this amendment.

## IMG-S1 — Intent and contract

Review: passed. `app/synthdoc/intent_agent.py` adds image fields to the first intent call and activates image generation when profile pictures or a product image are selected. `app/synthdoc/contracts.py` rejects unsupported routes before content generation. `app/tests/test_image_generation.py` checks intent and invalid routes. The agent uses the prompt to distinguish a requested image from a product mentioned in prose; that semantic choice is not guaranteed by the offline fake backend.

## IMG-S2 — Provider and assets

Review: passed. `app/synthdoc/image_generation.py` launches an isolated Codex CLI worker with the built-in image tool enabled and other tools disabled. It accepts only a fresh PNG under Codex's generated-image directory and removes that temporary file after reading it. `app/synthdoc/phone_rendering.py` selects this path only when `image_generation` is true, with no local fallback on failure. `app/synthdoc/avatar_stage.py` normalizes larger CLI images, binds product or identity placements to trusted data URIs, records dimensions and SHA-256 hashes, and cleans the temporary lease. Fake-CLI tests cover command shape, missing executable, rejected path, trusted resource checks, and 1536 × 1024 normalization. A live call through the new provider succeeded using the existing ChatGPT login without an API key: it returned a 1,964,118-byte PNG, normalized it to 256 × 234, and recorded its SHA-256 digest internally. This checks provider access and byte handling; it does not establish full artifact quality.

## IMG-S3 — Placement and review

Review: passed. `app/synthdoc/templates/phone.html` and `phone.css` place the product image in a phone post; profile pictures use existing avatar positions. The artifact workflow passes image intent to the renderer and retains the existing pending human review decision. A real Chromium test with fake image bytes produced a native 1179 × 2556 capture, product placement metadata, and completed cleanup. The final phone rendering suite passed 61 tests after the browser was run with its local executable outside the restricted sandbox. The focused non-browser image, avatar, and intent suite passed 51 tests. No generated draft was accepted or published by this amendment.

## Next steps

Run one normal pending phone capture for human review to verify visual quality through the full pipeline. Extend the PRD before adding desktop, PDF, HTML, or multiple product images.
