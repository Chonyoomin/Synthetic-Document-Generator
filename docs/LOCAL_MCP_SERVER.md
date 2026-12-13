# Local MCP server

The local MCP server exposes the normal `synthdoc` agentic workflow to a desktop MCP host. It uses stdio and does not listen on a network port. Prompt generation calls the intent agent before routing. New outputs stay pending until the user reviews and explicitly accepts or rejects the exact version.

## Setup

The initial supported setup is macOS with Python 3.11 or newer, a signed-in Codex CLI, and system libraries needed by WeasyPrint. From the repository or unpacked plugin root, run:

```sh
python3 scripts/setup_mcp.py
```

This creates a separate virtual environment under `~/.local/share/synthdoc-mcp/venv`, installs the generator and MCP SDK, and installs Chromium into `~/.local/share/synthdoc-mcp/browsers`. It requires network access for dependencies. Set `SYNTHDOC_MCP_DATA_DIR` before setup and launch to choose a different per-user data root. Set `SYNTHDOC_MCP_NATIVE_LIBRARY_DIR` before the first launch if WeasyPrint needs a nonstandard native library directory. The generated `config.yaml` in the data root can be edited for supported model routes and local paths. No credentials are copied into the plugin.

`mcp.json` starts `scripts/start_mcp.py`, which uses the installed virtual environment. The plugin root also contains `plugin.json`. When registering this repository as a local plugin source, keep the complete package together; its Python code and templates are required at runtime.

Run `python3 scripts/build_mcp_plugin.py` to create a ZIP in `dist`. The build includes source, templates, launch files, and setup instructions while excluding local drafts, accepted output, records, credentials, and virtual environments. Unpack the ZIP and run its setup script on each desktop that will use the local server. The ZIP is a local package; public directory submission is a separate process.

## Tools and review flow

Call `generate_from_prompt(prompt, idempotency_key)` for natural-language requests or `generate_from_request(request, idempotency_key)` for explicit structured fields. Both return an MCP job ID quickly. Poll `get_job_status(mcp_job_id)` until the generator reports a terminal or review state. Reuse the same idempotency key only for an identical request; a different request with that key fails.

If the job reports `confirmation_required`, inspect its confirmation ID and fingerprint, then call `confirm_count` only after the user approves that count. Confirming starts a new durable MCP job. `cancel_count` stops the gate.

Use `list_pending_documents` or `list_pending_artifacts` and the corresponding inspect tool to retrieve the exact pending file and its SHA-256 hash. Show the PDF or screenshot to the user. Call `accept_document` or `accept_artifact` only after the user explicitly accepts that exact version and supply its reviewed hash. Revisions return new pending output and require a new decision. Rejection also requires an explicit user decision. Accepted outputs are published by the existing generator decision code.

Acceptance and rejection tools advertise destructive annotations to MCP hosts. Configure the host to require user approval for these tools as well. A SHA-256 argument verifies the reviewed bytes but does not itself prove that a human approved the tool call.

The server stores MCP job records in `mcp_jobs.sqlite` under the per-user data root. The generator stores drafts, provenance, decisions, and accepted output in separate directories under the same root. A server restart does not erase them. Worker failures remain visible through `get_job_status`.

## Verification

Run `python -m pytest -q tests/test_mcp_server.py` in an environment with the `mcp` extra installed. The tests exercise MCP discovery and a real stdio client connection, plus offline routing, idempotency, and hash-gated acceptance. A live generation check also needs Codex CLI authentication and the rendering dependencies.
