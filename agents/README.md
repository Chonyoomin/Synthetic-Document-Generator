# Building agents

The build workflow is Intake → Coder → Reviewer → Documenter, with failed reviews returning through Documenter to Coder within the configured stage limit. Intake assigns each PRD requirement to one ordered stage. Documenter records the standing before Intake selects the next stage. The executable LangGraph workflow is `src/synthetic_agents/workflow.py`; the role instructions are [Intake](intake.md), [Coder](coder.md), [Reviewer](reviewer.md), and [Documenter](documenter.md).

![Building agent workflow](building-workflow.png)

The editable graph source is [building-workflow.mmd](building-workflow.mmd). Run `synthetic-agents --help` for CLI options. A user-provided PRD and a configured LangChain model are required before implementing new product work. Generated application files live under `app/`; durable local progress lives under `memory/` and is excluded from the clean Git handoff.
