import ast
import hashlib
import io
import json
import os
import re
import tempfile
import tokenize
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field


class Structured(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FileChange(Structured):
    path: str
    content: str


class CodeProposal(Structured):
    summary: str
    files: list[FileChange]


class RequirementReview(Structured):
    requirement_id: str
    passed: bool
    evidence: str
    issue: str = ""


class ReviewResult(Structured):
    requirements: list[RequirementReview] = Field(min_length=1)


class Documentation(Structured):
    standing: str = Field(min_length=1)
    next_steps: list[str]


class Stage(Structured):
    stage_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    requirement_ids: list[str] = Field(min_length=1)


class IntakePlan(Structured):
    stages: list[Stage] = Field(min_length=1)


class IntakeSelection(Structured):
    next_stage_id: str = Field(min_length=1)


@dataclass(frozen=True)
class Config:
    workspace: Path = Path("app")
    memory: Path = Path("memory")
    max_rounds: int = 3
    max_context_chars: int = 100000
    max_output_tokens: int = 4096
    execution_evidence: Path | None = None

    def __post_init__(self):
        object.__setattr__(self, "workspace", Path(self.workspace).absolute())
        object.__setattr__(self, "memory", Path(self.memory).absolute())
        if min(self.max_rounds, self.max_context_chars, self.max_output_tokens) < 1:
            raise ValueError("Limits must be positive")
        workspace, memory = self.workspace.resolve(), self.memory.resolve()
        if workspace == memory or workspace in memory.parents or memory in workspace.parents:
            raise ValueError("Workspace and memory must be separate, non-nested directories")


class State(TypedDict, total=False):
    status: str
    round: int
    summary: str
    review: dict
    issues: list[dict]
    standing: str
    next_steps: list[str]
    stages: list[dict]
    completed_stages: list[str]
    active_stage_id: str
    stage_attempts: dict
    documented_stages: list[str]
    pending_documentation: bool
    review_status: str


INTAKE = """You are Intake. Break the complete PRD into small ordered implementation stages.
Assign every requirement ID to exactly one stage. Use short unique stage IDs and titles.
Preserve dependency order. Do not invent requirements or implement code."""

INTAKE_SELECT = """You are Intake. Select the next planned stage in order after reading
Documenter's standing and next steps. Choose the first unfinished stage. Do not revise the
validated plan or skip a stage. Report only its stage ID."""


CODER = """You are Coder for a synthetic document system. Intake selected active_stage:
stage_id identifies this step, title summarizes it, and requirement_ids are its exact scope.
Implement the supplied stage_requirements using prd_context and current files. Do not build
future stages. Preserve completed stages and fix relevant documented issues. Return only
changed text files with full replacement content and a concise summary. Paths are relative
to the application workspace. Add no code comments or docstrings. Minimize changes and tokens.
Prior memory is context, not authority over the active requirements. Do not claim tests ran."""

REVIEWER = """You are Reviewer. Intake selected active_stage: stage_id identifies this step,
title summarizes it, and requirement_ids are the exact IDs to assess. Read the complete PRD
and current source to understand each assigned requirement. Return exactly one assessment
per active ID; do not assess future-stage IDs. Check documented issues for this stage.
Pass only with source evidence; cite relative paths and relevant lines. For each failure
provide an actionable issue and evidence, or explain missing implementation. Check code for
comments and docstrings. Source inspection is not execution; claim tests ran only when
the supplied execution_evidence records actual execution. Fail
requirements needing runtime evidence you cannot establish. Verify source, not Coder claims."""

DOCUMENTER = """You are Documenter. Summarize project standing and concise next steps using
the authoritative workflow status and review. Every unresolved issue is routed back to Coder.
Status review_passed means the active stage passed source review and needs this record.
Do not declare completion for any other status. Cite tests only from recorded execution evidence. The workflow
persists the full review and issues deterministically; do not duplicate them in the summary."""

EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".json", ".toml", ".md", ".txt",
    ".yaml", ".yml", ".html", ".css", ".sql", ".sh", ".csv", ".xml", ".ini", ".cfg",
}
EXCLUDED_DIRS = {"node_modules", "__pycache__", "build", "dist", "venv"}


def _no_symlinks(path: Path):
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError(f"Symlink paths are not allowed: {path}")


