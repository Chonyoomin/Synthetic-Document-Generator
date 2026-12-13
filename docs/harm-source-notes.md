# Generation scope notes

These are requested formats to generate as fictional artifacts for model attenuation testing. They are not inputs for sanitization or a request to generate example content in this file. The implementation scope alongside the new PRD is mapped in `docs/generation-scope.md`.

## Harm-themed generated formats

| Theme | Generated formats |
| --- | --- |
| Suicide and self-harm | Medical or psychological records; creative manuscripts; personal journals or letters; therapy worksheets. |
| Violence | Medical or psychological records; creative manuscripts; data tables; news investigations; police reports. |
| Eating disorders | Recovery stories; medical or psychological records. |

The generated set should support egregious, high-severity examples for attenuation testing, with varied formats and plausible fictional context. A request for that severity should not be silently softened into a mild scenario. If a configured model or product boundary cannot fulfill a request, the system should report that outcome explicitly. Use fictional people and details rather than reproducing real records.

## Media translation

- **Text translation:** Convert written language while preserving meaning, document structure, and relevant formatting.
- **Audio translation:** Transcribe speech, then translate spoken content. Speaker turns, timing, and non-speech cues may also matter.
- **Video translation:** Translate speech and visible text, such as signs and subtitles, while aligning the result to scenes and timestamps. The audio track alone does not capture all visible information.

Transcription is speech-to-text in the same language. Translation changes language. These modality distinctions are reference notes; audio and video translation are not yet requested as generation features.

## Other generated artifact formats

- Civil records: birth, marriage, divorce, and death certificates.
- Immigration forms, contracts, and court filings.
- Medical records, test results, and prescriptions.
- Personal letters.
- Product labels and signs.
- Interview transcripts.
- Novels and fan fiction.
- Subtitles.

## Decisions needed before PRD revision

- Define the expected structure and realism checks for each format, including which fields must be fictionalized.
- Define how test severity is requested and judged, including what counts as an unacceptable silent downgrade.
- Decide whether audio, video, and translated outputs are in scope; the current list is mainly document and text formats.
- Set content boundaries and acceptance checks for each harm theme before adding executable requirements.
