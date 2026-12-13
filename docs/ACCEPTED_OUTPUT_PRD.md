# Accepted output folder amendment

User instruction: generated outputs belong in the project `output` folder when finished and accepted. This clarifies the preceding request: completion alone must not publish a pending document. Preserve accepted bytes and existing acceptance records.

## R-501
Configure the normal Codex PDF workflow to publish completed, explicitly human-accepted PDFs into the project `output` folder. Keep pending, failed and rejected versions out of that export step. Preserve draft paths, accepted archival paths, exact-version decisions and document contents. Automated category quality approval must not trigger this human-acceptance export.

## R-502
Publish exact accepted bytes with collision protection, hash/content validation and recoverable retries. Save the output path in local version/status records. Repeating acceptance must recover an interrupted export without adding another human decision or overwriting another file. Allow output-folder configuration while rejecting symlink storage and paths overlapping drafts or containing the data store. Keep explicit offline demo/test storage isolated.

## R-503
Export the two already human-accepted versions to `output` without new acceptance decisions or changed source bytes. Leave all pending versions, including the latest suicide-related report, pending and unexported. Verify publication gating, byte identity, collisions, retry recovery and existing workflow/decision behavior with offline tests. Document the folder convention, review every requirement and save Documenter standing through the existing staged workflow.
