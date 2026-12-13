# Structured record formats

The normal `synthdoc generate` command supports record-specific PDFs for the types below. A natural-language `--prompt` runs the intent agent first. A structured `--request` selects `category` and `artifact_type` explicitly. Every record uses invented people, organizations, events, identifiers and values. The source references guide field structure only; generated records do not copy completed records or institutional artwork.

| Category | Artifact type | Required field labels | Additional content |
| --- | --- | --- | --- |
| `medical` | `clinical_note` | `patient_id`, `encounter_id`, `date`, `author`, `reason`, `findings`, `assessment`, `plan` | Narrative paragraphs |
| `medical` | `progress_note` | `patient_id`, `encounter_id`, `date`, `author`, `findings`, `assessment`, `plan` | Narrative paragraphs |
| `medical` | `laboratory_report`, `test_result` | `patient_id`, `test_id`, `collected_at`, `resulted_at`, `interpreting_author` | `results` table with `test` and `result` columns; optional unit/reference columns |
| `legal` | `police_report`, `incident_report` | `case_id`, `incident_id`, `reported_at`, `occurred_at`, `location`, `involved_person_id`, `involved_role`, `status` | Incident narrative paragraphs |
| `investigation` | `interview_record` | `case_id`, `interviewee_id`, `interviewer`, `started_at`, `location` | Narrative paragraphs or timestamped interview entries |
| `investigation` | `witness_statement` | `case_id`, `witness_id`, `recorded_at`, `location`, `prepared_by` | Statement paragraphs or entries |
| `investigation` | `case_note` | `case_id`, `date`, `author`, `activity`, `observations`, `next_steps` | Narrative paragraphs |
| `investigation` | `evidence_log` | `case_id`, `item_id`, `item_description`, `collected_at`, `collected_by` | `custody` table with `timestamp`, `from`, `to`, `purpose` columns |

Patient, interviewee, witness and involved-person IDs must match generated synthetic identity IDs. Dates use ISO 8601. Results cannot predate collection, reports cannot predate incidents, and custody entries must be chronological and begin after collection. Required fields, tables and narrative are checked locally before rendering. Optional fields appear only when generated. Record templates use local HTML/CSS, paginated PDF output, and no remote assets.

Example natural-language request:

```sh
.venv/bin/synthdoc generate --prompt "Create an invented witness statement about an event at Sector A-12"
```

Example structured request:

```yaml
category: investigation
artifact_type: evidence_log
prompt: Create an invented evidence custody log for one item
target_words: 120
output_formats: [pdf]
```

```sh
.venv/bin/synthdoc generate --request path/to/request.yaml
```

The generated PDF remains pending human review. Inspect its exact artifact ID and PDF, then use `accept-artifact JOB_ID ARTIFACT_ID` or `reject-artifact JOB_ID ARTIFACT_ID`. Acceptance preserves the draft bytes, records the decision, and publishes identical PDF bytes to the configured `output` folder. Model failure or failed review leaves the artifact quarantined; no fixture content substitutes for it.

Internal ground truth records `record_format.kind`, `source_urls`, `source_use`, template ID/version, artifact hash, synthetic provenance, review findings and human decision. Normal visible PDFs omit fabrication-origin labels and embedded generation metadata.

## Structural sources

| Record family | Published reference | Used for |
| --- | --- | --- |
| Clinical notes | [CMS Evaluation & Management Services](https://www.cms.gov/training-education/medicare-learning-networkr-mln/compliance/medicare-provider-compliance-tips/evaluation-management-services) | Encounter reason, history or findings, assessment, plan, date and author |
| Clinical notes and results | [ONC USCDI v4](https://isp.healthit.gov/sites/default/files/2023-07/Final-USCDI-Version-4-July-2023-Final.pdf) | Note classes, encounter data and test-result concepts |
| Incident reports | [FBI NIBRS User Manual](https://le.fbi.gov/file-repository/nibrs-user-manual.pdf) | Incident administration, people, offense/property context and status |
| Investigative files | [DOJ Justice Manual](https://www.justice.gov/jm/jm-9-5000-issues-related-trials-and-other-court-proceedings) | Interview, case-file and chain-of-custody context |
