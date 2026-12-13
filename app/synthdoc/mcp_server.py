import json
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import mcp_backend as backend


mcp = MCPServer('Synthetic Documents', version='0.1.0')


def call(action, *args):
    try:
        return action(*args)
    except (ValueError, OSError, KeyError) as error:
        code = 'invalid_request' if isinstance(error, (ValueError, KeyError)) else 'local_io_error'
        raise ToolError(json.dumps({'code': code, 'stage': 'mcp', 'message': str(error)})) from error


@mcp.tool(description='Start the full intent, planning, generation, review, and rendering workflow from a natural-language prompt. Returns a durable MCP job ID.')
def generate_from_prompt(prompt: str, idempotency_key: str) -> dict[str, Any]:
    return call(backend.start_job, 'prompt', {'prompt': prompt}, idempotency_key)


@mcp.tool(description='Start the full generation workflow from an explicit structured request. Returns a durable MCP job ID.')
def generate_from_request(request: dict[str, Any], idempotency_key: str) -> dict[str, Any]:
    return call(backend.start_job, 'request', {'request': request}, idempotency_key)


@mcp.tool(description='Read a durable MCP job and its generator result.', annotations=ToolAnnotations(read_only_hint=True))
def get_job_status(mcp_job_id: str) -> dict[str, Any]:
    return call(backend.get_job, mcp_job_id)


@mcp.tool(description='List documents currently awaiting human review.', annotations=ToolAnnotations(read_only_hint=True))
def list_pending_documents() -> dict[str, Any]:
    return call(backend.run_cli, ['review', 'list'])


@mcp.tool(description='List generated artifacts currently awaiting human review.', annotations=ToolAnnotations(read_only_hint=True))
def list_pending_artifacts() -> dict[str, Any]:
    return call(backend.list_pending_artifacts)


@mcp.tool(description='Inspect the saved record for an exact document version.', annotations=ToolAnnotations(read_only_hint=True))
def inspect_document(document_id: str, version: int) -> dict[str, Any]:
    return call(backend.inspect_document, document_id, version)


@mcp.tool(description='Inspect an artifact and read the hashes and paths of its pending files.', annotations=ToolAnnotations(read_only_hint=True))
def inspect_artifact(job_id: str, artifact_id: str) -> dict[str, Any]:
    return call(backend.inspect_artifact, job_id, artifact_id)


@mcp.tool(description='Inspect one connected package, its ordered member files and exact review fingerprint.', annotations=ToolAnnotations(read_only_hint=True))
def inspect_package(package_id: str) -> dict[str, Any]:
    return call(backend.inspect_package, package_id)


@mcp.tool(description='Start a revision of an exact document version and return a durable MCP job ID.')
def revise_document(document_id: str, version: int, feedback: str, idempotency_key: str) -> dict[str, Any]:
    return call(backend.start_job, 'revise_document', {'document_id': document_id, 'version': version, 'feedback': feedback}, idempotency_key)


@mcp.tool(description='Start a revision of an artifact and return a durable MCP job ID.')
def revise_artifact(job_id: str, artifact_id: str, feedback: str, idempotency_key: str) -> dict[str, Any]:
    return call(backend.start_job, 'revise_artifact', {'job_id': job_id, 'artifact_id': artifact_id, 'feedback': feedback}, idempotency_key)


@mcp.tool(description='Read the status of a count-confirmation gate.', annotations=ToolAnnotations(read_only_hint=True))
def get_count_confirmation(confirmation_id: str) -> dict[str, Any]:
    return call(backend.run_cli, ['count-status', confirmation_id])


@mcp.tool(description='Confirm the exact count gate using its returned fingerprint, then start the remaining generation in a durable MCP job.')
def confirm_count(confirmation_id: str, fingerprint: str, idempotency_key: str) -> dict[str, Any]:
    return call(backend.start_job, 'confirm_count', {'confirmation_id': confirmation_id, 'fingerprint': fingerprint}, idempotency_key)


@mcp.tool(description='Cancel a count-confirmation gate using its ID.')
def cancel_count(confirmation_id: str) -> dict[str, Any]:
    return call(backend.run_cli, ['cancel-count', confirmation_id])


@mcp.tool(description='Accept and publish the exact pending PDF version only after the user explicitly approved its reviewed SHA-256 hash.', annotations=ToolAnnotations(destructive_hint=True))
def accept_document(document_id: str, version: int, reviewed_sha256: str) -> dict[str, Any]:
    return call(backend.accept_document, document_id, version, reviewed_sha256)


@mcp.tool(description='Reject an exact pending PDF version after an explicit user decision.', annotations=ToolAnnotations(destructive_hint=True))
def reject_document(document_id: str, version: int, feedback: str) -> dict[str, Any]:
    return call(backend.run_cli, ['reject', backend.safe_id(document_id), '--version', str(version), '--feedback', feedback])


@mcp.tool(description='Accept and publish the exact pending artifact only after the user explicitly approved a reviewed file hash.', annotations=ToolAnnotations(destructive_hint=True))
def accept_artifact(job_id: str, artifact_id: str, reviewed_sha256: str) -> dict[str, Any]:
    return call(backend.accept_artifact, job_id, artifact_id, reviewed_sha256)


@mcp.tool(description='Accept one exact connected package only after the human explicitly approves its reviewed fingerprint.', annotations=ToolAnnotations(destructive_hint=True))
def accept_package(package_id: str, reviewed_fingerprint: str, human_approved: bool) -> dict[str, Any]:
    return call(backend.accept_package, package_id, reviewed_fingerprint, human_approved)


@mcp.tool(description='Reject an exact pending artifact after an explicit user decision.', annotations=ToolAnnotations(destructive_hint=True))
def reject_artifact(job_id: str, artifact_id: str, feedback: str) -> dict[str, Any]:
    return call(backend.run_cli, ['reject-artifact', backend.safe_id(job_id), backend.safe_id(artifact_id), '--feedback', feedback])


def main():
    mcp.run()


if __name__ == '__main__':
    main()
