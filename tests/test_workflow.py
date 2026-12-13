import json
from collections import deque
from dataclasses import replace

import pytest

from synthetic_agents import Config, run


PRD = "# Product requirements\nR-001: Provide a function returning the word ready."
TWO_STAGE_PRD = PRD + "\nR-002: Provide a function returning the word healthy."


class ScriptedModel:
    def __init__(self, responses):
        self.responses = deque(responses)
        self.calls = []

    def with_structured_output(self, schema):
        model = self

        class Invocation:
            def invoke(self, messages):
                model.calls.append((schema.__name__, messages))
                expected, response = model.responses.popleft()
                assert schema.__name__ == expected
                if isinstance(response, Exception):
                    raise response
                return schema.model_validate(response)

        return Invocation()


def plan(requirement_ids=None):
    return "IntakePlan", {
        "stages": [{
            "stage_id": "stage-1", "title": "Implement status",
            "requirement_ids": requirement_ids or ["R-001"],
        }]
    }


def staged_plan():
    return "IntakePlan", {
        "stages": [
            {"stage_id": "stage-1", "title": "Implement status", "requirement_ids": ["R-001"]},
            {"stage_id": "stage-2", "title": "Implement health", "requirement_ids": ["R-002"]},
        ]
    }


def select(stage_id="stage-2"):
    return "IntakeSelection", {"next_stage_id": stage_id}


def code(content='def status():\n    return "ready"\n', path="main.py"):
    return "CodeProposal", {
        "summary": "Implemented status function.",
        "files": [{"path": path, "content": content}],
    }


def review(passed=True, requirement_id="R-001"):
    return "ReviewResult", {
        "requirements": [
            {
                "requirement_id": requirement_id,
                "passed": passed,
                "evidence": "main.py:2",
                "issue": "" if passed else "Return ready instead of pending.",
            }
        ]
    }


def document(standing="Recorded current implementation and review outcome.", next_steps=None):
    return "Documentation", {
        "standing": standing,
        "next_steps": next_steps or ["Resolve any outstanding review issues."],
    }


@pytest.fixture
def config(tmp_path):
    return Config(workspace=tmp_path / "app", memory=tmp_path / "memory")


def read_memory(config, name):
    return json.loads((config.memory / name).read_text())


def payload(call):
    return json.loads(call[1][-1]["content"])


def test_success_requires_intake_and_all_three_roles_and_persists_standing(config):
    model = ScriptedModel([plan(), code(), review(), document()])

    result = run(PRD, model, config)

    assert result["status"] == "complete"
    assert [name for name, _ in model.calls] == [
        "IntakePlan", "CodeProposal", "ReviewResult", "Documentation"
    ]
    assert (config.workspace / "main.py").read_text().endswith('return "ready"\n')
    assert read_memory(config, "project_state.json")["status"] == "complete"
    assert read_memory(config, "issues.json") == []
    assert (config.memory / "history.jsonl").read_text().strip()


def test_failed_review_is_documented_before_coder_receives_issue(config):
    model = ScriptedModel([
        plan(),
        code('def status():\n    return "pending"\n'), review(False), document(),
        code(), review(), document(),
    ])

    result = run(PRD, model, config)

    assert result["status"] == "complete"
    assert [name for name, _ in model.calls] == [
        "IntakePlan", "CodeProposal", "ReviewResult", "Documentation",
        "CodeProposal", "ReviewResult", "Documentation",
    ]
    assert "Return ready instead of pending." in str(model.calls[4][1])
    assert read_memory(config, "issues.json") == []
    assert len((config.memory / "history.jsonl").read_text().splitlines()) >= 2


def test_attempt_limit_blocks_and_retains_issues(config):
    config = replace(config, max_rounds=1)
    model = ScriptedModel([plan(), code(), review(False), document()])

    result = run(PRD, model, config)

    assert result["status"] == "blocked"
    assert len(model.calls) == 4
    issues = read_memory(config, "issues.json")
    assert issues
    assert "R-001" in json.dumps(issues)
    assert "Return ready instead of pending." in json.dumps(issues)


def test_missing_requirement_coverage_cannot_complete(config):
    config = replace(config, max_rounds=1)
    model = ScriptedModel([plan(["R-001", "R-002"]), code(), review(), document()])

    result = run(PRD + "\nR-002: Provide an additional health check.", model, config)

    assert result["status"] in {"error", "blocked"}
    assert "R-002" in json.dumps(read_memory(config, "project_state.json"))


