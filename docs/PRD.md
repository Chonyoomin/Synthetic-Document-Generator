# Synthetic Document Creation System PRD v1.1

Source: output/pdf/synthetic_document_system_prd.pdf. The PDF is authoritative.

## Source page 1
> PRODUCT REQUIREMENTS / 01
> Synthetic Document
> Creation System
> Product requirements document | Version 1.1 | November 25, 2026
> A local agent that produces fictional PDF documents for external model training, adapts model choice and
> reasoning effort at each stage, and saves only human-accepted versions into an approved local folder.
> Document status
> Meaning
> Draft for review
> Consolidates the agreed direction. Creating this PRD does not authorize implementation.
> Confirmed
> CLI or Codex desktop invocation; PDF output; synthetic content for external model training;
> human reading after generation; dynamic model and effort routing. Development uses staged
> Intake -> Coder -> Reviewer -> Documenter.
> Proposed
> Command names, schema details, folder names, state names, and operational defaults below
> are concrete design proposals.
> Unresolved
> Exact model catalog, numeric budgets, content detail boundaries, initial layouts, and retention
> policy require configuration or a product decision.
> Product outcome
> A user describes a synthetic document or batch. The system plans the request, writes and reviews the content, and
> renders complete PDFs. The user reads each PDF and explicitly accepts, rejects, or requests changes. Accepted
> PDFs are available locally for use in an external training pipeline.
> Scope boundary
> Version one covers generation, revision, PDF rendering, local human review, and durable records. Model training,
> fine-tuning, dataset hosting, annotation systems, and publishing to external services are outside this product
> scope.
> Reading map
>  Pages
> Coverage
> 2-3
> User experience, request handling, runtime agents, and routing flow
> 4-5
> Token optimization policy and request/configuration contracts
> 6-8
> PDF generation, human approval, storage, and architecture
> 9-11
> Staged development roles, requirement register, and verification gates
> 12
> Configuration decisions, delivery sequence, and release criteria

## Source page 2
> PRODUCT REQUIREMENTS / 02
> User experience and scope
> A single local workflow, accessible through terminal commands or Codex desktop.
> Primary user and job
> The operator needs believable fictional documents about requested themes for training a model elsewhere.
> Themes can include drugs, violence, sexual remarks, eating disorders, and other sensitive subjects. The request
> controls the scenario, writing style, length, and requested variation within configured generation boundaries.
> Invocation contract
> The Python CLI is the product entry point. Codex desktop invokes the same commands in the local workspace and
> presents their results. A separate graphical application or website is not required. Commands return structured
> status, identifiers, artifact paths, and actionable errors so either interface can drive the workflow.
> Action
> Required behavior
> Submit
> Accept a natural-language request or a YAML file. Validate it before paid generation calls.
> Inspect
> Show run status, document versions, review findings, and the path of a completed PDF.
> Read
> Make the completed PDF available for the human to open in a local PDF viewer.
> Decide
> Accept a specific completed version, reject it, or request a revision with feedback.
> Resume
> Continue a recoverable interrupted run without repeating already committed work.
> Illustrative CLI contract
> synthdoc generate --prompt "Write a fictional incident narrative"
> synthdoc generate --request request.yaml
> synthdoc status <run-id>
> synthdoc inspect <document-id> --version <version>
> synthdoc revise <document-id> --version <version> --feedback "..."
> synthdoc accept <document-id> --version <version>
> synthdoc reject <document-id> --version <version>
> These command names are proposed. Acceptance must always target an identifiable PDF version; a generation success
> message is not an approval.
> Document format versus layout
> PDF is the primary output format. Narrative, general document, incident report, email exchange, and chat transcript
> are possible layouts inside a PDF. The initial layout set remains a product decision; the template registry must
> allow additional layouts without changing agent orchestration.

