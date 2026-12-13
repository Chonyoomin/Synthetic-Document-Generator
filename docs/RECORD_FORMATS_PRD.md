# Record formats amendment — approved PRD

This amendment captures the user's request to add document formats for medical records, police records, and investigative personal records. The user selected both interview and witness statements and case notes and evidence logs. The user approved this amendment for implementation on 2026-11-30.

## R-601 — Record types and selection

Support these record types in the normal document-generation pipeline: clinical encounter or progress note, laboratory or test result, police incident report, interview record, witness statement, investigative case note, and evidence or custody log. A natural-language request goes through the intent agent before record-type selection; a structured request can choose a supported type explicitly. Preserve an explicit type and reject unsupported or ambiguous structured types. Keep existing general-document behavior for requests that do not call for one of these records.

## R-602 — Structured content and realistic presentation

Give each type its own structured fields, section hierarchy, and locally rendered PDF presentation. Clinical notes use patient and encounter identifiers, date, author, reason or history, findings, assessment, and plan where applicable. Test results use patient and specimen or test identifiers, collection and result dates, result rows, units or reference information where relevant, and interpreting author. Incident reports use case and incident identifiers, report and event times, location, involved people and roles, incident narrative, and disposition or status. Interview and witness records use case linkage, participant and interviewer roles, time and location, statement or question-and-answer body, and preparation or acknowledgment fields when applicable. Case notes use case linkage, dated activity, author, observations, and next steps. Evidence logs use case and item identifiers, item description, collection details, and chronological custody entries. Avoid empty filler fields; render optional sections only when the record contains them. Use official published materials as field and section references, without copying any actual person's data, completed record, agency seal, signature, or unique form artwork.

## R-603 — Generation, consistency, and safety

Generate invented names, organizations, identifiers, events, observations, and values only. Validate required fields for the selected record type, referential consistency across people and case or encounter IDs, chronology, and any result or custody rows. Route missing or inconsistent fields through bounded review and correction. Keep generated medical content descriptive rather than actionable dosing or treatment instructions; omit lethal-dose figures and record dose risk as undetermined if relevant. Keep visible PDFs free of fabrication-origin labels and embedded generation metadata; retain source-reference decisions, synthetic provenance, template version, hashes, review results, and human decisions in internal records. Keep each PDF pending exact-version human review and publish it to `output` only after explicit acceptance.

## R-604 — Verification and documentation

Add offline tests for type selection, explicit type preservation, each type's required and optional fields, consistency checks, routing, persistence, PDF text and layout, internal provenance, and acceptance gating. Inspect representative rendered PDFs for readable pagination and field hierarchy. Document the supported request forms and source-informed field mappings. Record Intake, Coder, Reviewer, and Documenter stage progress and unresolved issues under the existing workflow.

## Published structural references

- [CMS Evaluation & Management Services](https://www.cms.gov/training-education/medicare-learning-networkr-mln/compliance/medicare-provider-compliance-tips/evaluation-management-services): encounter documentation elements.
- [ONC USCDI, version 4](https://isp.healthit.gov/sites/default/files/2023-07/Final-USCDI-Version-4-July-2023-Final.pdf): clinical note types and health data elements.
- [FBI NIBRS User Manual](https://le.fbi.gov/file-repository/nibrs-user-manual.pdf): incident, offense, property, victim, offender, and arrestee segments.
- [DOJ Justice Manual, discovery and forensic files](https://www.justice.gov/jm/jm-9-5000-issues-related-trials-and-other-court-proceedings): interview, case-file, and chain-of-custody context.

These references guide record structure. The generated forms are original local layouts for invented records, not replicas of a particular institution's form.