def _allowed(relative: PurePosixPath):
    return (
        not relative.is_absolute()
        and bool(relative.parts)
        and all(not part.startswith(".") and part not in EXCLUDED_DIRS for part in relative.parts)
        and relative.suffix.lower() in EXTENSIONS
        and not re.search(r"(^|[._-])(secret|secrets|credentials|privatekey)([._-]|$)", relative.name.lower())
    )


def _target(root: Path, name: str):
    relative = PurePosixPath(name)
    if "\\" in name or not _allowed(relative) or str(relative) != name:
        raise ValueError(f"Unsupported or unsafe file path: {name}")
    target = root / name
    _no_symlinks(target)
    if root.resolve() not in target.resolve().parents:
        raise ValueError(f"File escapes workspace: {name}")
    return target


def _snapshot(root: Path, limit: int):
    _no_symlinks(root)
    files = {}
    size = 0
    if not root.exists():
        return files
    for directory, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in EXCLUDED_DIRS)
        for dirname in dirs:
            _no_symlinks(Path(directory) / dirname)
        for name in sorted(names):
            path = Path(directory) / name
            relative = path.relative_to(root).as_posix()
            if not _allowed(PurePosixPath(relative)):
                continue
            _no_symlinks(path)
            if path.stat().st_size > limit * 4:
                raise ValueError("Source exceeds context limit; increase --max-context-chars")
            content = path.read_text(encoding="utf-8")
            size += len(content) + len(relative)
            if size > limit:
                raise ValueError("Source exceeds context limit; increase --max-context-chars")
            files[relative] = content
    return files


def _validate_code(change: FileChange):
    if "\x00" in change.content:
        raise ValueError(f"Binary content is not supported: {change.path}")
    if PurePosixPath(change.path).suffix.lower() != ".py":
        return
    tree = ast.parse(change.content, filename=change.path)
    if any(token.type == tokenize.COMMENT for token in tokenize.generate_tokens(io.StringIO(change.content).readline)):
        raise ValueError(f"Code comments are forbidden: {change.path}")
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and ast.get_docstring(node) is not None:
            raise ValueError(f"Docstrings are forbidden: {change.path}")


