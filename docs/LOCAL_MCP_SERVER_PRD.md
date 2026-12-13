# Local MCP Server for Synthetic Document Generation

## Product objective

Enable an MCP-compatible desktop host to use the existing synthetic document generator through local, typed tools. The MCP server launches the generator's full agentic workflow and returns durable job and artifact references. Generated PDFs and screenshots remain pending for human review until the user explicitly decides on the exact artifact version.

## Scope and constraints

The first release is a local stdio MCP server packaged with the generator for desktop use. It supports the existing normal `synthdoc generate --prompt` and `--request` paths, status and inspection, revisions, and explicit review decisions. The server is an adapter; intent interpretation, routing, LangGraph execution, model calls, quality review, rendering, and persistence remain in the generator. The server must not use `synthdoc demo` for normal requests or silently substitute fixture output after a model failure.

The server must run without a listening network port. The generator may make its existing model calls. The plugin package and launch configuration are in scope only to the extent needed to start and test the local MCP process. Public directory submission and remote hosting are out of scope.

Generated application code must remain separate from workflow infrastructure. API keys and local user records must not be packaged or tracked. Visible artifacts must omit fabrication-origin labels while internal records retain provenance, hashes, and decisions. Generated content must use invented names and invented data only. Existing safety, mobile profile, template selection, and acceptance behavior applies unchanged.

## Requirements

### MCP-001 — Local server lifecycle

Required behavior: Provide a Python MCP server entry point using stdio transport and a portable `mcp.json` launch declaration rooted at the installed package. Keep protocol output on stdout and diagnostics on stderr. The server must expose no tool that runs an arbitrary shell command or accepts an unrestricted executable path.

Acceptance criteria: An MCP client launches the packaged command, discovers the declared tools, calls a harmless read tool, and shuts the process down cleanly. Startup errors report missing Python, dependencies, configuration, or authentication without corrupting the protocol stream.

### MCP-002 — Reproducible local installation

Required behavior: Package the MCP adapter, generator code, templates, declared compatible dependencies, and a documented setup or bootstrap path for native PDF libraries and Playwright Chromium. Store each user's mutable configuration, jobs, drafts, decisions, and accepted output outside the installed plugin directory. Do not bundle credentials or developer-specific absolute paths.

Acceptance criteria: A clean desktop installation can complete setup, start the server, and inspect its tools. A missing dependency produces a specific actionable error. Updating the plugin does not erase user artifacts or decisions.

### MCP-003 — Typed tool contract

Required behavior: Expose distinct tools for starting natural-language generation, starting structured-request generation, checking a job, inspecting an artifact, listing pending artifacts, revising an artifact, and making an explicit accept or reject decision. Define names, descriptions, input schemas, and structured outputs with stable identifiers and statuses. Do not expose internal filesystem paths as a substitute for artifact identity.

Acceptance criteria: Tool discovery reports the expected schemas. Invalid or missing IDs, versions, and fields fail validation before any generator mutation. Every successful mutation returns enough identifiers to inspect its result.

### MCP-004 — Natural-language generation preserves intent routing

Required behavior: A natural-language tool call must invoke the existing `synthdoc generate --prompt` path so the intent agent runs before route selection, planning, generation, and review. Structured requests must invoke the existing `--request` path and retain explicit route and fields. Omitted or `auto` layout follows current template selection; an explicit concrete layout is honored.

Acceptance criteria: Offline adapter tests show each tool reaches the correct CLI or application entry point with its input unchanged. A failed intent call returns an incomplete job with its stage and error; it never falls back to fixture prose or a different route.

### MCP-005 — Long-running jobs and recovery

Required behavior: Generation and revision must return a durable job reference without requiring one MCP request to remain open for the full agentic run. Provide status inspection that distinguishes queued, running, confirmation required, pending human review, incomplete, failed, rejected, and accepted states as applicable. Preserve generated state across MCP server restarts and support the existing resumable run path where available. Do not start a duplicate generation when a client retries a completed start request with the same idempotency key.

