# Synthetic Document Generator

Generate fictional PDFs, mobile and desktop screenshots, and standalone HTML from a plain-language prompt or a structured YAML request. The generator uses Codex for model calls and LangGraph to coordinate generation and review. Files render locally and stay pending until a human records a decision on the exact version.

## Use cases

- Create synthetic training and evaluation data for document and multimodal models.
- Test document parsing, OCR, or screenshot analysis with invented records, reports, and conversations.
- Prototype chat, email, forum, social, and web content as screenshots or HTML pages.

## How to use it

Use macOS or Linux, including WSL on Windows. Install Python 3.11+ and the Codex CLI in that environment, then sign in with `codex login`. Run these commands from the repository root.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m playwright install chromium
```

Chromium is used for browser rendering. PDF rendering may also require native WeasyPrint libraries. See the [configuration guide](app/CONFIGURATION.md) for model and path settings.

### Generate

```sh
synthdoc generate --prompt "Write a short PDF report about an invented reading room."
synthdoc generate --request app/examples/ai-chatbot.yaml
synthdoc generate --request app/examples/html-desktop.yaml
```

The examples generate a PDF report, a desktop chat screenshot, and a forum discussion as HTML and PNG, respectively. See the [example requests](app/examples/) for more formats or the [local MCP guide](docs/LOCAL_MCP_SERVER.md) to use the generator from an MCP client.

### Review and publish

Open every deliverable listed in the generation result before making a decision. Use the IDs and version returned by the CLI.

| Output | Inspect | Accept after review |
| --- | --- | --- |
| PDF document | `synthdoc inspect DOCUMENT_ID --version VERSION` | `synthdoc accept DOCUMENT_ID --version VERSION` |
| Screenshot | Open the returned image paths | `synthdoc accept-artifact JOB_ID ARTIFACT_ID` |
| Standalone HTML and companions | `synthdoc inspect-html JOB_ID ARTIFACT_ID` | `synthdoc accept-artifact JOB_ID ARTIFACT_ID` |
| Connected package | `synthdoc package-status PACKAGE_ID` | `synthdoc accept-package PACKAGE_ID --fingerprint HASH --human-approved` |

By default, accepted PDFs, HTML exports, and connected packages publish to `output/`. Independent screenshots are archived under `data/accepted/`. Use `reject` or `revise` for PDFs and `reject-artifact` or `revise-artifact` for screenshots and HTML. A revised version needs its own review.

## Pipeline flow

```mermaid
flowchart TD
    prompt["Plain-language prompt"] --> intent["Intent agent"] --> route{"Output route"}
    yaml["Structured YAML"] --> validate["Validate explicit fields"] --> route

    route -->|PDF document| pdfPlan["Planner"] --> pdfWrite["Content Generator"] --> pdfReview["Quality Reviewer"]
    pdfReview -->|Retry| pdfWrite
    pdfReview -->|Pass| pdfRender["Render and validate PDF"]

    route -->|Screenshot or record PDF| screenPlan["Planner and local identity, persona, and turn plans"] --> screenWrite["Content Generator"]
    screenWrite --> screenReview["Local checks and optional Quality Reviewer"]
    screenReview -->|Retry| screenWrite
    screenReview -->|Pass| screenRender["Prepare optional phone images, then render and validate"]

    route -->|Explicit HTML| htmlBrief["Prepare HTML brief"] --> htmlBuild["HTML Builder"]
    htmlBuild --> htmlRender["Render HTML locally"] --> htmlReview["HTML Eval and local checks"]
    htmlReview -->|Retry| htmlBuild
    htmlReview -->|Pass| htmlExport["Export HTML and requested companions"]

    pdfRender --> pending{"Human reviews exact version"}
    screenRender --> pending
    htmlExport --> pending
    pending -->|Accept| publish["Publish accepted files"]
    pending -->|Reject| rejected["Record rejection"]
    pending -->|Revise| revised["Generate a new pending version"]
```

Messaging requests above 20 messages require confirmation before generation. Each route stops and records unresolved issues when it reaches its retry limit. Reusable personas have a separate preview and save step. See the [detailed generation workflow](generation_agents/workflow-graph.md).

### PRD implementation flow

The separate `synthetic-agents` CLI implements changes from a supplied PRD. See the [building workflow](agents/README.md) for its model setup and CLI options.

```mermaid
flowchart LR
    prd["PRD"] --> intake["Intake"] --> coder["Coder"] --> reviewer["Reviewer"] --> documenter["Documenter saves standing"]
    documenter -->|Fixes needed| coder
    documenter -->|Next stage| intake
    documenter -->|All stages passed| complete["Complete"]
    documenter -->|Attempt limit reached| blocked["Stop and retain issues"]
```
