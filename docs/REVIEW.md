# PRD v1.1 implementation review

Review date: November 25, 2026. Source: `output/pdf/synthetic_document_system_prd.pdf`, with extracted requirements in `docs/PRD.md`.

The table records cumulative requirement review across the five Intake stages. Each requirement is assigned once. Final regression execution covered the resulting source across all stages. The same Codex session supplied Coder, Reviewer and Documenter role outputs through the local operator bridge; these are not independent external model reviews.

| Requirement | Stage | Source evidence | Executed verification | Result |
| --- | --- | --- | --- | --- |
| FR-01 | S5 | `app/synthdoc/__main__.py`: CLI commands and structured results; `pyproject.toml`: installed entry point | `app/tests/test_cli.py`; installed CLI invocation from Codex desktop, recorded in `memory/evidence/desktop-cli-smoke.json` | Pass |
| FR-02 | S2 | `contracts.Request`, `contracts.RequestUpdates`, `config.load_request`, `Engine.process`: typed requests and normalization preserving explicit fields | Contract validation, duplicate YAML fields, natural-language quantity/length/layout extraction, explicit-field protection | Pass |
| FR-03 | S3 | `contracts.Plan`, `Content`, `QualityReport`; `Engine.process`: explicit LangGraph nodes | Structured output, criterion coverage, request preservation and stage sequencing tests | Pass |
| FR-04 | S3 | `routing.Router.call`, `LangChainBackend.invoke`: stage/complexity/history/budget routing and supported effort parameters | Normal/escalated routes, retry escalation, unsupported capability rejection and adapter contract tests | Pass |
| FR-05 | S3 | `Router.call`, `Router.record_usage`, `Store.charge`: bounded context, output, retry and token allowances with review reserve | Budget and context exhaustion, reported/unknown usage, malformed output, provider outage and retry-limit tests | Pass |
| FR-06 | S3 | `Engine.submit`, `prepare_versions`, `process`: request-driven content, identities and batches | Multiple themes, layouts, lengths, batch outcomes, normalized Faker locale/seed | Pass |
| FR-07 | S3 | `Engine.process`: review findings feed revisions and every regenerated draft is reviewed | Revision escalation and persistent attempt limit; failure findings retained on resume | Pass |
| FR-08 | S4 | `pdf.render_pdf`, `pdf.validate_pdf`, `templates`: Jinja2/HTML/CSS/WeasyPrint output and validation | Real PDF rendering, escaped HTML, local asset restrictions and multi-page content checks; visual inspection of 1-, 6- and 3-page fixtures | Pass |
| FR-09 | S4 | `Decisions.accept`, `reject`, `revise`: explicit, exact-version decisions | Pending status after generation, unfinished/tampered file rejection, revision lineage and rejection | Pass |
| FR-10 | S4 | `Decisions.accept`, `Store.commit_decision`: staged atomic publication and transactional decision | Repeat acceptance, crash after publish before commit, exact-byte destination hash and accepted-version preservation | Pass |
| FR-11 | S1 | `storage.Store`; `synthetic_agents.workflow.persist`: runtime SQLite records and durable development standing | Database reopen, interrupted version setup, cached calls, saved stage counts, unresolved findings and documentation recovery | Pass |
| FR-12 | S2 | `config.public_data`, typed configuration, CLI validation handling, `.gitignore`, setup docs | Inline key rejection, quoted/backslash secret redaction and CLI validation without input values | Pass |
| FR-13 | S1 | `src/synthetic_agents/workflow.py`: strict Intake/Coder/Reviewer/Documenter graph | Exact stage coverage, invalid plans, stage-order gates, failure routing, per-stage limits, documentation failures and resume tests | Pass |
| FR-14 | S5 | `tests/test_workflow.py`, `app/tests`, `scripts/verify.py` | Final recorded suite: 86 passed, 17 upstream deprecation warnings; no paid model calls | Pass |

## Execution evidence

