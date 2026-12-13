# Codex default generation amendment

User instruction: Make Codex the default generator for future model-generated PDFs, with human acceptance still required. This amendment refines PRD v1.1 without changing its human decision or storage contracts.

## R-101
Implement a reusable Codex CLI backend, called through LangChain and the existing model router. Use saved Codex authentication, structured JSON schemas, model and supported reasoning-effort selection, finite execution timeouts, and reported usage where available. Invoke Codex as a text-only worker in an isolated temporary directory. Do not silently substitute deterministic fixtures if Codex is missing, unauthenticated, times out, or returns invalid output. Record unsupported hard output-token controls honestly; retain conservative accounting for unknown usage.

## R-102
Make normal CLI generation use Codex configuration by default, including planning, writing and quality review. Keep offline fixtures an explicit demo or configuration choice. Preserve explicit provider overrides and existing saved run configurations. Every completed generated or revised PDF must remain pending human review until the human explicitly accepts its exact version. Update setup documentation and CLI examples.

## R-103
Verify CLI invocation, strict schema preparation, effort/model arguments, usage and failure handling with offline tests. Run a bounded live Codex-to-PDF smoke check when the local login permits it, recording actual outcomes without claiming success for failed calls. Verify the sample remains pending and no new PDF is automatically accepted. Review each assigned requirement and save Documenter standing through Intake -> Coder -> Reviewer -> Documenter with per-stage limits.
