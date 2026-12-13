# iOS 26 iMessage implementation standing

Date: 2026-12-10

## Stage I26-S1 — Template and native capture

Status: passed review and documented.

- I26-001: `app/synthdoc/templates/phone.html` and `phone.css` apply the updated design to iMessage renders. The existing `iphone_island` profile produces 393 × 852 logical pixels at 3×, with status UI, safe areas, home indicator, and no exterior bezel. The capture manifest records a new template hash. Original `ART_000001` PNGs still match their recorded hashes.
- I26-002: The template supplies floating back and video controls, a centered contact image and name pill, rounded message bubbles, and a resting composer. `app/tests/test_phone_pages.py` checks the header and composer. Visual inspection of both `ART_000004` captures found the revised layout and intact conversation chronology.

## Stage I26-S2 — Revision and review

Status: passed review and documented.

- I26-003: `app/synthdoc/__main__.py` exposes `revise-artifact --generated-profile-picture`, and `app/synthdoc/new_workflow.py` enables image generation for a version 2 mobile revision. `app/synthdoc/avatar_images.py` accepts larger trusted CLI PNGs before normalizing them to bounded local assets. The Codex CLI image tool generated the header portrait for `ART_000004`, with model and image hash saved in its manifest. Its record links to `ART_000001`, has identical conversation content, and remains `pending_human_review`.

## Verification

- `PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/pytest -q app/tests/test_phone_pages.py app/tests/test_phone_contract.py app/tests/test_image_generation.py app/tests/test_cli.py`: 153 passed.
- Real CLI revision: `ART_000004`, two 1179 × 2556 PNG pages, content review passed, no network requests during capture, generated avatar cleanup complete. Both new PNGs and the original PNGs match their manifest hashes.
- Earlier `ART_000002` and `ART_000003` attempts remain quarantined with recorded failures; neither replaced the pending original or final revision.

Cleanup update, 2026-12-10: At the user's request, the unapproved `ART_000001` and `ART_000004` capture PNGs were deleted. Their JSON records, capture manifests, image hashes, and pending review history remain. The deleted version cannot be accepted or published without generating a new capture and obtaining a new human decision. No implementation requirements remain unresolved.