- `memory/evidence/S1-tests.txt` through `S5-tests.txt` record actual commands and output. The final full suite passed 86 tests in 4.11 seconds.
- `memory/evidence/desktop-cli-smoke.json` records installed CLI execution from this Codex desktop session, a valid pending PDF, zero reported provider tokens and an empty demo accepted folder.
- `memory/evidence/package-check.json` records a successful wheel build containing all four template assets and the development workflow. `pip check` reported no broken requirements.
- `memory/evidence/source-policy.json` records AST/token validation of 24 Python files with no comments or docstrings. `final-source-sha256.json` records the reviewed Python files and authoritative PRD hash.
- `scripts/pdf_qa.py` produced short narrative, multi-page narrative and general-document fixtures. Rendered page previews were visually inspected for margins, readable typography, page breaks and clipping. Those are deterministic fixtures, not evidence of live model quality.

## Original implementation history and limitations

S2 initially failed FR-02 because a path check restricted the accepted folder's name. Documenter recorded the issue, Coder fixed it, and re-review passed with a regression test. An initial S1 evidence-file handoff failed; its error and consumed attempt remain in history. Neither event was erased by restarting the workflow.

Final integration checks also verified that natural-language planning can change implicit quantity/length/layout settings and that normalized Faker settings apply before fictional identities are created. Explicit YAML fields cannot be changed by Planner. Final regression tests cover these fixes.

At the original implementation review, live provider calls had not been executed. The Codex-default amendment below adds a live smoke check. Sensitive-content detail boundaries and downstream training quality still require operator evaluation. Pricing is optional and cost values are estimates. The default word-count check uses whitespace-separated words; other language conventions and PDF fonts need suitable configuration. Retention currently preserves local records and drafts because automatic deletion policy remains undecided in the PRD.

The demo PDF is pending human review. No fixture in the user-facing demo folder was accepted automatically. Test-suite acceptance decisions operated on temporary test artifacts only.

Stage completion and final product standing are authoritative only after the LangGraph Documenter node saves `memory/project_state.json` and the corresponding history record.

## Codex default amendment review

Scope: `docs/CODEX_DEFAULT_PRD.md`, supplied from the user's request to default normal PDF generation to Codex while retaining explicit human acceptance.

| Requirement | Stage | Source evidence | Verification | Result |
| --- | --- | --- | --- | --- |
| R-101 | C1 | `codex_backend.CodexBackend`, `strict_schema`, `reported_usage`; `routing.ModelBackend` and `Router.record_usage` | Offline tests exercise strict schemas, argument-array/stdin execution, temporary read-only workers, model/effort flags, usage, missing CLI/auth errors, timeouts, malformed output and explicit API routing. C1 recorded 96 passing tests. | Pass |
| R-102 | C2 | Packaged `synthdoc/codex.yaml`, CLI default path, unchanged exact-version decision flow, updated `AGENTS.md` and setup docs | Normal CLI integration selects Codex for planning/writing/review; failures do not produce fixtures. Explicit demo/provider configurations remain supported. Acceptance tests verify files stay pending until explicit acceptance. | Pass |
| R-103 | C2 | `app/tests/test_codex_backend.py`, default CLI tests, persisted live call and PDF records | Final suite recorded in `memory/evidence/C2-tests.txt`: 115 passed with 17 upstream deprecation warnings. Live generation used three Codex CLI calls and produced a validated, visually inspected 107-word PDF pending human review. The accepted folder and decision event list remained empty. | Pass |

`memory/evidence/codex-live-smoke.json` records the live command, artifact hash, model/effort routes, reported usage and pending status. Actual routes were `gpt-6-luna` / low for planning and `gpt-6-sol` / medium for writing and review. Reported input plus output usage totaled 35,670 tokens; no monetary cost estimate is claimed. There was no separate direct-provider API invocation by the application; authenticated Codex CLI calls generated and reviewed the content.

Codex CLI does not expose a verified hard output-token cap in this integration. Output allowance is prompt guidance and a post-response byte guard; metadata records `output_limit_enforced: false`. Native overhead can exceed pre-call estimates. Actual usage is accounted after each call and unknown usage retains its reserved allowance.