## Source page 3
> PRODUCT REQUIREMENTS / 03
> Runtime agents and flow
> Three agents generate documents; Python tools handle deterministic operations.
> Agent
> Responsibilities
> Structured result
> Request Planner
> Normalize the request, identify constraints, create per-document
> specifications, and flag materially missing information.
> Validated generation
> specification or clarification
> needed.
> Document Generator
> Write fictional content using the specification and Faker data.
> Revise against specific automated findings or human feedback.
> Document content, structured
> fields, and version lineage.
> Quality Reviewer
> Check request coverage, consistency, completeness, repetition,
> and generation artifacts. Cite content locations for failures.
> Pass/fail, criterion results, and
> actionable revision issues.
> Generation path
> Request -> validate -> route -> Planner
>         -> route -> Generator
>         -> route -> Quality Reviewer
>         -> render and validate PDF
>         -> generation complete / pending human review
>         -> human reads -> accept | reject | request revision
> The router runs immediately before every model call, including retries, escalations, and human-requested
> revisions. Rendering, approval, file operations, and database writes do not require model calls.
> Automated revision and failure paths
> A failed quality review returns actionable findings to the Generator through the router. Each regenerated draft is
> reviewed again. The controller enforces configured attempt limits and token budgets. At the limit, it retains the
> latest draft, review findings, and unresolved issues and ends the run with a non-success status.
> A rendering failure cannot enter pending human review. Retry recoverable rendering work within its configured
> limit; preserve diagnostic details if it still fails. Invalid or incomplete requests return actionable feedback instead of
> generating guessed requirements.
> Human-requested revisions
> Human feedback starts a new version linked to the version the human read. The router evaluates the revision
> scope, then generation, automated review, and rendering run again. The resulting PDF requires its own human
> decision. An earlier acceptance never transfers automatically to a new version.
> The runtime Reviewer evaluates document content. It is distinct from the development Reviewer that evaluates source code
> against this PRD.

## Source page 4
> PRODUCT REQUIREMENTS / 04
> Model and effort optimization
> Every model call receives a deliberate routing decision under a bounded budget.
> Stage
> Proposed starting policy
> Escalation signals
> Planner
> Lower cost model; low reasoning effort where
> supported.
> Ambiguity, conflicting constraints, complex
> batches.
> Generator
> Writing-capable model; low or medium effort
> according to complexity.
> Long or interdependent narratives, many
> constraints, earlier generation failures.
> Reviewer
> Evaluation-capable model; medium effort where
> supported.
> Complex requirements, unresolved contradictions,
> repeated failures.
> Revision
> Route by stage and the actual requested change.
> Substantial rewrite, broad feedback, or a failed
> earlier repair.
> Required decision sequence
> 1. Assess: stage, request complexity, target length, context size, review history, human feedback, remaining
> attempts, and remaining budget. Use Python rules for routine routing; an additional routing model call must be
> justified and counted.
> 2. Select: a configured model, a supported effort setting, context allowance, output token cap, and retry/escalation
> policy. Account for context-window and output limits before invoking the model.
> 3. Enforce: estimate input and output allowance, reserve capacity for required review, and reject or stop a call that
> cannot fit the remaining budget. A budget limit never converts an unreviewed result into a pass.
> 4. Record: model, requested effort, routing reason, attempt, estimates, reported token usage, latency, and cost
> estimate when pricing is configured. Distinguish estimated values from provider-reported usage.
> Context and retry controls
> Use concise structured outputs and bounded context. Pass the specification and relevant content rather than the
> complete conversation history. The Reviewer must receive the full content necessary to judge document
> consistency. Reuse deterministic planning inputs and Faker data where valid; do not reuse stale approval or review
> results after content changes.
> Retries consume the same run budget. Prevent repeated calls with identical failures, constrain escalation to the
> allowed model catalog, and track usage from failed calls when available. Missing usage is recorded as unknown,
> with a conservative budget policy.
> Capability handling
> YAML defines model capabilities and supported effort values. If an effort parameter is unsupported, use a
> configured compatible route or record that effort is not applicable. Do not silently send unsupported parameters.
> Exact models, thresholds, and budgets remain configurable decisions.

