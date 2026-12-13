# Generation workflow graph

The [PNG overview](generation-workflow.png) summarizes the three output routes. This Mermaid source shows their count gates, review loops, and exact human decisions.

```mermaid
flowchart TB
    PROMPT["Natural-language prompt"] --> INTENT["LLM: Intent"]
    STRUCTURED["Structured request"] --> VALIDATE["Validate explicit fields"]
    INTENT -- "create reusable personas" --> PC["Persona Creator: preview, edit, explicit Save"]
    INTENT -- "generate output" --> VALIDATE
    PC -- "later persona selection" --> VALIDATE
    VALIDATE --> HTML{"Explicit HTML format?"}
    HTML -- "yes" --> HCOUNT{"Messaging count above 20?"}
    HCOUNT -- "yes" --> HCONFIRM["Human confirms exact count"]
    HCOUNT -- "no" --> HBRIEF["Local HTML Brief and design reference"]
    HCONFIRM -- "confirm" --> HBRIEF
    HCONFIRM -- "cancel" --> CANCEL["No generation"]
    HBRIEF --> HBUILD["LLM: HTML Builder returns typed draft"]
    HBUILD --> HRENDER["Trusted local HTML/CSS render"]
    HRENDER --> HEVAL["LLM: HTML Eval plus deterministic checks"]
    HEVAL -- "findings; attempts remain" --> HBUILD
    HEVAL -- "pass" --> HEXPORT["Standalone HTML, optional PNG/PDF companions"]
    HEVAL -- "limit/failure" --> HFAIL["Quarantined; retain issues"]
    HTML -- "no" --> ROUTE{"PDF or screenshot route?"}
    ROUTE -- "PDF" --> PPLAN["LLM: Planner"]
    PPLAN --> PGEN["LLM: Content Generator"]
    PGEN --> PREVIEW["LLM: Quality Reviewer"]
    PREVIEW -- "findings; attempts remain" --> PGEN
    PREVIEW -- "pass" --> PRENDER["Local PDF render and validation"]
    PREVIEW -- "limit/failure" --> PFAIL["Failed; retain issues"]
    ROUTE -- "screenshot/artifact" --> COUNT{"Messaging count above 20?"}
    COUNT -- "yes" --> COUNT_CONFIRM["Human confirms exact count"]
    COUNT -- "no" --> APLAN["LLM: Planner; local activity and role plans"]
    COUNT_CONFIRM -- "confirm" --> APLAN
    COUNT_CONFIRM -- "cancel" --> CANCEL
    APLAN --> AGEN["LLM: Content Generator"]
    AGEN --> AREVIEW["Local checks and optional LLM Quality Reviewer"]
    AREVIEW -- "findings; attempts remain" --> AGEN
    AREVIEW -- "pass; image requested" --> IMAGE["Codex image tool: original asset"]
    IMAGE --> ARENDER["Local PNG/PDF capture validation"]
    AREVIEW -- "pass; no image" --> ARENDER
    IMAGE -- "failure" --> AFAIL
    AREVIEW -- "limit/failure" --> AFAIL["Quarantined; retain findings"]
    PRENDER --> PENDING["Pending: show every exact deliverable to human"]
    ARENDER --> PENDING
    HEXPORT --> PENDING
    PENDING --> PACKAGE{"Connected package?"}
    PACKAGE -- "no" --> HUMAN["Human accepts, rejects, or revises exact version"]
    PACKAGE -- "yes" --> PKG["Inspect all members, hashes, fingerprint"]
    PKG --> PKGHUMAN["Human approves, rejects, or revises exact package"]
    HUMAN -- "accept" --> ACCEPT["Publish accepted exact bytes"]
    PKGHUMAN -- "approve" --> PKGACCEPT["Publish one complete versioned folder"]
    HUMAN -- "revise" --> VALIDATE
    PKGHUMAN -- "revise" --> VALIDATE
```

Natural-language requests invoke Intent first. Structured requests keep explicit fields. HTML Builder and Eval are separate from conversation generation. Persona creation has its own Save gate. The image tool generates assets for supported phone artifacts and does not accept their final captures. A passed automated review never accepts an artifact.