Acceptance criteria: A client can start work, disconnect, restart the server, and recover the job and its final artifact references. A simulated process failure retains the last persisted status and actionable error. Retry with an idempotency key does not create a second job.

### MCP-006 — Explicit confirmation gates

Required behavior: Surface the generator's count-confirmation request as a distinct state with the existing confirmation ID and fingerprint. Expose separate confirm and cancel tools that use those exact values. Do not infer confirmation from the original generation request or from a model's repeated tool call.

Acceptance criteria: A request requiring count confirmation stops before generation. Invalid or stale fingerprints fail without starting work; a valid explicit confirmation advances the original request once.

### MCP-007 — Artifact review and exact-version decisions

Required behavior: Return a reviewable reference to each completed PDF or screenshot plus its artifact ID, version or immutable revision identifier, status, and content hash. Keep new artifacts in drafts. Expose revision, rejection, and acceptance as separate tools. Acceptance must identify the exact reviewed version and require an explicit user decision; only the accepted bytes may be copied into `output`. A revised artifact returns to pending review. Preserve previously accepted bytes and decisions.

Acceptance criteria: Generation alone leaves `output` unchanged. Accepting a pending exact version copies only that version. Accepting a stale, rejected, missing, or changed version fails. A revision cannot inherit an earlier version's acceptance.

### MCP-008 — File access and result boundaries

Required behavior: Resolve all artifact and request files within configured per-user data roots or an explicitly authorized import path. Prevent path traversal and symlink escapes. Return artifact metadata and a host-readable file reference where supported; do not inline large PDFs or screenshots in tool text. Keep internal provenance and template-selection reasons in records rather than visible exports.

Acceptance criteria: Out-of-root paths are rejected. A host can retrieve and show a pending artifact for human review. Tool responses remain bounded for large documents and batches.

### MCP-009 — Operational errors and logging

Required behavior: Convert generator validation, missing setup, model, rendering, timeout, and persistence failures into structured tool errors with a stable code, affected stage, job reference when available, and concise remediation. Log diagnostics to stderr or per-user log files without secrets, generated document text, or protocol messages.

Acceptance criteria: Offline failure probes produce parseable MCP responses and preserve persisted issues. No diagnostic text appears on protocol stdout; logs redact credentials and generated content.

### MCP-010 — Compatibility and documentation

Required behavior: Document the supported desktop hosts and operating systems, installation prerequisites, local authentication, data location, startup command, tool schemas, review flow, and update process. Keep plugin-specific launch files separate from generated application files. Document that a local package requires an MCP-compatible host and local runtime; packaging alone does not provision a hosted service.

Acceptance criteria: A new operator can install and run the local server from the documentation and complete a pending-artifact review without relying on a developer's machine paths.

## Verification

- Run offline MCP protocol tests for startup, tool discovery, schema validation, tool responses, and clean shutdown.
- Run offline routing tests with mocked generator boundaries for prompt versus structured requests, confirmation, review decisions, idempotency, failure reporting, and restart recovery.
- Run one isolated local integration smoke test with the installed package and an MCP client. Do not call an offline fixture a live generation test.
- Verify the existing workflow routing and persistence tests still pass, and record the commands and results actually executed.
- Inspect one generated pending PDF or screenshot through the host before testing exact-version acceptance. Preserve original bytes when comparing accepted output.

## Implementation sequence

1. Define the tool schemas, status model, per-user storage layout, and idempotency behavior.
2. Build the stdio adapter and local launch configuration around the existing generator entry points.
3. Add durable background execution and restart recovery.
4. Add artifact retrieval and explicit confirmation and review tools.
5. Package dependencies, document setup, and run offline and local integration verification.

## Decisions for the first release

- Support local macOS installation with Python 3.11 or newer and a per-user virtual environment created by `scripts/setup_mcp.py`.
- Return absolute local file paths with hashes for host review, alongside stable document or artifact IDs. A richer host file reference can be added after testing the target desktop client.
- Expose normal `generate` only. `generate-v2` and dataset commands have different approval behavior and are deferred to separate tool contracts.
