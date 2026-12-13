import json
from pathlib import Path

import pytest

from synthdoc.config import load_settings
from synthdoc.dataset import run_dataset


def settings_for(tmp_path):
    settings = load_settings(Path('app/synthdoc/codex.yaml'))
    settings.data_dir = str(tmp_path / 'data')
    settings.accepted_dir = str(tmp_path / 'accepted')
    return settings


def test_dataset_manifest_tracks_requested_and_approved_distribution(tmp_path):
    settings = settings_for(tmp_path)

    class FakeWorkflow:
        def __init__(self, settings):
            pass

        def run_batch(self, request, seed=0):
            return [dict(job_id=request.job_id, artifact_id=f'ART_{index:06d}',
                         status='approved' if index == 1 else 'quarantined',
                         request=request.model_dump(), artifacts=[],
                         ground_truth_path=f'/tmp/{request.job_id}/{index}.json')
                    for index in range(1, request.quantity + 1)]

    plan = dict(dataset_id='DATASET_A', parallel_workers=2, requests=[
        dict(category='visual_text', prompt='Invented sign', quantity=2),
        dict(category='medical', prompt='Fictional record', quantity=1),
    ])
    result = run_dataset(plan, settings, FakeWorkflow)

    assert result['requested_artifacts'] == 3
    assert result['approved_artifacts'] == 2
    assert result['quarantined_artifacts'] == 1
    assert result['distribution']['category']['requested'] == {'visual_text': 2, 'medical': 1}
    assert result['distribution']['category']['approved'] == {'visual_text': 1, 'medical': 1}
    assert result['distribution']['output_formats']['requested'] == {'png': 2, 'pdf': 1}
    assert json.loads(Path(result['manifest_path']).read_text())['request_sha256'] == result['request_sha256']


def test_dataset_id_cannot_rebind_to_changed_requests(tmp_path):
    settings = settings_for(tmp_path)

    class FakeWorkflow:
        def __init__(self, settings):
            pass

        def run_batch(self, request, seed=0):
            return [dict(job_id=request.job_id, artifact_id='ART_000001', status='approved',
                         request=request.model_dump(), artifacts=[], ground_truth_path='ground.json')]

    plan = dict(dataset_id='DATASET_B', requests=[dict(category='visual_text', prompt='First')])
    run_dataset(plan, settings, FakeWorkflow)
    changed = dict(dataset_id='DATASET_B', requests=[dict(category='visual_text', prompt='Changed')])

    with pytest.raises(ValueError, match='different request'):
        run_dataset(changed, settings, FakeWorkflow)


def test_parallel_jobs_write_distinct_artifacts_to_one_sqlite_store(tmp_path, monkeypatch):
    from helpers import FakeBackend
    from synthdoc.new_workflow import ArtifactWorkflow
    from test_new_workflow import fixture_renderer

    settings = settings_for(tmp_path)
    plan = dict(dataset_id='DATASET_PARALLEL', parallel_workers=2, requests=[
        dict(category='document', topic='First fictional report', target_words=80),
        dict(category='document', topic='Second fictional report', target_words=80),
    ])

    import sqlite3
    import synthdoc.dataset as dataset_module

    executor = dataset_module.ThreadPoolExecutor
    def initialized_executor(*args, **kwargs):
        database = Path(settings.data_dir) / 'system.sqlite'
        assert database.is_file()
        with sqlite3.connect(database) as connection:
            assert connection.execute('PRAGMA journal_mode').fetchone()[0] == 'wal'
            assert all(connection.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == 0
                       for table in ('runs', 'versions', 'events', 'jobs'))
        return executor(*args, **kwargs)
    monkeypatch.setattr(dataset_module, 'ThreadPoolExecutor', initialized_executor)
    result = run_dataset(plan, settings, lambda value: ArtifactWorkflow(value, FakeBackend(), fixture_renderer))

    assert result['approved_artifacts'] == 2
    assert result['quarantined_artifacts'] == 0
    assert all(Path(item['ground_truth_path']).is_file() for item in result['artifacts'])