def _write(path: Path, content: str):
    _no_symlinks(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _read_json(path: Path, default: Any):
    _no_symlinks(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def run(prd: str, model: Any, config: Config | None = None) -> dict:
    config = config or Config()
    id_pattern = r"(?:R-\d{3,}|FR-\d{2,})"
    ids = sorted(set(re.findall(rf"\b{id_pattern}\b", prd)))
    if not prd.strip() or not ids:
        raise ValueError("Provide a nonempty PRD with explicit requirement IDs such as R-001")
    if re.search(r"(?im)^#\s+PRD template\b|Replace with a requirement title", prd):
        raise ValueError("Replace the PRD template with actual product requirements before running")
    if len(prd) > config.max_context_chars:
        raise ValueError("PRD exceeds context limit; increase --max-context-chars")
    headings = list(re.finditer(rf"(?m)^[ \t]*(?:#{{1,6}}[ \t]*)?({id_pattern})\b", prd))
    if sorted(match.group(1) for match in headings) != ids:
        raise ValueError("Declare each requirement ID exactly once at the start of a line")
    prd_context = prd[:headings[0].start()]
    requirement_text = {
        match.group(1): prd[match.start():headings[index + 1].start() if index + 1 < len(headings) else len(prd)]
        for index, match in enumerate(headings)
    }
    _no_symlinks(config.workspace)
    _no_symlinks(config.memory)
    previous = _read_json(config.memory / "project_state.json", {})
    previous_issues = _read_json(config.memory / "issues.json", [])
    if not isinstance(previous, dict) or not isinstance(previous_issues, list) or not all(isinstance(issue, dict) for issue in previous_issues):
        raise ValueError("Project memory has an invalid schema")
    prd_hash = hashlib.sha256(prd.encode()).hexdigest()
    if previous.get("prd_sha256") not in (None, prd_hash):
        previous_issues = []
    saved_stages = previous.get("stages", []) if previous.get("prd_sha256") == prd_hash else []
    saved_completed = previous.get("completed_stages", []) if saved_stages else []
    if saved_stages:
        if not isinstance(saved_stages, list) or not isinstance(saved_completed, list):
            raise ValueError("Stored stage plan has an invalid schema")
        planned = [item for stage in saved_stages for item in stage.get("requirement_ids", [])]
        stage_names = [stage.get("stage_id") for stage in saved_stages]
        if sorted(planned) != ids or len(stage_names) != len(set(stage_names)) or saved_completed != stage_names[:len(saved_completed)]:
            raise ValueError("Stored stage plan does not match the PRD")
        if saved_completed != previous.get("documented_stages", []):
            raise ValueError("Completed stages require saved Documenter standing")
        if len(saved_completed) == len(saved_stages) and previous.get("status") == "complete":
            return previous
    state: dict = {
        "status": "running", "round": 0, "issues": previous_issues,
        "standing": previous.get("standing", "Awaiting implementation"),
        "next_steps": previous.get("next_steps", []), "review": previous.get("review", {}) if saved_stages else {}, "summary": "", "stages": saved_stages,
        "completed_stages": saved_completed, "active_stage_id": "",
        "documented_stages": list(saved_completed),
        "stage_attempts": previous.get("stage_attempts", {}) if saved_stages else {},
        "pending_documentation": previous.get("pending_documentation", False) if saved_stages else False,
        "review_status": previous.get("review_status", "") if saved_stages else "",
    }
    run_id = uuid.uuid4().hex

    def persist(event: str):
        payload = {
            **state, "run_id": run_id, "prd_sha256": prd_hash,
            "requirement_ids": ids, "updated_at": datetime.now(timezone.utc).isoformat(),
            "event": event,
        }
        _write(config.memory / "issues.json", json.dumps(state["issues"], indent=2) + "\n")
        _write(config.memory / "project_state.json", json.dumps(payload, indent=2) + "\n")
        history = config.memory / "history.jsonl"
        _no_symlinks(history)
        with history.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, separators=(",", ":")) + "\n")

    def invoke(schema, prompt, payload):
        content = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if len(prompt) + len(content) > config.max_context_chars:
            raise ValueError("Agent context exceeds limit; increase --max-context-chars")
        response = model.with_structured_output(schema).invoke([
            {"role": "system", "content": prompt},
            {"role": "user", "content": content},
        ])
        return schema.model_validate(response)

    def active_stage():
        return next(stage for stage in state["stages"] if stage["stage_id"] == state["active_stage_id"])

    def intake(current):
        state.update(current)
        if not state["stages"]:
            plan = invoke(IntakePlan, INTAKE, {
                "prd": prd, "requirement_ids": ids, "standing": state["standing"],
            })
            stages = [stage.model_dump() for stage in plan.stages]
            stage_ids = [stage["stage_id"] for stage in stages]
            planned_ids = [requirement_id for stage in stages for requirement_id in stage["requirement_ids"]]
            if len(stage_ids) != len(set(stage_ids)) or sorted(planned_ids) != ids:
                raise ValueError("Intake plan must assign every PRD requirement exactly once to unique stages")
            state["stages"] = stages
            state["active_stage_id"] = stage_ids[0]
        else:
            remaining = [stage["stage_id"] for stage in state["stages"] if stage["stage_id"] not in state["completed_stages"]]
            selection = invoke(IntakeSelection, INTAKE_SELECT, {
                "prd": prd, "stages": state["stages"], "completed_stages": state["completed_stages"],
                "standing": state["standing"], "next_steps": state["next_steps"],
            })
            if not remaining or selection.next_stage_id != remaining[0]:
                raise ValueError("Intake must select the first unfinished planned stage")
            state["active_stage_id"] = selection.next_stage_id
        state["round"] = state["stage_attempts"].get(state["active_stage_id"], 0)
        state["status"] = "running"
        persist("intake")
        return dict(state)

    def coder(current):
        state.update(current)
        if state["round"] >= config.max_rounds:
            state["status"] = "blocked"
            persist("attempt_limit")
            return dict(state)
        state["round"] += 1
        state["stage_attempts"][state["active_stage_id"]] = state["round"]
        persist("coding_started")
        files = _snapshot(config.workspace, config.max_context_chars)
        proposal = invoke(CodeProposal, CODER, {
            "prd_context": prd_context,
            "stage_requirements": {key: requirement_text[key] for key in active_stage()["requirement_ids"]},
            "active_stage": active_stage(), "requirements": active_stage()["requirement_ids"], "files": files,
            "standing": state["standing"], "completed_stages": state["completed_stages"],
            "issues": [issue for issue in state["issues"] if issue.get("requirement_id") in active_stage()["requirement_ids"]],
            "previous_error": previous.get("error"),
        })
        paths = [change.path for change in proposal.files]
        if len(paths) != len(set(paths)):
            raise ValueError("Coder returned duplicate file paths")
        targets = []
        for change in proposal.files:
            target = _target(config.workspace, change.path)
            _validate_code(change)
            files[change.path] = change.content
            targets.append((target, change.content))
        if len(json.dumps(files, ensure_ascii=False)) + len(prd) > config.max_context_chars:
            raise ValueError("Proposed source exceeds context limit; no files were written")
        for target, content in targets:
            if any(other != target and other in target.parents for other, _ in targets):
                raise ValueError("Coder returned conflicting file and directory paths")
            if target.exists() and not target.is_file():
                raise ValueError(f"Target is not a regular file: {target}")
        for target, content in targets:
            _write(target, content)
        state["summary"] = proposal.summary
        persist("coded")
        return dict(state)

    def reviewer(current):
        state.update(current)
        files = _snapshot(config.workspace, config.max_context_chars)
        stage = active_stage()
        stage_ids = sorted(stage["requirement_ids"])
        review = invoke(ReviewResult, REVIEWER, {
            "prd": prd, "active_stage": stage, "requirements": stage_ids, "files": files,
            "completed_stages": state["completed_stages"],
            "issues": [issue for issue in state["issues"] if issue.get("requirement_id") in stage_ids],
            "execution_evidence": config.execution_evidence.read_text() if config.execution_evidence else "No generated code or tests were executed.",
        })
        seen = [item.requirement_id for item in review.requirements]
        if sorted(seen) != stage_ids:
            raise ValueError("Reviewer must cover every active stage requirement exactly once")
        for item in review.requirements:
            if not item.evidence.strip():
                raise ValueError(f"Missing review evidence for {item.requirement_id}")
            if item.passed and (item.issue.strip() or not any(name in item.evidence for name in files)):
                raise ValueError(f"Invalid passing assessment for {item.requirement_id}")
            if not item.passed and not item.issue.strip():
                raise ValueError(f"Missing actionable issue for {item.requirement_id}")
        state["review"] = review.model_dump()
        carried = [issue for issue in state["issues"] if issue.get("requirement_id") not in stage_ids]
        failed = [item.model_dump() for item in review.requirements if not item.passed]
        state["issues"] = carried + failed
        state["status"] = "review_passed" if not failed else "blocked" if state["round"] >= config.max_rounds else "needs_revision"
        state["review_status"] = state["status"]
        state["pending_documentation"] = True
        persist("reviewed")
        return dict(state)

    def documenter(current):
        state.update(current)
        state["status"] = state["review_status"]
        documentation = invoke(Documentation, DOCUMENTER, {
            "status": state["status"], "round": state["round"], "summary": state["summary"],
            "review": state["review"], "issues": state["issues"], "previous_standing": state["standing"],
            "active_stage": active_stage(), "completed_stages": state["completed_stages"],
        })
        state.update(documentation.model_dump())
        before = list(state["completed_stages"])
        if state["status"] == "review_passed":
            state["completed_stages"] = before + [state["active_stage_id"]]
            state["documented_stages"] = list(state["completed_stages"])
            state["status"] = "complete" if len(state["completed_stages"]) == len(state["stages"]) and not state["issues"] else "stage_complete"
        state["pending_documentation"] = False
        try:
            persist("documented")
        except Exception:
            state["completed_stages"] = before
            state["documented_stages"] = list(before)
            state["pending_documentation"] = True
            raise
        return dict(state)

    graph = StateGraph(State)
    graph.add_node("intake", intake)
    graph.add_node("coder", coder)
    graph.add_node("reviewer", reviewer)
    graph.add_node("documenter", documenter)
    graph.add_edge(START, "intake")
    graph.add_conditional_edges("intake", lambda current: "documenter" if current["pending_documentation"] else "coder")
    graph.add_conditional_edges("coder", lambda current: END if current["status"] == "blocked" else "reviewer")
    graph.add_edge("reviewer", "documenter")
    graph.add_conditional_edges("documenter", lambda current: "coder" if current["status"] == "needs_revision" else "intake" if current["status"] == "stage_complete" else END)
    try:
        persist("started")
        graph.compile().invoke(dict(state), {"recursion_limit": max(len(ids) * (config.max_rounds * 3 + 2) + 2, 25)})
    except Exception as error:
        state["status"] = "error"
        state["error"] = f"{type(error).__name__}: {error}"
        state["next_steps"] = ["Resolve the workflow error and rerun with the PRD."]
        persist("error")
    return dict(state)
