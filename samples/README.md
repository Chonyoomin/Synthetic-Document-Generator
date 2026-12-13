# Samples

These files show the generator's internal data shapes with invented illustrative values only. They are not outputs from a live model run and are not human-approved PDFs or images.

- `sample_personas.json` contains two locally assigned version-4 persona profiles and their assignment settings. Profile IDs are internal sender references.
- `sample_output_data.json` contains schema-validated `Content` examples for a prose PDF, a chat image, and a generic forum screenshot. The chat and forum sender IDs refer to the sample personas. Actual runs render this structure into pending drafts.

Use `app/examples/*.yaml` for runnable sample input requests, including the new named forum formats. Use `synthdoc generate` to produce drafts; every resulting PDF or image needs its own human review and exact-version decision.

The output sample also contains invented `research_paper_content` with the typed manuscript fields. The persona sample illustrates optional between-sentence emoji placement without requiring an emoji in every message. Connected package selection is illustrated by the runnable YAML files in `app/examples/connected-*.yaml`; package status and fingerprint are runtime records and are deliberately not fabricated here.
