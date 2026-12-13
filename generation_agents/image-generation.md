# Image generation provider

The Intent agent identifies requested profile pictures, product images, or a dating profile portrait. Structured requests keep their explicit `image_generation` field. Contract validation rejects unsupported routes before generation.

For supported phone artifacts, `app/synthdoc/image_generation.py` calls the signed-in Codex CLI image tool once in an isolated temporary directory. `avatar_stage.py` normalizes the returned PNG, binds it to the intended placement, and records dimensions and a SHA-256 hash in internal artifact data. `phone_rendering.py` renders the asset into the capture and removes its temporary lease. A failed image call fails the artifact; it does not substitute an unrelated illustration.

The image tool creates visual assets. It does not replace the Planner, Content Generator, or Quality Reviewer. The final phone capture remains pending until a human reviews and decides on that exact version. Current scope and evidence are in `docs/IMAGE_GENERATION_PRD.md` and `docs/IMAGE_GENERATION_IMPLEMENTATION_STATUS.md`.
