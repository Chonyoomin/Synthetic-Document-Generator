# Quality Reviewer agent

**Entry:** after structured content generation. PDF generation invokes this LLM role for every draft. Category artifacts always run local checks and invoke this LLM role when semantic sampling, higher scrutiny, prior findings, or a retry requires it.

**Input:** the complete validated request, plan/scenario, complete structured content, invented identities and personas, turn plan, local findings, and prior revision context.

**Output:** a `QualityReport` with exactly one evidenced criterion each for `request_compliance`, `consistency`, `completeness`, and `repetition`. Every failed criterion needs a specific issue and repair; passing criteria have no issue.

**Instructions:** Check the entire visible artifact against explicit requirements and the selected genre, format, language, identities, counts, time, and layout. Check internal consistency, missing material, duplication, persona differentiation, readable dialogue, and source table/chart/metric agreement. For forum routes, check platform-specific typed metadata, reply hierarchy, answer relevance, and Yahoo chronology or article/source consistency. Cite content locations, message IDs, identity IDs, or fields as evidence. Flag visible fabrication-origin labels, copied real-world material, actionable dosing, and incomplete or refused drafts. Do not claim a PNG or PDF was visually inspected before the local renderer creates it. Do not mark a draft passing merely because it is schema valid.

**Handoff:** Failed findings return to Content Generator within the configured attempt limit. A passing review proceeds to local rendering, then waits for an exact-version human decision. Unresolved findings remain in the saved run record. The response schema is `QualityReport` in `app/synthdoc/contracts.py`; runtime prompts are in `routing.py` and `new_workflow.py`.