def test_duplicate_review_requirement_cannot_complete(config):
    config = replace(config, max_rounds=1)
    response = review()[1]
    response["requirements"].append(dict(response["requirements"][0]))
    model = ScriptedModel([plan(), code(), ("ReviewResult", response), document()])

    result = run(PRD, model, config)

    assert result["status"] in {"error", "blocked"}


def test_runtime_error_keeps_previously_unresolved_issues(config):
    config = replace(config, max_rounds=1)
    first = ScriptedModel([plan(), code(), review(False), document()])
    run(PRD, first, config)
    previous = read_memory(config, "issues.json")
    second = ScriptedModel([select("stage-1"), ("CodeProposal", RuntimeError("provider unavailable"))])

    result = run(PRD, second, replace(config, max_rounds=2))

    assert result["status"] == "error"
    current = read_memory(config, "issues.json")
    assert all(issue in current for issue in previous)
    assert "provider unavailable" in json.dumps(read_memory(config, "project_state.json"))
    assert "Return ready instead of pending." in str(second.calls[1][1])


def test_documenter_error_cannot_mark_complete(config):
    model = ScriptedModel([
        plan(),
        code(), review(), ("Documentation", RuntimeError("documentation unavailable"))
    ])

    result = run(PRD, model, config)

    assert result["status"] == "error"
    assert read_memory(config, "project_state.json")["status"] == "error"


def test_completion_is_not_persisted_before_documenter_finishes(config):
    model = ScriptedModel([plan(), code(), review(), document()])
    original = model.with_structured_output

    def inspect_documenter(schema):
        if schema.__name__ == "Documentation":
            assert read_memory(config, "project_state.json")["status"] != "complete"
        return original(schema)

    model.with_structured_output = inspect_documenter

    result = run(PRD, model, config)

    assert result["status"] == "complete"
    assert read_memory(config, "project_state.json")["event"] == "documented"


@pytest.mark.parametrize("prd", [
    "", "   ", "Build a document system.",
    "# PRD template — replace before running\nR-001: Replace with a requirement title",
])
def test_prd_without_explicit_requirements_is_rejected_before_calls(config, prd):
    model = ScriptedModel([])

    with pytest.raises(ValueError):
        run(prd, model, config)

    assert model.calls == []


@pytest.mark.parametrize("path", ["../escape.py", "/tmp/escape.py", ".env"])
def test_coder_cannot_write_outside_workspace_or_hidden_files(config, path):
    model = ScriptedModel([plan(), code(path=path)])

    result = run(PRD, model, config)

    assert result["status"] == "error"
    assert len(model.calls) == 2
    assert not (config.workspace.parent / "escape.py").exists()
    assert not (config.workspace / ".env").exists()


def test_coder_cannot_follow_directory_symlink(config, tmp_path):
    external = tmp_path / "external"
    external.mkdir()
    config.workspace.mkdir()
    (config.workspace / "linked").symlink_to(external, target_is_directory=True)
    model = ScriptedModel([plan(), code(path="linked/escape.py")])

    result = run(PRD, model, config)

    assert result["status"] == "error"
    assert not (external / "escape.py").exists()


@pytest.mark.parametrize("content", [
    '# explanation\ndef status():\n    return "ready"\n',
    '"""Module explanation."""\ndef status():\n    return "ready"\n',
    'def status():\n    """Function explanation."""\n    return "ready"\n',
    'def status():\n    """"""\n    return "ready"\n',
])
def test_python_comments_and_docstrings_are_rejected(config, content):
    model = ScriptedModel([plan(), code(content=content)])

    result = run(PRD, model, config)

    assert result["status"] == "error"
    assert not (config.workspace / "main.py").exists()


def test_python_comment_check_is_case_insensitive(config):
    model = ScriptedModel([plan(), code(content="# explanation\nx = 1\n", path="main.PY")])

    result = run(PRD, model, config)

    assert result["status"] == "error"
    assert not (config.workspace / "main.PY").exists()


def test_previous_code_validation_error_is_routed_to_coder(config):
    first = ScriptedModel([plan(), code(content="# explanation\nx = 1\n")])
    rejected = run(PRD, first, config)
    second = ScriptedModel([select("stage-1"), code(), review(), document()])

    result = run(PRD, second, config)

    assert rejected["status"] == "error"
    assert result["status"] == "complete"
    assert "Code comments are forbidden" in str(second.calls[1][1])