`memory/evidence/codex-package-check.json` confirms the built wheel includes the Codex backend and default YAML. `codex-source-check.json` records the source-policy check. The existing project test suite includes concurrent category-workflow additions; the reported final count is the complete suite executed at this review, while this amendment changes the normal `generate` PDF path.

Official references used to check CLI behavior: [Codex non-interactive mode](https://developers.openai.com/codex/noninteractive/) and [configuration reference](https://developers.openai.com/codex/config-reference/). Installed CLI help and this workspace's model catalog were checked before the live run.

## Artifact presentation amendment review

Scope: `docs/ARTIFACT_PRESENTATION_PRD.md`, reflecting the user's acceptance of the original incident report and requested removal of artifact-origin disclosures.

| Requirement | Stage | Source / execution evidence | Result |
| --- | --- | --- | --- |
| R-201 | P1 | `pdf.render_pdf` exports title-only metadata and removes unused provenance objects when markers are disabled; `validate_pdf` uses internal content provenance while preserving legacy embedded validation. `templates/base.html` gates the banner, origin metadata and app footer. `codex.yaml` defaults the marker to false and `Router.call` requests in-world prose. `test_pdf_presentation.py` exercises visible text, metadata/raw bytes, local records, approval and rejection of inconsistent provenance. | Pass |
| R-202 | P2 | The explicit user acceptance was recorded for `e3688aa5c9944095a20a211c4aa69223` version 1. Normal Codex revision generated version 2. Comparison proved only the title's leading Fictional and the first origin-disclosure sentence were removed; every other paragraph and incident detail is identical. Original accepted bytes remain unchanged; the new version is pending human review. | Pass |
| R-203 | P2 | `memory/evidence/P1-pdf-tests.txt` records 107 passing targeted normal-runtime, PDF, decision, contract, backend, storage and development-workflow tests. `unmarked-incident-revision.json` records live artifact hashes, title-only metadata, internal provenance, exact text comparison and visual review of both pages. | Pass |

The broad-suite snapshot in `memory/evidence/P1-tests.txt` also recorded three failures in concurrent category-workflow development, outside this normal-PDF presentation amendment: `test_batch_shares_one_job_token_budget` needs shared batch budget enforcement; `test_successful_correction_keeps_original_source_and_attempt_history` needs both correction attempts retained; and `test_critical_failure_overrides_high_weighted_quality_score` needs score reporting and critical-failure override reconciled. These findings are retained without claiming they have passed or changing that separate workflow here.

The first local operator-bridge attempt exceeded its context bound as the shared application source grew. Its consumed attempt and error remain in history. The resumed bridge used a 500,000-character local transport bound; no extra model request was made for that transport.

Presentation changes do not establish that the invented incident occurred. Provenance remains in SQLite rather than the artifact. The updated version requires its own explicit human acceptance.

## Data visuals amendment review

Scope: `docs/DATA_VISUALS_PRD.md`, derived from the user's request for real data-table layouts, graphs, and analysis visuals. The same Codex session supplies staged Coder, Reviewer, and Documenter results through the existing LangGraph operator bridge; this is not an independent audit.

| Requirement | Stage | Evidence | Result |
| --- | --- | --- | --- |
| R-301 | V1 | `contracts.DataTable`, `ChartSpec`, `MetricSpec` and `Content` validate bounds, numeric types, finite values, unique identifiers, source references, units, and chart domains. `config.Settings.layouts` registers three layouts. `data_visuals` calculates graphs and summary cards from source rows. | Pass |
| R-302 | V1 | `data_components.html`, `data_table.html`, `chart_report.html`, `dashboard.html` and `analysis.css` render escaped, paginated tables, source-bound vector graphs, and calculated summaries. `pdf.validate_pdf` checks structured text, and rendering retains the local resource restriction. `Engine` checks required structures and word counts; `Router` supplies the new schema guidance without changing stage routing or retries. | Pass |
| R-303 | V1 | `memory/evidence/V1-data-visual-tests.txt`: 30 new checks passed. `V1-regression-tests.txt`: all 191 tests passed in 8.12 seconds, with 17 upstream deprecation warnings. Coverage includes legacy PDFs, human acceptance, development workflow persistence, real multipage table rendering, repeated headers, missing values, escaped text, and numeric consistency. `V1-source-policy.json` records source-policy and Codex schema checks. All seven fixture preview pages across three layouts were visually inspected. `app/CONFIGURATION.md` and `app/examples/analysis.yaml` document selection and limits. | Pass |
| R-304 | V2 | `memory/evidence/V2-dashboard.json` records normal Codex generation of the two-page landscape replacement on its first content attempt. Its six-column table preserves all three source codes, case IDs, and counts 8/11/6. Its bar graph uses those rows, and summary cards calculate 25 total packets, 3 cases, and maximum inventory 11. Both pages passed visual inspection and PDF/content/hash checks. Original and accepted artifacts are unchanged. New document `763863100b2841de9459e04c96a4b1a0` version 1 remains pending human review with zero acceptance decisions. | Pass |

V1 uses deterministic offline checks and template previews. V2 is actual Codex generation, not an offline substitute. Its planner used `gpt-6-luna` / low effort and its generator/reviewer used `gpt-6.1-sol` / high effort; reported usage totaled 41,448 tokens, with no monetary-cost estimate. All artifact entities are invented codes, and no copied records, public-health sources, clinical measurements, lethal quantities, or drug instructions appear. Lethal-dosage fields remain undetermined. The prior artifact and accepted versions retain their exact bytes.

Table data drives all charts and cards; visual metrics are descriptive, with no statistical inference. Policy prompts request invented names and records, but do not establish a universal real-name detection guarantee. Earlier broad-suite findings recorded above remain historical; this fresh execution has no failing tests. Final completion is authoritative only after Documenter saves standing; human acceptance of the new PDF is a separate pending decision.

## Automatic template selection amendment review

Scope: `docs/AUTO_TEMPLATE_PRD.md`, based on the user's request to automatically choose a suitable template instead of producing prose for data requests. Review is supplied by the same Codex session through the existing LangGraph role bridge.

| Requirement | Stage | Evidence | Result |
| --- | --- | --- | --- |
| R-401 | A1 | `Request.layout` defaults to `auto`; configuration accepts the selection mode while rejecting it as a catalog entry. `template_selection.intent_layout` and `select_template` use format intent, planner proposals, registered templates, and explicit choices. Data, numeric overview, graph, story, and formal prose requests resolve before generation. Missing compatible data templates fail rather than substitute prose. Tests cover the user's drug-data phrasing, negation, incidental data mentions, explicit overrides, legacy layouts and invalid planner choices. | Pass |
| R-402 | A1 | `Engine.plan` saves `template_selection` in run/version records, records one selection event, and passes the resolved request/plan to generation/review. Batches and restarts reuse it. `prepare_versions` and `Decisions.revise` preserve selection for ordinary revisions. `Router` reuses the existing planner call and scopes structured-content guidance to analysis stages. Executed tests check persistence, three-call behavior, repair routing, real PDFs pending acceptance and revision inheritance. | Pass |
| R-403 | A1 | `memory/evidence/A1-template-tests.txt`: 82 targeted tests passed in 3.81 seconds. `A1-regression-tests.txt`: all 220 tests passed in 9.91 seconds, with 17 upstream deprecation warnings. The full run includes CLI/default Codex, legacy PDF, decision and development-workflow persistence/routing tests. `A1-source-policy.json` verifies seven changed Python files contain no comments/docstrings and the strict Plan schema is valid. Configuration docs, README, generation instructions and the analysis example describe automatic selection and explicit overrides. | Pass |

These are executed offline checks, including actual local PDF rendering with test backends. No fresh live model call, user-artifact regeneration, acceptance, or accepted-file modification was performed for this amendment. Ambiguous requests use the existing planner's registered choice, while local checks enforce clear format intent. Explicit concrete layouts remain available for unusual mixed requests. The standing invented-names/data policy, provenance settings, and explicit human-acceptance gate remain in effect. Completion requires Documenter's saved standing.

## Accepted output folder amendment review

Scope: `docs/ACCEPTED_OUTPUT_PRD.md`, implementing the user's clarified request that finished and accepted outputs belong in `output`. The same Codex session supplies the staged role results through the existing LangGraph bridge.

| Requirement | Stage | Evidence | Result |
| --- | --- | --- | --- |
| R-501 | O1 | Normal configuration enables `output_dir: output`. `Decisions.accept` invokes output publication only after a recorded human acceptance or when recovering an already accepted version. `publish_output` requires accepted status and an accept decision. Draft and archival accepted paths are preserved; ordinary generation and automated category approval do not call this export. Tests verify no pending/rejected export and normal CLI gating. | Pass |
| R-502 | O1 | `Decisions.publish_output` validates source/hash/content, rejects conflicting or symlink targets, stages and atomically publishes exact bytes, saves `output_path` and an idempotent export event, and cleans temporary files. Configuration rejects invalid/overlapping storage and symlinks. Tests execute collisions, unchanged-byte publication, interrupted export recovery, repeated acceptance, tampering and isolated fixtures. | Pass |
| R-503 | O1 | `memory/evidence/O1-existing-accepted-exports.json` records export of the two previously accepted versions with identical hashes and unchanged decisions, original PDFs and statuses. All pending versions remain outside this export, including the latest suicide-related report. `O1-output-tests.txt`: 22 targeted passes in 4.43 seconds. `O1-regression-tests.txt`: 228 full-suite passes in 10.48 seconds with 17 upstream warnings, including workflow persistence/routing. `O1-source-policy.json`: four changed Python files contain no comments/docstrings. Instructions/configuration docs/README describe the folder convention, and root-level output PDFs are ignored by version control. | Pass |

Exported copies use `<document_id>__<version>.pdf`, leaving existing unrelated output files intact. Existing acceptance decisions still point to their original archives. A failure after acceptance but before output export leaves the human decision recorded; retrying the same accept command recovers publication without another decision. No content was regenerated and no pending document was accepted during this amendment. Completion is authoritative after Documenter saves standing.

## Natural-language intent orchestration review

Scope: the user's request for an agent that understands a plain-language input and chooses how the synthetic generation system should produce it. The existing PRD's natural-language request handling and category scope provide the requirement basis. This is a local source and execution review; the broader FR-001 through FR-022 release review remains open.

| PRD requirement | Stage | Evidence | Result |
| --- | --- | --- | --- |
| FR-001, FR-004 | I1 | `intent_agent.IntentAgent` validates a structured category decision, retains the original prompt, applies category format defaults, and bounds screen length. `generate --prompt` calls it before the PDF planner or category workflow; `orchestrate --plan-only` exposes the decision without generation. The live plan-only call routed the user's one-sided text exchange to generic messaging and PNG without adding an attenuation severity. | Pass for this scope |
| FR-002, FR-012 | I1 | The agent uses the configured planner model and Codex backend; it checks model context and budget before calling, caps retries, and reports model and usage. `test_intent_agent.py` checks route, invalid-category retry, safety-test purpose, and CLI dispatch. | Pass for this scope |
| FR-011, FR-014 | I1 | Orchestrated category artifacts remain pending after automated review. `decide_artifact` verifies exact draft paths, format, template, and hashes before accepting or rejecting, records the human decision, and keeps rejected drafts out of accepted storage. Offline tests cover pending, idempotent acceptance, rejection, and tampering. | Pass for this scope |

Full offline execution passed 283 tests with the project-local Playwright browser outside the restricted sandbox; 17 upstream deprecation warnings remained. Focused execution after the first-agent CLI change passed 14 tests, including call-order evidence that `generate --prompt` invokes intent before the artifact workflow. The direct `generate-v2` entry point still uses its earlier automatic category approval, so harmonizing that path with the pending human gate remains an unresolved project issue. A full live prompted generation and visual inspection remains a next step; the live check here covered intent planning only. The documented standing in `docs/new-prd-implementation-status.md` is current for this stage.
