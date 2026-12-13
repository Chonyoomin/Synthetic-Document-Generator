# Synthetic Document Generator

Generate fictional PDF documents, phone and desktop screenshots, and standalone HTML from a prompt or a YAML request. Codex plans, writes, and reviews content. The generator renders files locally and waits for a human decision on the exact output.

## What it’s used for

- Create training and evaluation examples for document and multimodal models.
- Test OCR, document parsing, and screenshot analysis with invented content.
- Prototype reports, conversations, and web pages using repeatable request files.

## How to use it

### Install

Use macOS or Linux (WSL on Windows) with Python 3.11+ and the Codex CLI. From the repository root, sign in and install the generator and browser.

```sh
codex login
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m playwright install chromium
```

Chromium renders screenshots and HTML. PDF rendering may require native WeasyPrint libraries. See the [configuration guide](app/CONFIGURATION.md).

### Generate a draft

```sh
synthdoc generate --prompt "Create a PDF report about an invented reading room."
synthdoc generate --request app/examples/ai-chatbot.yaml
synthdoc generate --request app/examples/html-desktop.yaml
```

The YAML examples produce a desktop chat screenshot and a forum discussion exported as HTML and PNG. See the [request examples](app/examples/) or the [local MCP guide](docs/LOCAL_MCP_SERVER.md).

If a messaging request selects more than 20 messages, review the proposed count and resume with `synthdoc confirm-count ID --fingerprint HASH` using the values returned by the CLI.

### Review and publish

Open every file returned by the CLI. Use the returned IDs, version, or package fingerprint to approve the files you reviewed.

| Draft | Inspect | Accept |
| --- | --- | --- |
| PDF document | `synthdoc inspect DOCUMENT_ID --version VERSION` | `synthdoc accept DOCUMENT_ID --version VERSION` |
| Screenshot or record artifact | Open the returned file paths | `synthdoc accept-artifact JOB_ID ARTIFACT_ID` |
| HTML and companion files | `synthdoc inspect-html JOB_ID ARTIFACT_ID` | `synthdoc accept-artifact JOB_ID ARTIFACT_ID` |
| Connected package | `synthdoc package-status PACKAGE_ID` | `synthdoc accept-package PACKAGE_ID --fingerprint HASH --human-approved` |

By default, accepted PDFs, HTML exports, and connected packages publish to `output/`. Independent screenshots are archived in `data/accepted/`. A revision needs a new decision. For a connected batch, set `package_connected: true` and request at least two outputs. See the [connected PDF example](app/examples/connected-pdf.yaml) and the [package review guide](app/CONFIGURATION.md#connected-package-review-and-publication).

## Generation pipelines

Double-bordered boxes show model agents. Rounded boxes show human review and decisions.

```mermaid
flowchart TD
    prompt["Plain-language prompt"] --> intent[["Intent"]]
    yaml["YAML request"] --> validate["Validate explicit fields"]
    intent -->|Generate a draft| route{"Output route"}
    validate --> route
    intent -->|Create reusable personas| persona[["Persona Creator"]]
    persona --> save(["Human previews and chooses whether to save"])

    route -->|PDF document| pdfPlan[["Planner"]]
    pdfPlan --> pdfWrite[["Content Generator"]]
    pdfWrite --> pdfReview[["Quality Reviewer"]]
    pdfReview -. Retry .-> pdfWrite
    pdfReview -->|Pass| pdfRender["Render and validate PDF"]

    route -->|Screenshot or record PDF| capturePlan[["Planner"]]
    capturePlan --> captureRoles["Assign identities, personas, and turns locally"]
    captureRoles --> captureWrite[["Content Generator"]]
    captureWrite --> captureChecks["Run local content checks"]
    captureChecks --> captureReview[["Quality Reviewer"]]
    captureReview -. Retry .-> captureWrite
    captureReview -->|Pass| captureRender["Render and validate PNG or PDF"]

    route -->|Standalone HTML| htmlBrief["Prepare HTML brief"]
    htmlBrief --> htmlBuild[["HTML Builder"]]
    htmlBuild --> htmlRender["Render and inspect HTML locally"]
    htmlRender --> htmlReview[["HTML Eval"]]
    htmlReview -. Retry .-> htmlBuild
    htmlReview -->|Pass| htmlExport["Prepare HTML and companion files"]

    pdfRender --> human(["Human reviews exact draft"])
    captureRender --> human
    htmlExport --> human
```

Each route can retry failed checks within its attempt limit. After reviewing the draft, accept it, reject it, or request a revision. See the [detailed workflow](generation_agents/workflow-graph.md) for retries, count confirmation, and package approval.