## Source page 5
> PRODUCT REQUIREMENTS / 05
> Request and configuration contracts
> Pydantic validates inputs and agent outputs; YAML keeps product settings explicit.
> Generation request
>  Field group
> Contract
> Prompt and topic
> Natural-language instruction or structured topic/scenario. Reject an empty request.
> Document shape
> Requested layout, tone, language, and length target. PDF is the default output format.
> Quantity and variation
> Positive document count and optional variation instructions. Validate against configured batch
> and length limits.
> Fictional details
> Optional Faker locale and seed. A seed stabilizes Faker data; it does not guarantee identical
> model prose.
> Overrides
> Optional allowed budget/profile selection. Unknown fields and conflicting inputs produce
> validation errors.
> Illustrative request YAML
> request_version: 1
> prompt: "Create fictional narratives for external model training."
> topic: "An adult character discussing substance misuse"
> layout: narrative
> tone: realistic
> language: en
> target_words: 800
> quantity: 3
> variation: "Vary setting, voice, and character relationships."
> faker:
>   locale: en_US
>   seed: 42
> routing_profile: balanced
> Values above illustrate the schema; they do not establish mandatory content, supported layouts, or numeric limits. The Planner
> must preserve explicit user constraints and report material ambiguity.
> System configuration
> Separate YAML configuration defines model aliases and provider capabilities, per-stage routing policies, supported
> effort settings, context/output limits, escalation triggers, request budgets, attempt limits, template locations, storage
> paths, and the accepted folder.
> Read API keys from environment variables or an untracked local secret source. Store provider/model identifiers in
> configuration without embedding credentials. Validate configuration and writable paths before starting a run. Use
> safe YAML loading and validate structured model responses with Pydantic; malformed responses follow the
> bounded repair or failure path.

## Source page 6
> PRODUCT REQUIREMENTS / 06
> Content generation and PDF output
> A completed PDF must be readable, traceable, and ready for human review.
> Content requirements
> The Generator follows the validated specification and creates fictional characters, settings, and events. Faker
> supplies synthetic structured details where useful. The content must satisfy requested tone, length tolerance,
> scenario, and variation without unfinished placeholders, duplicated boilerplate, or contradictions that defeat the
> request.
> Sensitive themes are part of the product scope. Configured content boundaries and selected model capabilities
> must be explicit; the system must report requests it cannot fulfill instead of silently substituting a different theme.
> The exact permitted level of sexual, violent, drug-related, and eating-disorder detail remains an open product
> decision.
> PDF production contract
>  Step
> Required behavior
> Template selection
> Select a registered Jinja2 layout using validated structured content.
> HTML/CSS assembly
> Escape generated text and apply local print styles. Treat generated prose as data rather than
> executable template instructions.
> Rendering
> Use WeasyPrint to create the PDF. Resolve assets locally and prevent generated content from
> fetching arbitrary remote resources.
> Validation
> Verify that the PDF exists, opens, contains expected content, and has a valid document/version
> association. Test layout with representative long and short fixtures.
> Review handoff
> Record the PDF path and hash, then transition the version to pending human review only after
> successful rendering and validation.
> Synthetic identity and provenance
> Maintain a synthetic marker and stable document/version identifiers in the record and PDF metadata. The exact
> visible marker placement is a template decision so it can be evaluated for external training needs. Metadata
> records the request, model route, template version, content version, and review outcome. Do not fabricate
> measured quality or claim human approval before a decision exists.
> Batch behavior
> Track each document independently. One failed item must not mark the entire batch accepted or conceal other
> failures. Report completed, pending, failed, rejected, and accepted counts. Human acceptance applies to individual
> completed versions; bulk approval is outside the initial scope unless explicitly added.

