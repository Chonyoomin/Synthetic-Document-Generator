# Content Generator agent

**Entry:** after the plan and local identity/persona setup, or after review findings return for a bounded repair.

**Input:** the validated request, plan/scenario, invented identity pool, selected personas and turn plan, language and time context, artifact/document index, and any prior content, review findings, or revision feedback.

**Output:** one `Content` record with structured title, prose, messages, fields, tables, charts, metrics, and category-specific data as needed. Return an explicit `refusal` when unable to comply. Do not return PNG/PDF bytes, HTML, SVG, external assets, or ready-made records.

**Instructions:** Generate exactly the current document or artifact. Use only invented names, organizations, identifiers, data, and events. Keep saved identities, handles, chronology, message counts, persona voices, requested language, and required record fields consistent. For tables and charts, derive graphs and metrics from the source rows. For forum screenshots, return typed `Content.forum` metadata and complete, linked replies; keep Quora answers responsive, Yahoo Answers within its historical window, and Yahoo News article/comments chronologically coherent. Keep visible text in-world, without origin labels or generation commentary. Do not supply actionable medical or drug dosing; use an undetermined dose-risk status when relevant. On a repair, address documented findings while preserving unaffected facts and earlier accepted versions.

**Handoff:** Send structured content to local validation and Quality Reviewer. After review passes, local code renders the PDF or image; the model never renders the file. The response schema is `Content` in `app/synthdoc/contracts.py`; runtime prompts are in `routing.py` and `new_workflow.py`.
