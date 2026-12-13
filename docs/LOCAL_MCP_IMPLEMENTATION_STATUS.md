# Local MCP implementation standing

The local stdio adapter, setup script, plugin manifest, and curated ZIP are implemented. The adapter uses the existing generator's prompt and structured request paths, with durable MCP jobs for generation and revision. Exact-version acceptance checks the reviewed SHA-256 hash before calling the existing decision code.

## Requirement standing

| Requirements | Standing | Evidence |
| --- | --- | --- |
| MCP-001, MCP-003 | Passed offline | `app/synthdoc/mcp_server.py`, `mcp.json`; in-memory and real stdio client tests discovered and called tools. |
| MCP-002, MCP-010 | Passed for local setup | `scripts/setup_mcp.py`, `scripts/start_mcp.py`, `scripts/build_mcp_plugin.py`, `docs/LOCAL_MCP_SERVER.md`; a clean temporary environment installed the package and the unpacked ZIP launched 16 tools. Chromium installed and launched headlessly. |
| MCP-004, MCP-005, MCP-006 | Passed offline | `app/synthdoc/mcp_backend.py`, `app/synthdoc/mcp_worker.py`; tests checked prompt and structured routing, idempotency, persistence, and confirmation tool discovery. A real invalid request ran in a detached worker and persisted `incomplete`. |
| MCP-007, MCP-008, MCP-009 | Partially verified | Artifact and PDF acceptance gates check status and reviewed hash. Tests cover hash rejection; a live generated artifact, host review display, and user approval interaction remain unverified. |

## Review history and next steps

- `tests/test_mcp_server.py` and `tests/test_workflow.py`: 46 passed. The SDK and LangSmith emitted 17 deprecation warnings from installed dependencies.
- Clean temporary package install: passed with `--skip-browser` for the Python step, followed by a separate Chromium install and headless launch. The unpacked ZIP's stdio launcher exposed 16 tools and returned an empty pending-document list.
- Unresolved issue for MCP-007: inspect and show a live pending PDF or screenshot in the target Codex desktop host, then verify that the host requires a user approval on accept or reject. Evidence: acceptance tools in `app/synthdoc/mcp_server.py` carry destructive annotations, but host approval policy is outside the server.
- Unresolved integration check for MCP-002 and MCP-007: exercise a real generator render through the target Codex desktop host and confirm the resulting file can be opened for exact-version review. The temporary browser check rendered only a minimal HTML page.
- Do not mark the local MCP project complete until the live artifact and host approval checks pass and their results are recorded here.
