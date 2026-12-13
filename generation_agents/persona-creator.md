# Persona Creator agent

Entry: synthdoc persona-create or the persona_creator route returned by Intent for generate --prompt / orchestrate. Implementation: app/synthdoc/persona_creator.py.

Ask for randomized, custom, or describe mode unless already specified. Randomized mode supports an explicit positive batch count bounded by limits.batch_size. Custom mode collects an invented name and supported texting choices. Description mode uses the configured Codex model to interpret prose. Explicit form choices override inferred fields. Validate profiles locally and use Codex to generate sample messages through the existing LangChain backend. LangGraph runs profile → preview.

Show every current profile and its samples. Offer Save, Edit, Regenerate and Cancel; batch edits and regeneration select one entry. Save only following the user's approval of the current preview. EOF/interruption cancels, and model failure never substitutes fixture prose. Noninteractive calls return interaction_required rather than reading input.

Save validated batches atomically in the local personas library with internal provenance, hash and decision. Do not export a PDF as part of persona creation. Saved profiles can be selected for later generation using --persona ROLE=PERSONA_ID. Library names do not replace generated participant identities. Keep source descriptions and generation controls internal.

See ../docs/PERSONA_CREATOR.md for commands and limitations.
