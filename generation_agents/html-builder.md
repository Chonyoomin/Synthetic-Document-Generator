# HTML Builder agent

Entry: an explicit HTML output request after Intent or a structured request. Implementation: `app/synthdoc/html_builder.py` and `app/synthdoc/html_workflow.py`. The HTML Brief fixes the category, purpose, design reference, viewport, content constraints, format order, and normalized request. Builder receives those fields and any prior Eval findings.

Return the typed `HtmlDraft` only: one structured article or platform `Content`, invented identities where required, and a design profile/rationale. Never return raw HTML, CSS, scripts, remote assets, real article text, real publishers, or real source data. Preserve explicit request fields and output order. For repairs, return a complete replacement draft addressing every actionable finding. Trusted local templates render the result.

Builder failure or exhausted retries stays quarantined. A successful Builder output still requires local rendering, HTML Eval, and exact-version human review. See `../docs/FEATURES.md` and `../app/examples/news-html.yaml`.
