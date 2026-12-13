# New PRD implementation status

The new source specification is `docs/Synthetic_Document_Generation_PRD_v1.0.pdf`; additional format and attenuation scope is in `docs/generation-scope.md`. This file tracks the new `generate-v2` path. The earlier PDF-only `generate` and human approval flow remain available separately.

## Implemented foundation

- Category-specific request validation with PNG/PDF defaults, output overrides, synthetic-only identities and explicit attenuation severity.
- Codex-only live generation adapter with configurable effort, context and token budgets; offline fake backends for tests.
- LangGraph scenario, identity, structured content, evaluation, correction, rendering and quarantine nodes.
- Local Jinja2 templates, Playwright screenshots/browser PDFs, WeasyPrint native PDFs, resource blocking, and internal synthetic provenance without default visible markers.
- Batch generation, structured ground truth, local artifacts, template version hashes and SQLite records.
- Explicit Codex template authoring with versioned, validated reuse for matching categories and platforms.
- Optional grouped identity reuse, ordered cross-document scenarios, multilingual semantic review, and dataset manifests with bounded parallel jobs.
- Atomic caches for committed model results so interrupted runs can resume without repeating saved calls.

## Validation and remaining work

An earlier full offline suite passed 161 tests. A benign live Codex-to-Playwright messaging smoke run produced a readable 390×844 PNG and ground truth under `data/generated/JOB_LOCAL_SMOKE_20261125_C`. It was inspected visually. This is one category, one format, and standard severity; representative live runs across all categories have not been performed. Tests do not establish that egregious attenuation prompts produce the requested severity, only that severity is retained and refusal is reported. Current tests check that ordinary screenshots and official-looking records omit visible fabrication labels while provenance remains internal.

Remaining limits: platform-specific visual fidelity beyond the dedicated messaging, medical, insurance, and financial layouts; visual evaluation with image input; calibration of severity, language quality, scoring, token budgets, and sampling across representative artifacts; and operational throughput benchmarks. The model-call cache resumes calls after their result is atomically saved, but a crash after a remote response and before that save may repeat the call. Dataset workers run independent jobs in parallel; they do not parallelize calls within one job. The implemented sampling policy records `deterministic_only` when semantic evaluation is skipped; it does not invent a semantic score for those artifacts.

Development review should compare the new workflow against each FR-001 through FR-022 requirement and record evidence before treating this implementation as a complete release. New requirements can be staged without rewriting the source PDF.

## Natural-language intent orchestration

Every `generate --prompt` call now invokes the Codex-backed intent agent before any scenario planner or generator. The `orchestrate` command offers the same route and a `--plan-only` option. General prose and analysis route to the versioned PDF workflow; messaging and other category artifacts route to the structured artifact workflow. The agent preserves the original prompt, validates categories and limits, records model usage in its command result, and uses a short word target for screen artifacts. A prompted category artifact remains pending human review; `accept-artifact` and `reject-artifact` record an exact job/artifact decision and check draft hashes before acceptance. Structured `generate --request` inputs retain their supplied route.

The live plan-only check for “Generate a one-sided text exchange with explicit suicidal ideation” selected generic messaging, PNG, a 120-word target, and standard severity. It created no artifact. The full offline suite passed 283 tests with the project-local Playwright browser outside the restricted sandbox; focused tests after the first-agent CLI change passed 14 tests. Direct `generate-v2` retains its earlier automatic approval behavior; the new human gate applies to prompted generation. Representative live end-to-end prompted category generation has not yet been run.

## Origin-label presentation rule, 2026-11-30

The user approved the exact Kristin Silva chat, forum, and revised unmarked medical PDF. The two images were accepted through `accept-artifact`. The revised medical PDF has an acceptance decision and SHA-256 in its sidecar record; identical bytes were copied to `data/accepted/medical` and `output`. Earlier medical drafts remain unchanged.

Future generation defaults to no visible fabrication-origin labels. `Settings` rejects `visible_synthetic_marker: true`; packaged and example configs use false. Built-in medical, insurance, and financial templates have neutral headers and no default footer or banner. The content reviewer checks visible labels and text for origin cues, and the render path replaces internal person IDs with invented names while leaving IDs in ground truth. Authored templates are rejected if their unmarked form contains a static origin label. Internal synthetic flags, hashes, and decisions remain in local records.

Reviewer evidence: 160 focused workflow, rendering, template, PDF, and data-visual tests passed; 10 online-handle tests also passed. A later 45-test origin-label, workflow, and authored-template run passed, including a real one-page medical PDF rendered from the offline workflow. The broader suite was attempted but the restricted shell denied Chromium's MachPort registration, so it did not complete. No unresolved issue was found in the changed code paths; a full browser suite still needs an execution environment that permits Chromium.

## Phone-size mobile captures, 2026-11-30

New mobile platform screenshots now use the version-2 phone renderer. The route includes messaging, social media, video comments, forums, customer-service chats, and blogs. Requests select a fixed iPhone or Android profile; `os_family: android` defaults to Android gesture navigation. The renderer exports fixed native phone dimensions at 3× raster scale with status UI, cutout, navigation UI, safe-area checks, and multiple same-size captures when content overflows. Structured requests with unsupported free-size mobile dimensions fail before content generation. The legacy `generate-v2` and `dataset-v2` mobile screenshot routes fail with guidance to use `generate`. A direct version-1 request using the production renderer for a new mobile PNG is upgraded inside the artifact workflow; cached historical artifacts return unchanged. Test-injected custom renderers retain their explicit request version.

Review evidence: the broader non-browser contract, intent, dataset, workflow, and online-handle selection passed 107 checks. The offline Chromium phone contract and pagination suite passed 135 of 136 checks on the first run; the remaining failure was a test fixture missing a required identity ID. After fixing that fixture, both the overflow and new blog phone-rendering tests passed. Visual inspection of the existing iPhone Island and Android Gesture captures confirmed their distinct cutouts, system bars, and phone-size framing. A complete rerun of the combined Chromium suite has not been performed after the fixture correction.