## Source page 7
> PRODUCT REQUIREMENTS / 07
> Human acceptance and local delivery
> The human reads the completed PDF before making an explicit version-specific decision.
> State
> Meaning and allowed next steps
> Queued / in progress
> Planning, generation, review, or rendering is running. Acceptance is unavailable.
> Revision needed
> Automated findings require a bounded regeneration attempt.
> Pending human review
> Generation and PDF validation succeeded. Show the PDF path; await accept, reject, or
> revision feedback.
> Accepted
> The human explicitly accepted this exact version and its PDF was committed to the accepted
> folder.
> Rejected
> The human rejected this version. Preserve its decision record; exclude it from the accepted
> folder.
> Failed / budget exhausted
> The run cannot complete under current conditions. Retain unresolved issues and
> recoverable artifacts.
> Approval integrity
> Acceptance records the document ID, version, PDF hash, decision time, and destination path. The CLI requires an
> explicit user action; neither an agent nor a successful automated review can approve. The application can record
> the human decision but cannot prove the person actually read every page.
> Verify that the PDF bytes match the reviewed version before accepting. A changed, missing, incomplete, or failed
> PDF must be rejected by the acceptance command. Repeating acceptance for the same version must be
> idempotent. A revision creates a new pending version without overwriting an already accepted artifact.
> Folder contract
> data/
>   system.sqlite
>   drafts/<document-id>/<version>/document.pdf
>   accepted/<document-id>__<version>.pdf
> Paths are proposed and configurable. The accepted folder contains accepted PDFs, with provenance kept in
> SQLite. Drafts, rejected versions, diagnostics, and workflow infrastructure stay outside that folder.
> Commit and recovery
> Stage the accepted file, verify its hash, and publish it using an atomic filesystem operation where supported. Track
> an approval-in-progress record so recovery can reconcile the file operation with the SQLite decision. Never report
> acceptance success until both file placement and the durable decision are confirmed. Preserve an actionable error
> if either operation fails.

## Source page 8
> PRODUCT REQUIREMENTS / 08
> Architecture and durable records
> Keep orchestration, generated artifacts, and deterministic tools separate.
> Technology
> Product responsibility
> Python + Codex
> CLI implementation; development and desktop invocation of the same local
> commands.
> LangChain
> Adapters for model calls and structured results. Custom routing selects the call
> parameters.
> LangGraph
> Runtime generation states and staged Intake -> Coder -> Reviewer ->
> Documenter development routing.
> Custom Python router
> Per-call model/effort choice, capability checks, budgets, escalation, and usage
> records.
> YAML + Pydantic
> Readable configuration and requests; validation of inputs, agent results, and state
> contracts.
> Faker
> Fictional structured details, locale support, and optional seeded values.
> Jinja2 + HTML/CSS + WeasyPrint
> Versioned layouts and local PDF rendering.
> SQLite + Pytest
> Durable run and decision records; offline verification of routing, persistence, and
> approval.
> Minimum persisted entities
> Request/run: original request, normalized specification, configuration snapshot without secrets, current state,
> timestamps, budget, and limits. Document/version: parent version, content location, template version, PDF
> path/hash, and output status. Call attempt: stage, model, effort, route reason, input/output limits, usage, cost
> estimate, latency, and failure. Review/issue: criterion or requirement ID, evidence, requested fix, resolution status,
> and attempt. Human decision: exact version/hash, accept/reject/revision feedback, timestamp, and accepted path.
> Development plan/stage: ordered stage IDs, titles, requirement assignments, active/completed stages, per-stage
> attempts, review outcomes, project standing, and concise next steps.
> Persistence and recovery rules
> Persist state transitions and completed stage results at recoverable boundaries. A restart must distinguish a
> completed call from an unfinished attempt and avoid duplicate committed PDFs or approvals. Persist unresolved
> findings when a provider call, render, storage operation, or attempt limit fails.
> Keep generated application files separate from development workflow infrastructure, and keep runtime PDF output
> separate from both. Logs and database snapshots must exclude API keys. Capture enough route and version
> history to explain how an accepted document was produced without storing unnecessary conversation context.

