# iOS 26 iMessage capture design

Status: implemented and verified, 2026-12-10.

## Objective

Make new iMessage generations resemble a native iOS 26 Messages conversation screenshot, using the user's attached visual reference and Apple's published iOS 26 design. Keep the screenshot itself free of an exterior device bezel.

## Reference

- User-provided iOS 26 Messages image in the current chat supplies the conversation composition: floating back and video controls, centered contact picture and name pill, rounded blue and gray bubbles, and a floating input control.
- Apple describes the translucent Liquid Glass system design and shows Messages in its [iOS 26 announcement](https://www.apple.com/newsroom/2025/06/apple-elevates-the-iphone-experience-with-ios-26/).
- The keyboard and text-selection controls in the attached image represent an active editing state; ordinary generated conversations use the resting composer.

## Requirements

### I26-001 — Native capture and versioned template

Use the existing fixed iPhone profile, status UI, safe areas, home indicator, native raster dimensions, pagination, and exact-version human review. Do not add an exterior phone frame. Apply the new design to new iMessage renders only; preserve historical capture bytes.

### I26-002 — iOS 26 conversation chrome

Use translucent floating back and video controls, a centered contact image and name pill, updated blue and gray bubble geometry, and a floating resting composer. Preserve visible message text and chronology. Use locally drawn UI and trusted local images only; no fetched Apple assets or real account photos.

### I26-003 — Generated profile picture revision

A pending iMessage artifact may be revised with a generated contact picture. The revision retains its source relationship and creates a new exact version. The Codex CLI image tool supplies the picture through the existing trusted temporary asset path. Keep the prior version unchanged and the new one pending review.

## Stages

1. `I26-S1` — Template and native capture: I26-001, I26-002.
2. `I26-S2` — Revision and review: I26-003.

## Verification

Run offline template and request checks, real Chromium phone capture tests, and inspect a newly generated iMessage capture with a generated contact picture. Confirm output bytes and review status without accepting it.
