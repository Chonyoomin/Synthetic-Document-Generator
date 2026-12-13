# AI chatbot assistant persona

The assistant persona is a typed part of a `messaging/ai_chatbot` generation request, separate from the reusable human texting persona library. The implementation is in `app/synthdoc/ai_chatbot.py`, with request validation in `contracts.py` and a generic desktop template in `templates/desktop_ai_chatbot.*`.

Intent recognizes a direct AI chatbot exchange before route selection. Structured requests keep their fields. The optional `assistant_persona.display_name` and `assistant_persona.voice_guidance` default to `Assistant` and `Clear, helpful responses.` The route supports desktop application PNG and explicitly requested standalone HTML, including a PNG/HTML pair. Mobile, desktop web, and PDF are unsupported.

On the PNG route, the local turn plan binds one user and one assistant identity. The user appears as `You`; the assistant uses the persona name. The content generator starts with the user and alternates turns. The assistant addresses the preceding message in the requested voice without human-life claims or human texting habits. Local checks and Quality Reviewer enforce count, IDs, labels, order, relevance and persona consistency.

An HTML-bearing request enters the separate HTML Brief → HTML Builder → trusted render → HTML Eval graph. The brief retains the assistant persona; Builder returns typed content, and Eval checks exact source and browser observations. The route still uses the same assistant identity and style constraints. A selected count above 20 needs separate confirmation before either generation path. Every passed PNG or HTML version remains pending exact human review. See `../app/examples/ai-chatbot.yaml` and `../samples/sample_ai_chatbot.json`.
