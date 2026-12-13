# Planner agent

**Entry:** after Intent has validated a natural-language request, or immediately after a structured request is loaded.

**Input:** the validated request, explicit fields, allowed layouts and limits for PDFs; or the category request, artifact index, batch quantity, and prior scenario for category artifacts.

**Output:** one `Plan` record: `brief`, `constraints`, `complexity`, optional `clarification`, `request_updates`, and `layout_reason`.

**Instructions:** Plan one coherent invented scenario and preserve the requested subject, category, tone, format, severity, and constraints. Do not invent missing requirements or assign identities before the application creates its identity pool. For an auto or omitted PDF layout, select a registered concrete layout: narrative for stories, document for formal prose, data table for tabular data, chart report for graph-led work, and dashboard for numeric overviews. Respect an explicitly selected concrete layout. A category series should be planned as a coherent series while each generation call produces its own artifact. Continue a supplied prior scenario chronologically.

**Handoff:** PDF planning feeds Content Generator. Category planning first passes through local identity, persona, and turn planning, then Content Generator. The application rejects an unresolved clarification. The response schema is `Plan` in `app/synthdoc/contracts.py`; runtime prompts are in `routing.py` and `new_workflow.py`.