def test_oversized_context_is_not_silently_truncated(config):
    config = replace(config, max_context_chars=100)
    model = ScriptedModel([])

    try:
        result = run(PRD + "\n" + "Required detail " * 100, model, config)
    except ValueError:
        result = {"status": "error"}

    assert result["status"] == "error"
    assert model.calls == []


def test_stages_retry_in_order_and_documenter_notes_feed_intake(config):
    first_standing = "Status requirement passed; preserve its ready response."
    first_next_steps = ["Implement the separate health function for R-002."]
    model = ScriptedModel([
        staged_plan(),
        code('def status():\n    return "pending"\n'), review(False), document(),
        code(), review(), document(first_standing, first_next_steps),
        select(),
        code('def status():\n    return "ready"\n\ndef health():\n    return "healthy"\n'),
        review(requirement_id="R-002"), document(),
    ])

    result = run(TWO_STAGE_PRD, model, config)

    assert result["status"] == "complete"
    assert result["completed_stages"] == ["stage-1", "stage-2"]
    assert [name for name, _ in model.calls] == [
        "IntakePlan",
        "CodeProposal", "ReviewResult", "Documentation",
        "CodeProposal", "ReviewResult", "Documentation",
        "IntakeSelection", "CodeProposal", "ReviewResult", "Documentation",
    ]
    selection_context = str(model.calls[7][1])
    assert first_standing in selection_context
    assert first_next_steps[0] in selection_context
    assert "Return ready instead of pending." in str(model.calls[4][1])
    for index in (1, 2, 4, 5):
        assert payload(model.calls[index])["requirements"] == ["R-001"]
    for index in (8, 9):
        assert payload(model.calls[index])["requirements"] == ["R-002"]
    for index in (1, 4):
        assert "R-002" not in str(payload(model.calls[index])["stage_requirements"])
    assert "R-001" not in str(payload(model.calls[8])["stage_requirements"])
    for index in (1, 2, 4, 5, 8, 9):
        expected = "stage-1" if index < 8 else "stage-2"
        assert payload(model.calls[index])["active_stage"]["stage_id"] == expected
        assert "active_stage" in model.calls[index][1][0]["content"]
    assert payload(model.calls[5])["issues"][0]["requirement_id"] == "R-001"
    assert payload(model.calls[8])["completed_stages"] == ["stage-1"]
    assert payload(model.calls[9])["completed_stages"] == ["stage-1"]
    history = [json.loads(line) for line in (config.memory / "history.jsonl").read_text().splitlines()]
    assert all(entry["completed_stages"] == ["stage-1", "stage-2"] for entry in history if entry["status"] == "complete")


def test_failed_stage_limit_blocks_without_selecting_future_stage(config):
    config = replace(config, max_rounds=1)
    model = ScriptedModel([staged_plan(), code(), review(False), document()])

    result = run(TWO_STAGE_PRD, model, config)

    assert result["status"] == "blocked"
    assert result["completed_stages"] == []
    assert result["active_stage_id"] == "stage-1"
    assert [name for name, _ in model.calls] == [
        "IntakePlan", "CodeProposal", "ReviewResult", "Documentation"
    ]


def test_rerun_resumes_blocked_stage_without_replanning_completed_stage(config):
    config = replace(config, max_rounds=1)
    first = ScriptedModel([
        staged_plan(), code(), review(), document(), select(),
        code(), review(False, "R-002"), document(),
    ])
    blocked = run(TWO_STAGE_PRD, first, config)
    second = ScriptedModel([
        select(), code(), review(requirement_id="R-002"), document(),
    ])

    result = run(TWO_STAGE_PRD, second, replace(config, max_rounds=2))

    assert blocked["status"] == "blocked"
    assert blocked["completed_stages"] == ["stage-1"]
    assert result["status"] == "complete"
    assert result["completed_stages"] == ["stage-1", "stage-2"]
    assert [name for name, _ in second.calls] == [
        "IntakeSelection", "CodeProposal", "ReviewResult", "Documentation"
    ]
    assert payload(second.calls[1])["requirements"] == ["R-002"]
    assert "Return ready instead of pending." in str(second.calls[1][1])
    assert read_memory(config, "issues.json") == []


def test_rerun_resumes_current_stage_after_provider_error(config):
    first = ScriptedModel([
        staged_plan(), code(), review(), document(), select(),
        ("CodeProposal", RuntimeError("stage two provider unavailable")),
    ])
    failed = run(TWO_STAGE_PRD, first, config)
    second = ScriptedModel([
        select(), code(), review(requirement_id="R-002"), document(),
    ])

    result = run(TWO_STAGE_PRD, second, config)

    assert failed["status"] == "error"
    assert failed["active_stage_id"] == "stage-2"
    assert failed["completed_stages"] == ["stage-1"]
    assert result["status"] == "complete"
    assert [name for name, _ in second.calls] == [
        "IntakeSelection", "CodeProposal", "ReviewResult", "Documentation"
    ]
    assert payload(second.calls[1])["requirements"] == ["R-002"]
    assert "stage two provider unavailable" in str(second.calls[1][1])


