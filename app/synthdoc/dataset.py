import hashlib
import json
import os
import re
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import Field

from .config import public_data
from .contracts import Contract, parse_category_request
from .new_workflow import ArtifactWorkflow
from .phone_profiles import materialize_request_version
from .storage import Store


class DatasetPlan(Contract):
    dataset_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    requests: list[dict] = Field(min_length=1, max_length=100)
    parallel_workers: int = Field(default=1, ge=1, le=8)
    seed: int = 0


def _counts(requests, results, key):
    requested = Counter()
    actual = Counter()
    for request in requests:
        values = request.output_formats if key == 'output_formats' else [request.visual_parameters.theme if key == 'theme' else getattr(request, key)]
        for value in values:
            requested[str(value)] += request.quantity
    for result in results:
        if result['status'] != 'approved':
            continue
        request = result['request']
        values = request['output_formats'] if key == 'output_formats' else [request['visual_parameters']['theme'] if key == 'theme' else request[key]]
        for value in values:
            actual[str(value)] += 1
    return {'requested': dict(requested), 'approved': dict(actual)}


def run_dataset(plan, settings, workflow_factory=ArtifactWorkflow):
    plan = DatasetPlan.model_validate(plan)
    settings.require_codex_only()
    requests = []
    for index, item in enumerate(plan.requests, 1):
        parsed = parse_category_request(materialize_request_version(item, compatibility=True))
        settings.check_request(parsed)
        job_id = parsed.job_id or f'{plan.dataset_id}_{index:03d}'
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', job_id):
            raise ValueError('Dataset job ID is invalid')
        requests.append(parsed.model_copy(update={'job_id': job_id}))
    ids = [request.job_id for request in requests]
    if len(ids) != len(set(ids)):
        raise ValueError('Dataset job IDs must be unique')
    data_root = Path(settings.data_dir).absolute()
    dataset_root = data_root / 'datasets'
    target = dataset_root / f'{plan.dataset_id}.json'
    if any(path.is_symlink() for path in (data_root, *data_root.parents, dataset_root, target)):
        raise ValueError('Dataset output cannot use symlinks')
    dataset_root.mkdir(parents=True, exist_ok=True)
    signature = hashlib.sha256(json.dumps([request.model_dump() for request in requests],
                                       sort_keys=True).encode()).hexdigest()
    if target.exists():
        previous = json.loads(target.read_text(encoding='utf-8'))
        if previous.get('request_sha256') != signature:
            raise ValueError('Existing dataset ID belongs to a different request')

    workflows = [workflow_factory(settings) for request in requests]
    confirmations = [workflow.preflight_batch(request, seed=plan.seed + index)
                     if hasattr(workflow, 'preflight_batch') else None
                     for index, (request, workflow) in enumerate(zip(requests, workflows), 1)]

    def execute(pair):
        index, request = pair
        options = dict(seed=plan.seed + index)
        if confirmations[index - 1] is not None:
            options['confirmation_id'] = confirmations[index - 1]['confirmation_id']
        return workflows[index - 1].run_batch(request, **options)

    if any(record is not None and record['status'] != 'confirmed' for record in confirmations):
        results = [record for record in confirmations if record is not None and record['status'] != 'confirmed']
    else:
        if plan.parallel_workers > 1:
            database = data_root / 'system.sqlite'
            if database.is_symlink():
                raise ValueError('Database path cannot be a symlink')
            store = Store(database)
            store.close()
        with ThreadPoolExecutor(max_workers=plan.parallel_workers) as executor:
            groups = list(executor.map(execute, enumerate(requests, 1)))
        results = [result for group in groups for result in group]
    distribution = {key: _counts(requests, results, key)
                    for key in ('category', 'platform', 'output_formats', 'language', 'theme', 'severity')}
    manifest = dict(dataset_id=plan.dataset_id, request_sha256=signature,
                    requested_artifacts=sum(request.quantity for request in requests),
                    approved_artifacts=sum(result['status'] == 'approved' for result in results),
                    pending_artifacts=sum(result['status']=='pending_human_review' for result in results),
                    quarantined_artifacts=sum(result['status'] not in {'approved', 'pending_human_review', 'confirmation_required', 'canceled'} for result in results),
                    pending_confirmations=[result for result in results if result['status']=='confirmation_required'],
                    canceled_confirmations=[result for result in results if result['status']=='canceled'],
                    parallel_workers=plan.parallel_workers, distribution=distribution,
                    artifacts=[dict(job_id=result['job_id'], artifact_id=result['artifact_id'],
                                    status=result['status'], outputs=result['artifacts'],
                                    ground_truth_path=result['ground_truth_path']) for result in results])
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=dataset_root, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(public_data(manifest), indent=2) + '\n')
        os.replace(temporary, target)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    return dict(manifest, manifest_path=str(target.resolve()))
