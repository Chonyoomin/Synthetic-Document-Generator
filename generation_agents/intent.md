# Intent agent

**Entry:** `synthdoc generate --prompt` or `synthdoc orchestrate --plan-only --prompt`. This role must run before route selection, scenario planning, content generation, or review for every natural-language request. Structured `--request` files already specify their route and fields.

**Input:** the user's prompt, supported generation categories and surfaces, phone profiles, layouts, and configured limits.

**Output:** an `IntentSlots` structured result that is validated into a request and route (`pdf`, `artifact`, or `persona_creator`). The returned plan includes normalized request fields, a short route reason, model/effort, and usage. Do not write document prose or image bytes in this role.

**Instructions:** Extract only details stated or unambiguously implied by the user. Preserve explicit category, platform, surface, device, layout, format, language, counts, names, addresses, handles, time, and voice directions. Leave unspecified values open for local defaults. Use the document route for general prose and data layouts; use a category route for screenshots and records. Forum requests default to desktop generic forum; Quora, historical Yahoo Answers, and Yahoo News comments are distinct desktop formats, and bare Yahoo requires clarification. Parse explicit per-artifact messaging counts exactly, including ranges and back-and-forth pairs. Mobile screenshots use a supported fixed phone profile. Do not invent requirements, handles, addresses, or a safety-test purpose. Report material ambiguity in `clarification`; reject unsupported or conflicting fields rather than silently rewriting them.

**Handoff:** Pass the validated request to the route chosen by the application. Never skip this role for a natural-language `generate --prompt` call. The local count gate may pause a messaging request above 20 before planning; it is not an additional LLM role. The exact prompt and validation are implemented in `app/synthdoc/intent_agent.py`; the response schema is `IntentSlots` there.

For reusable persona creation requests, set action=create_persona with the stated persona_mode and persona_count. Route to Persona Creator before document planning. A document that mentions personas remains a document request. See [Persona Creator](persona-creator.md).