def test_changed_prd_replans_without_stale_requirement_issues(config):
    first = ScriptedModel([plan(), code(), review(False), document()])
    run(PRD, first, replace(config, max_rounds=1))
    changed = "# Updated product requirements\nR-002: Provide a health function."
    second = ScriptedModel([
        plan(["R-002"]), code(), review(requirement_id="R-002"), document(),
    ])

    result = run(changed, second, config)

    assert result["status"] == "complete"
    assert payload(second.calls[1])["issues"] == []


@pytest.mark.parametrize("stages", [
    [{"stage_id": "stage-1", "title": "Missing second requirement", "requirement_ids": ["R-001"]}],
    [{"stage_id": "stage-1", "title": "Duplicate requirement", "requirement_ids": ["R-001", "R-001", "R-002"]}],
    [{"stage_id": "stage-1", "title": "Unknown requirement", "requirement_ids": ["R-001", "R-002", "R-999"]}],
    [
        {"stage_id": "stage-1", "title": "First", "requirement_ids": ["R-001"]},
        {"stage_id": "stage-1", "title": "Second", "requirement_ids": ["R-002"]},
    ],
    [{"stage_id": "", "title": "Unnamed stage", "requirement_ids": ["R-001", "R-002"]}],
])
def test_invalid_stage_plan_stops_before_coder(config, stages):
    model = ScriptedModel([("IntakePlan", {"stages": stages})])

    result = run(TWO_STAGE_PRD, model, config)

    assert result["status"] == "error"
    assert [name for name, _ in model.calls] == ["IntakePlan"]
    assert not (config.workspace / "main.py").exists()


@pytest.mark.parametrize("stage_id", ["stage-1", "stage-3", "missing"])
def test_intake_cannot_repeat_or_skip_ordered_stages(config, stage_id):
    prd = TWO_STAGE_PRD + "\nR-003: Add a document function."
    response = staged_plan()[1]
    response["stages"].append({"stage_id": "stage-3", "title": "Documents", "requirement_ids": ["R-003"]})
    model = ScriptedModel([
        ("IntakePlan", response), code(), review(), document(), select(stage_id)
    ])

    result = run(prd, model, config)

    assert result["status"] == "error"
    assert result["completed_stages"] == ["stage-1"]
    assert [name for name, _ in model.calls].count("CodeProposal") == 1


def test_exhausted_stage_cannot_reset_attempts_on_restart(config):
    limited = replace(config, max_rounds=1)
    first = ScriptedModel([plan(),code(),review(False),document()])
    run(PRD, first, limited)
    second = ScriptedModel([select('stage-1')])
    result = run(PRD, second, limited)
    assert result['status'] == 'blocked'
    assert result['stage_attempts'] == {'stage-1':1}
    assert result['issues'][0]['requirement_id'] == 'R-001'
    assert len(second.calls) == 1


def test_documenter_failure_resumes_documentation_without_recoding(config):
    first = ScriptedModel([plan(),code(),review(),('Documentation',RuntimeError('disk offline'))])
    run(PRD,first,config)
    second = ScriptedModel([select('stage-1'),document()])
    result = run(PRD,second,config)
    assert result['status'] == 'complete'
    assert result['stage_attempts'] == {'stage-1':1}
    assert result['documented_stages'] == ['stage-1']


def test_completed_stage_without_documenter_record_is_rejected(config):
    first = ScriptedModel([staged_plan(),code(),review(),document(),('IntakeSelection',RuntimeError('offline'))])
    run(TWO_STAGE_PRD,first,config)
    path = config.memory/'project_state.json'
    saved = json.loads(path.read_text())
    saved['documented_stages'] = []
    path.write_text(json.dumps(saved))
    with pytest.raises(ValueError,match='Documenter'):
        run(TWO_STAGE_PRD,ScriptedModel([]),config)


def test_updated_prd_requirement_ids_are_supported(config):
    model = ScriptedModel([plan(['FR-01']),code(),review(requirement_id='FR-01'),document()])
    assert run('# PRD\n## FR-01\nProvide status.',model,config)['status'] == 'complete'
