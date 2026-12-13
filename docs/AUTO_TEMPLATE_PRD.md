# Automatic template selection amendment

User request: automatically choose the best template for each request, so data requests use tables and graphs instead of prose reports. Extend the normal CLI/Codex PDF workflow using its existing planner call, preserving invented names/data and human acceptance.

## R-401
Make omitted layouts and `layout: auto` select a registered concrete template before generation. Use request intent and the existing model planner: qualitative data and tabular requests use data tables, numeric inventories and summaries use dashboards, graph requests use chart reports, stories use narrative layouts, and formal prose reports use document layouts. Respect explicit concrete layout choices and existing saved versions. Reject a missing compatible data template rather than silently falling back to prose. Handle negated graph requests and avoid switching a story or police report merely because it mentions data.

## R-402
Persist the selected layout, selection source, and reason in local run/version records and expose the decision in CLI status/inspection output. Pass the resolved layout through generation and review, retain it across batch documents and restarts, and enforce the existing structured-content checks. Reuse the current planner call and model/effort router without adding a template-selection model call. Preserve configured context, retry, budget, and human-acceptance behavior.

## R-403
Verify default and explicit-auto selection, data and prose intent, explicit overrides, invalid planner choices, incompatible template catalogs, batch/restart persistence, repair routing, and actual PDF generation pending acceptance with offline tests. Update generation instructions and configuration documentation, execute appropriate regressions, and save requirement review and project standing through Intake -> Coder -> Reviewer -> Documenter.
