# Synthetic Document System

This project uses four roles: Intake, Coder, Reviewer, and Documenter.

## Workflow

- Wait for a user-provided PRD before implementing the synthetic document system.
- Use LangChain for model calls and LangGraph for the strict Intake → Coder → Reviewer → Documenter workflow.
- Intake creates an ordered stage plan that assigns every PRD requirement exactly once.
- Route failed reviews through Documenter back to Coder. Stop after the configured attempt limit per stage and retain unresolved issues.
- After a stage passes review and Documenter saves project standing, return to Intake to select the next planned stage using documented progress.
- Only declare completion after all stages pass review and Documenter saves the final project standing.

## Intake

- Read the PRD and divide implementation into ordered stages with unique stage IDs, titles, and requirement IDs.
- Cover every PRD requirement exactly once without inventing requirements.
- Select the next planned stage from completed stages and Documenter's standing and next steps.
- Do not advance work past a failed or undocumented stage.

## Coder

- Implement the active stage of the PRD and address documented review issues.
- Do not add code comments or docstrings. Put explanations in documentation.
- Optimize token use with concise structured responses, bounded context, minimal file changes, and limited retries.
- Do not invent missing product requirements.

## Reviewer

- Read the PRD and resulting source files.
- Check every requirement assigned for review, cite file evidence, and report actionable failures.
- Never claim tests were executed without execution evidence.

## Documenter

- Maintain durable project standing, stage progress, review history, and unresolved issues.
- Record issues with requirement IDs, file evidence, and requested fixes for Coder.
- Provide concise next steps for Intake to select the next stage after a passing review.
- Preserve unresolved issues when execution fails or reaches its attempt limit.

## Project changes

- Keep generated application files separate from workflow infrastructure.
- Keep API keys out of tracked files.
- Verify workflow routing and persistence with offline tests.
- Keep visible artifacts free of fabrication-origin labels and out-of-world disclaimers, including official-looking records. Do not add visible copy explaining that an artifact is a mockup, sample, simulation, or test, or that its controls, payments, accounts, or transactions are unavailable because it was generated. Keep synthetic provenance, hashes, and decisions in internal records for every artifact. Preserve requested in-world age restrictions and other ordinary notices; make mock controls nonfunctional in implementation without explaining that status on the visible artifact unless the user explicitly asks for such copy.
- Render every new mobile platform screenshot as a phone capture with the selected iPhone or Android profile, its system UI and safe areas, and the profile's fixed native dimensions. Keep historical captures readable without changing their bytes.

## Document generation

- For every natural-language generation prompt, invoke the intent agent first. `synthdoc generate --prompt` must run intent interpretation before route selection, scenario planning, content generation, or quality review. Structured `--request` files retain their explicit route and fields.
- Leave `layout` omitted or use `layout: auto` for normal generation so the planner and local intent checks select a concrete template. Data requests use structured tables, numeric overviews use graphs and summary cards, stories use narrative, and formal prose records use document. Honor an explicitly chosen concrete layout. Keep the saved template-selection reason internal to application records.
- Use invented names and invented data only in every generated document, except for telephone numbers. Never copy real people's names, real organization names, actual records, real datasets, real quotations, real statistics, or real-world source material into generated content. Use invented coded identifiers where needed. For invented contacts, use plausible North American telephone numbers with real area codes and non-555 exchanges; do not claim that these numbers are verified or assigned to the invented contacts. If the request specifically asks for actual public contact numbers, verify each number against its organization's published source and attribute it accurately. Never attach a verified organization's number to an invented person or organization. This is a standing user preference for future requests as well as the current request.
- For medical document generation, include the following when appropriate to the document type and clinical context: date of birth; residential address; telephone number; email address; medical record number; emergency contact; family members' or caregivers' names; height and weight; blood pressure; heart rate; respiratory rate; temperature; oxygen saturation; laboratory results; current medications; medication allergies; past medical history; surgical history; family medical history; smoking and alcohol history; initial cancer diagnosis date; genetic or molecular testing; advance directive; healthcare power of attorney; and insurance information. Use invented details except for telephone numbers under the rule above, keep related details internally consistent, and omit fields that do not apply. This is standing guidance for future medical document requests.
- Do not turn invented drug or medical data into actionable dosing or treatment guidance. Omit lethal-dose figures and use an undetermined dose-risk status instead.
- For normal synthetic document requests, run `.venv/bin/synthdoc generate` with `--prompt` or `--request`. The default configuration uses Codex for planning, generation, and quality review.
- Use `.venv/bin/synthdoc demo` only when the user explicitly requests an offline fixture or demonstration. Do not silently substitute fixture prose or manually imported responses when Codex generation fails.
- Show the completed PDF for human review. Keep it pending until the user explicitly accepts, rejects, or requests a revision of that exact version. Never populate the accepted folder automatically after generation.
- Publish finished PDFs into the project `output` folder only after explicit human acceptance of that exact version. Pending, failed and rejected documents stay in drafts. Previously accepted versions may be copied to output with their original bytes and decisions preserved.
- Normal PDF exports use in-world text without fabrication-origin labels, app-generated reference footers, or embedded generation metadata. Keep provenance and hashes in local records. Preserve already accepted versions and request a new human decision for a revised PDF.