## Source page 9
> PRODUCT REQUIREMENTS / 09
> Staged development workflow
> Intake plans implementation; Coder, Reviewer, and Documenter complete one stage at a time.
> PRD -> Intake -> Coder -> Reviewer -> Documenter
>   failed review -> Documenter -> Coder (same stage, within limit)
>   stage passes + standing saved -> Intake -> next planned stage
>   all stages pass + final standing saved -> complete
>   failure or per-stage limit -> retain unresolved issues; stop
> Role
> Required behavior
> Intake
> Read the PRD; create an ordered plan with unique stage IDs, titles, and requirement IDs. Assign every
> requirement exactly once without inventing requirements. Select the next planned stage from completed
> stages, saved standing, and next steps.
> Coder
> Implement the active stage and documented fixes. Use bounded context, concise structured output, and
> minimal changes. Add no code comments or docstrings; put explanations in documentation.
> Reviewer
> Read the PRD and source files; check every requirement assigned to the active stage with file evidence
> and actionable failures. Never claim tests ran without execution evidence.
> Documenter
> Save project standing, stage progress, review history, and unresolved issues with requirement IDs, file
> evidence, and requested fixes. After a passing review, provide concise next steps for Intake.
> Stage planning and routing gates
> Validate the ordered plan before Coder starts: unique stage IDs, a title per stage, and exact coverage of all PRD
> requirement IDs with no omissions, duplicates, or invented IDs. Order prerequisite stages first. Use LangChain for
> calls and LangGraph for strict Intake -> Coder -> Reviewer -> Documenter routing.
> Every review reaches Documenter. A failed review returns through Documenter to Coder on the same stage;
> Intake cannot skip failed or undocumented work. After a passing stage and a successful standing save, return to
> Intake to select the first remaining planned stage from documented progress.
> Per-stage limits and final completion
> Apply the configured attempt limit separately to each development stage; keep it distinct from runtime document
> revision limits. On failure or limit exhaustion, retain stage progress and unresolved issues and report incomplete
> status. Review records include a result for every assigned requirement, file evidence, requested fixes, and
> executed test evidence or its absence.
> A stage passes only when every assigned requirement passes review. LangGraph declares completion only after
> all stages pass and Documenter saves final project standing. Intake selects stages; it does not declare completion.
> This PRD update makes no implementation or test-execution claims.

## Source page 11
> PRODUCT REQUIREMENTS / 11
> Verification and release gates
> Offline tests use fake responses and require no paid model calls.
> Scenario
> Required assertion
> Trace
> Simple versus complex
> request
> Router selects configured model/effort profiles for each stage and records
> the reasons.
> FR-03/04
> Unsupported effort
> Compatible configured route is selected or a clear configuration error occurs
> before a call.
> FR-04
> Budget exhaustion
> No call starts without allowance; status and unresolved issues persist; no
> false pass.
> FR-05/11
> Review failure and limit
> Findings feed a revision; every revision is reviewed; the configured limit
> stops the loop.
> FR-07
> Malformed output or
> outage
> Bounded repair/retry follows policy and preserves error and usage records.
> FR-03/05/11
> Rendering failure
> A broken or absent PDF never reaches pending human review or the
> accepted folder.
> FR-08/09
> Approve / reject / revise
> Each decision targets the exact version; only accepted bytes enter the
> accepted folder.
> FR-09/10
> File changed after render
> Hash mismatch blocks acceptance and records an actionable error.
> FR-09/10
> Repeated approval /
> crash
> No duplicate accepted file; recovery reconciles staged file and database
> state.
> FR-10/11
> Batch with mixed
> outcomes
> Per-document states and totals remain accurate; one success does not
> approve others.
> FR-06/11
> Intake stage plan
> Reject missing, duplicated, or invented requirement IDs and duplicate stage
> IDs; preserve prerequisite order.
> FR-13/14
> Stage advancement
> Only a passing review plus saved standing returns to Intake; select the next
> planned stage from documented progress.
> FR-11/13
> Failure and per-stage
> limit
> Failed review goes through Documenter to Coder on the same stage.
> Enforce independent stage limits; retain issues and never skip failed work.
> FR-13/14
> Final completion
> Require every stage to pass and final standing to save; an undocumented
> stage or failed save blocks completion.
> FR-11/13
> PDF and end-to-end checks
> Use deterministic fixtures for rendering and approval; inspect short, long, and multi-page PDFs for clipping and
> readable layout. Verify CLI results and SQLite records, then smoke-check the same commands through desktop
> invocation.
> Measurement without invented targets
> Report tokens/cost, model and effort choices, revisions, failures, and human decisions. Set targets after trials;
> measure savings against a baseline. Approval does not establish downstream training performance.

