# HTML Eval agent

Entry: after the trusted local renderer prepares the exact HTML source. Implementation: `app/synthdoc/html_evaluation.py` and `app/synthdoc/html_workflow.py`. Eval reads the authoritative HTML Brief, structured draft, source hash, and local Chromium observations. It checks request fit, content completeness, visual hierarchy, spacing, density, palette, responsiveness, and visible origin cues. Deterministic safety and visibility failures cannot be overridden by a model pass.

Return structured, evidence-based findings with a specific requested fix. Failed review returns to HTML Builder within `limits.attempts`; exhausted or malformed work stays quarantined with issues. A pass makes the exported set pending human review only. It never authorizes acceptance, package publication, or count confirmation. See `../docs/FEATURES.md`.
