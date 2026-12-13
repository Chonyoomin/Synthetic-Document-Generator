# Persona creator

Date: 2026-12-01. Requested and authorized by the user in this chat.

Provide a CLI persona creator integrated with the existing intent agent and generator. Use existing supported texting traits, invented names and data, and the configured Codex backend through LangChain. No document export is part of persona creation.

## Requirements

- PC-101: Offer randomized, custom form, and natural-language description creation modes. Randomized mode samples supported trait ranges; custom mode accepts an invented name and supported personality/texting values; description mode interprets prose into an editable profile. Preserve explicit custom choices over inferred choices. Reject conflicting or invalid values.
- PC-104: Support multiple randomized personas in one request/session. Preserve an explicit positive count within the configured batch limit, preview the complete batch, allow individual edits/regeneration, and save the batch only after explicit approval. Avoid duplicate randomized profiles.
- PC-102: Produce a validated complete texting profile and model-generated sample messages. Bound model context, output, attempts and total token spending; report model failure without substituting fixture content.
- PC-103: Preview the name, traits and samples, with Save, Edit, Regenerate and Cancel. Only explicit Save persists a reusable persona. EOF and interruption cancel safely. Editing invalidates the old preview. Store internal provenance, profile hash and the saving decision.
- PC-201: The existing intent agent recognizes requests to create a persona and returns a persona-creation route before document planning/generation. Ordinary document requests mentioning personas remain document requests. Plan-only does not prompt or save; structured document requests keep their existing route.
- PC-202: Expose CLI creation, library listing and inspection. Noninteractive creation returns instructions to use an interactive terminal without hanging or saving. Existing generate --prompt and orchestrate requests invoke the creator for persona intent.
- PC-203: Allow saved personas to be selected by ID and speaker role for later generation, using existing speaker profile controls. Preserve explicit request overrides and reject unknown persona IDs and repeated role assignments.
- PC-301: Verify creation, validation, persistence decisions, intent dispatch, reuse and document-route regression offline. Document commands, storage and limitations.

## Ordered implementation stages

1. PC1 — Creator and persistence: PC-101, PC-102, PC-103, PC-104.
2. PC2 — Intent and CLI integration: PC-201, PC-202, PC-203.
3. PC3 — Regression verification and usage documentation: PC-301.

Each requirement belongs to exactly one stage. Intake selects stages in this order from documented standing. Each stage follows Coder → Reviewer → Documenter before Intake advances; failed review returns through Documenter to Coder, with at most three attempts per stage and unresolved issues retained. Existing LangGraph development workflow infrastructure remains separate from generated application code.

## CLI interaction

Choose a mode → enter an invented name → choose traits or describe the persona → generate a profile and sample preview → Save / Edit / Regenerate / Cancel. Use numbered choices and text input, not graphical sliders. Trait frequency ranges use the existing none/rare/occasional vocabulary; swearing also supports mild. A saved name is a library display name; generation keeps its own invented participant identities.
