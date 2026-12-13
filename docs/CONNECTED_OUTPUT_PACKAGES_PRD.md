# Connected output packages PRD

Status: complete — CP1–CP4 implemented, reviewed and documented; R-1401–R-1404 pass. See [final project standing](../memory/connected_output_packages/project_state.json) and [completion record](../memory/connected_output_packages/CP4-documenter-closure.md) for verification and retained historical integrity limits.

## Objective

When one generation request creates multiple connected documents or captures, present them as one reviewable package. Publish their exact approved files together under one folder in the configured `output` directory. A generated or partially reviewed package remains in drafts. Keep existing single-document approval and flat output behavior, and preserve historical accepted files and decisions without rewriting them.

This applies to the normal versioned PDF workflow and to category artifact batches (PDFs, desktop images, and native phone capture sets) created by the same request. A count alone does not imply that documents are connected. A natural-language request must explicitly ask for related, connected, continuing, or shared-scenario outputs; a structured request uses `package_connected: true`. The intent agent runs before this choice for prompts. For new connected batches, `quantity` must exceed one. Independent batches and `quantity: 1` keep their existing behavior. A `scenario_group` across separate generation jobs does not silently merge them into one package; this PRD packages members generated together in a single run/job.

## R-1401 — Connected package selection and exact membership

Add a typed request field for the explicit connected-package choice and a durable package ID for each selected run/job. Prompt intent must set this choice only for an output relationship directive, not quoted body text or a topic that mentions connected documents. Structured fields take precedence. Preserve the batch order, member document ID/version or artifact ID, selected source files, format, SHA-256, and generation status in an internal package record. A mobile capture set is one member with all native pages and its capture manifest. Keep package metadata and provenance out of rendered content and export filenames. Do not assemble a package from unrelated jobs, incomplete generation, duplicate members, unsafe paths, or a mere quantity request.

**Acceptance:** A two-document connected prompt and equivalent structured request produce the same package route and ordered membership; an unrelated two-document batch does not. Package status lists every exact member, file hash, and review state. All members remain pending human review after generation. Connected generation retains its shared scenario/identity and ordered continuity without changing explicit request fields.

## R-1402 — Exact package review and approval gate

Expose `package-status` and `accept-package` in the CLI, with corresponding inspect/accept MCP capabilities. Status returns a fingerprint computed from the package ID, ordered exact member IDs/versions, file names, formats, hashes, and capture-manifest hashes. `accept-package` requires that reviewed fingerprint and explicit human approval of that exact package. Before any acceptance or output write, revalidate every pending member against its saved record and current bytes, including PDF validity and phone capture coverage. Reject an incomplete, rejected, changed, or mismatched package. Direct per-member acceptance of a new package member must point to the package gate and must not publish a flat output. Rejection of a member blocks package approval until it is revised or the package is explicitly abandoned.

**Acceptance:** A package cannot publish before approval or when any member/hash changed. Approval of a fingerprint for an earlier member selection fails. A single explicit package approval records the decision for each exact member and the package; retrying the same approval is idempotent and never adds a second human decision. A revised pending member replaces that member in a new review fingerprint while preserving prior version bytes and decisions. A revision after a published package creates a new pending package version and leaves the approved folder immutable.

## R-1403 — Atomic, faithful folder publication

After package approval, copy the exact approved bytes into a staging directory under `output`, verify them, and atomically expose one final folder named for the package ID and package version. Name members in their original order with neutral, collision-safe filenames; a phone member has a subfolder containing its complete native capture set. The visible folder contains only the deliverables needed to use the package, not provenance, hashes, QA labels, or a synthetic manifest. Save membership, hashes, accepted archive paths, output paths, and package decision in internal records. Protect against symlinks, path traversal, collisions, missing members, partial writes, concurrent retries, and output-folder changes. An interrupted acceptance or export must recover without exposing a partial final folder or changing accepted source bytes.

**Acceptance:** The final folder appears only after all members validate and the exact approval is recorded; all exported file hashes equal the reviewed hashes. A failed copy/rename leaves no partial final folder and can be retried safely. A preexisting different folder is never overwritten. Single outputs continue using their existing flat paths. Existing accepted/output versions stay byte-identical.

## R-1404 — Operator experience and final verification

Return package ID, status, ordered preview paths, member hashes, fingerprint, and final output folder where applicable from normal CLI and MCP flows. Document connected selection, review, revision, approval, and folder behavior in the README/operator guide. Add offline tests for PDF batches, mixed artifact formats, phone capture sets, prompt/structured routing, revisions, failures, collision/concurrency/recovery, and legacy single/independent behavior. Execute the full applicable suite and inspect an actual locally rendered connected package before approval; use isolated storage and never accept or publish a production artifact during verification. Compare historical accepted/output bytes and decisions before and after. Reviewer cites source and execution evidence for R-1401–R-1404; Documenter closes the PRD only after all stages pass with no unresolved issues.

**Acceptance:** The package remains pending after generation, has a complete exact-version preview, and appears as one folder only after a human approval in isolated tests. The full suite and relevant reference verifiers pass on stable source. No visible origin cue appears in package deliverables, while internal provenance remains complete. Historical files and decisions remain unchanged.

## Routing examples

| Request | Result |
| --- | --- |
| “Create three connected records from one invented case” | One pending three-member package |
| `quantity: 3`, `package_connected: true` | One pending three-member package |
| `quantity: 3` with no connection instruction | Existing independent batch behavior |
| Connected phone screenshot batch | One pending package; each member retains all native pages |
| `accept-package <package_id> --fingerprint <reviewed value>` after explicit approval | One approved versioned folder under `output` |

The package folder is a local collection of invented artifacts. It makes no claim that a displayed platform, browser address, person, organization, or source is live. Those limits and synthetic provenance remain in internal records rather than visible deliverables.
