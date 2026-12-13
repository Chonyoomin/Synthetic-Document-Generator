# Research paper PDF format PRD

Status: complete — RP1–RP3 implemented, reviewed and documented; R-1501–R-1504 pass. See [final standing](../memory/arxiv_research_paper/project_state.json) and [completion record](../memory/arxiv_research_paper/RP3-documenter-closure.md), including the separate malformed production SQLite limitation.

## Purpose

Add a compact academic preprint PDF presentation for requests to generate a research paper. “arXiv style” describes the familiar manuscript reading experience, not a claim that the paper was submitted to or hosted by arXiv. arXiv accepts author-supplied TeX styles and does not impose one universal page template. This feature therefore uses a local, consistent manuscript design rather than copying an arXiv identifier, logo, submission stamp, or web page. Source guidance: [arXiv TeX submissions](https://info.arxiv.org/help/submit_tex.html).

Generated papers follow the project's existing rules: every person, institution, observation, result, citation and referenced work is invented; no real source content is copied; no visible fabrication-origin labels appear; provenance and hashes remain internal; a PDF remains pending human review until the user accepts that exact version. The feature is PDF-only and does not submit to arXiv or create TeX source.

## R-1501 — Research-paper routing

Register `research_paper` as a concrete PDF layout. For `layout: auto`, requests explicitly asking for a research paper, scholarly paper, academic paper, preprint, or arXiv-style paper select this layout, including prompts that mention data, results, tables, or methods. Preserve an explicitly chosen concrete layout. The intent agent and planner must know that a research paper is a document-category PDF request and that `research_paper` is available. Save the selection reason only in internal records. Other document and analysis requests retain their existing routing.

**Acceptance:** Offline intent/template tests cover research-paper wording, research wording with incidental data terms, explicit-layout precedence, and regression for a non-paper data report.

## R-1502 — Typed manuscript content and generation

Add typed manuscript content to the document content contract: an invented author list with invented affiliations, abstract, ordered section headings and paragraphs, and an ordered reference list. Keywords and subsections may be included if supported without weakening required validation. Require a complete manuscript for the `research_paper` layout; reject blank title, authors, abstract, sections, or references. Keep section and reference order stable. Generate coherent methods, results, discussion, limitations, and conclusion when the topic supports them, without manufacturing real-world provenance, real citations, actionable dosing, or unsupported claims. Review the manuscript fields, not only the legacy `paragraphs` list. Count manuscript prose toward the requested word target. Do not show internal IDs or source-generation notes in the PDF.

**Acceptance:** Contract tests reject incomplete papers; generation and review prompts mention the manuscript schema; offline review and word-count tests inspect the manuscript body and preserve existing non-paper content.

## R-1503 — Compact manuscript PDF

Render the selected content as a readable academic PDF with a prominent title, author and affiliation block, abstract, keywords when supplied, numbered section hierarchy, and consistently numbered references. Use compact serif body type, restrained black-and-white styling, sensible margins, page numbers, and clean page breaks. Render all manuscript text without clipping or overlap. The exported PDF must not carry an arXiv identifier, logo, submission claim, visible synthetic label, or embedded generation metadata. Keep the existing internal provenance and exact-version review gate.

**Acceptance:** An offline fixture renders to PDF, its pages are visually inspected, and extraction/validation confirms the title, authors, abstract, every section paragraph, and every reference. Normal artifacts remain pending human review. No existing accepted PDF bytes change.

## R-1504 — Documentation and release verification

Document the new layout, natural-language routing, typed structured input, local-only nature of the format, and review/acceptance workflow in the operator guide and generation scope. Add focused offline routing, contract, rendering, and regression tests. Run the relevant suite and record execution evidence, visual findings, review issues, and project standing. Close this PRD only after every requirement passes Reviewer and Documenter records the final standing.

**Acceptance:** The docs match the implemented schema and command behavior; focused tests pass on final source; a durable stage plan, reviews, issues, and standing exist under `memory/arxiv_research_paper/`.
