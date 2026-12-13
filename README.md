# Synthetic Document Generator

This repository contains the complete source for the document and image generator, its four-role building workflow, the generation agent guides, local MCP entry point, templates, PRDs, examples, samples, and offline tests. It is a clean source handoff: local drafts, generated images and PDFs, approval records, model transcripts, caches, virtual environments, and credentials are not included.

## Start from a clean checkout

Use Python 3.11 or newer. Install the Codex CLI and sign in for normal generation. Chromium is needed for screenshot and HTML capture; WeasyPrint may need native libraries on the host. From this folder:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev,mcp]'
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/python -m playwright install chromium
.venv/bin/synthdoc --help
```

The default generation configuration is `app/synthdoc/codex.yaml`. Copy `.env.example` only if you need environment settings; it contains placeholders. Keep keys and local data outside Git.

## Open the folder in an LLM coding agent

An operator can unpack the ZIP, open this folder in Codex or another file-aware LLM coding agent, and ask it to read `AGENTS.md` and `generation_agents/README.md`. The Markdown agent files explain the routes; the executable workflow is the Python CLI. The recipient still needs the dependencies and their own model access. Local MCP is optional, not required to run `synthdoc generate`. For product development, supply a PRD before asking the building agents to implement it.

## Generate and review

```sh
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --prompt "Write a short record about an invented reading room."
PLAYWRIGHT_BROWSERS_PATH=.runtime/playwright .venv/bin/synthdoc generate --request app/examples/ai-chatbot.yaml
.venv/bin/synthdoc review list
```

Natural-language prompts invoke the Intent agent before route selection. Structured request files preserve their specified route and fields. The generator uses Planner, Content Generator, Quality Reviewer, and local rendering; explicit HTML requests use HTML Builder and HTML Eval. Persona Creator and the AI chatbot assistant persona are documented separately. Requested profile or product imagery uses the Codex image tool on supported phone routes. See the [generation agents](generation_agents/README.md), [workflow graph](generation_agents/workflow-graph.md), [graph image](generation_agents/generation-workflow.png), [configuration guide](app/CONFIGURATION.md), and [example requests](app/examples/).

Every generated deliverable stays pending until a human reviews the exact PDF, image, or HTML version and explicitly accepts, rejects, or requests a revision. Use `synthdoc inspect`, `inspect-html`, `accept`, `accept-artifact`, `accept-package`, or their reject and revise counterparts as appropriate. A passing automated review is not acceptance. Runtime files are created locally in `data/`, `memory/`, `drafts/`, or `output/` and are ignored by Git.

## Building agents

The separate [building workflow](agents/README.md) implements a supplied PRD using Intake → Coder → Reviewer → Documenter. It uses LangChain model calls and LangGraph routing, and writes local standing under `memory/`. It needs a user-provided PRD and an appropriate `provider:model` supported by the installed LangChain provider package. For example, after selecting and configuring a provider:

```sh
.venv/bin/synthetic-agents --prd docs/PRD.md --model provider:MODEL_ID --workspace app --memory memory
```

The included `docs/` folder contains the PRDs and implementation notes. Do not use the building CLI to generate a routine document; use `synthdoc generate` for that.

## Local MCP option

The [local MCP guide](docs/LOCAL_MCP_SERVER.md) explains `plugin.json`, `mcp.json`, `scripts/start_mcp.py`, and `scripts/setup_mcp.py`. A recipient must run the setup script and provide their own signed-in Codex CLI. The MCP server uses local stdio and stores its own runtime data outside this repository.

## Samples and checks

The [samples](samples/README.md) contain illustrative persona and structured output data. They are examples of data shape, not approved rendered artifacts. Runnable YAML requests are in `app/examples/`.

```sh
.venv/bin/python -m pytest -q tests/test_workflow.py tests/test_mcp_server.py app/tests/test_image_generation.py app/tests/test_ai_chatbot_operator_example.py
```

The tests above run with local fakes and fixtures. Live Codex generation and browser rendering also require the installed tools and the recipient's account. The source archive contains no `.git` history; initialize a new repository after unpacking if you want to publish it on GitHub.