## Source page 12
> PRODUCT REQUIREMENTS / 12
> Decisions and delivery plan
> Resolve product choices explicitly while keeping operational values configurable.
> Decision
> Status / proposed direction
> Invocation and output
> Confirmed: CLI or Codex desktop; primary PDF output; local accepted folder.
> Purpose and acceptance
> Confirmed: synthetic data for external model training; human reads completed PDFs
> before deciding.
> Generation flow
> Confirmed: plan, generate, review, render, human decision; router chooses model and
> effort per call.
> Initial layouts
> Open: narrative and general document are suggested starting layouts; exact template list
> is unconfirmed.
> Model catalog and effort
> Open: choose providers/models, available effort values, and stage-specific escalation
> profiles.
> Budgets and limits
> Open: token/cost ceilings, length and batch limits, runtime retries, and development
> attempt limits per stage.
> Sensitive content detail
> Open: define requested levels of detail and generation boundaries supported by the
> selected models.
> Marker and retention
> Open: visible synthetic marker placement, draft retention/deletion, and local metadata
> retention.
> Paths and schema
> Proposed: data/drafts, data/accepted, versioned YAML schemas, and SQLite provenance
> records.
> Proposed delivery sequence
> 1. Intake plan and contracts: confirm open decisions; assign every PRD requirement exactly once to ordered
> stages with unique IDs and titles. Define schemas, configuration, and tests.
> 2. Build an offline vertical slice: fake model stages, deterministic PDF rendering, human decisions, local accepted
> folder, persistence, and recovery.
> 3. Connect model routing: LangChain adapters, per-call model/effort selection, context budgets, usage accounting,
> and bounded revisions through LangGraph.
> 4. Review each stage: Documenter saves outcomes and next steps; Intake selects the next planned stage after a
> pass. Stop at per-stage limits; finish only after all stages pass and final standing saves.
> Version-one release outcome
> An operator can request synthetic content, receive complete PDFs, read and decide on each version, and find
> accepted PDFs in a local folder. Every model call has an explainable routing record, failures retain actionable
> issues, and the development workflow has verified the full PRD.

## Requirement register

## FR-01
Invoke the same workflow from CLI and Codex desktop. Commands return run IDs, status, and paths; desktop invocation exercises the same entry point.

## FR-02
Accept natural-language and YAML requests with typed validation. Valid inputs normalize consistently; empty, unknown, or conflicting fields return errors.

## FR-03
Use Planner, Generator, and Quality Reviewer with structured outputs. Stage contracts validate; request constraints survive normalization and generation.

## FR-04
Route every model call by stage, complexity, history, capabilities, and budget. Recorded decisions show model and supported effort changes for representative cases.

## FR-05
Bound context, output allowance, total tokens, and retries. Exhaustion stops further calls and retains unresolved findings; required review is never skipped.

## FR-06
Generate fictional content across configurable requests and layouts. Representative fixtures cover multiple themes, styles, lengths, and batches without hardcoded scenarios.

## FR-07
Review content and revise within configured limits. Failed findings reach the next generation attempt; repeated failure exits without success.

## FR-08
Render and validate primary PDF outputs. PDFs open, contain expected content, and pass representative visual layout review.

## FR-09
Require explicit human approval of a completed version. Incomplete or changed files cannot be accepted; automated passes remain pending.

## FR-10
Publish only accepted PDFs into the configured local folder. Approved bytes match the recorded hash; repeat approval does not duplicate artifacts.

## FR-11
Persist runs, versions, routes, decisions, stage plans/progress, standing, and unresolved issues. Restart tests preserve active/completed stages, per-stage attempts, next steps, and unresolved findings.

## FR-12
Keep secrets out of tracked files and recorded configuration. Configuration and log fixtures exclude credentials; environment-based setup is documented.

## FR-13
Enforce staged Intake -> Coder -> Reviewer -> Documenter; assign each requirement once. Tests prove plan coverage, per-stage limits, documented advancement, failure routing, and final standing.

## FR-14
Verify required behavior with offline Pytest coverage. Offline execution covers routing, staged plan validation, persistence, limits, approval, and recovery.
