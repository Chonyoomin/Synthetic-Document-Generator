import os
import re
from pathlib import Path

import yaml
from pydantic import Field, model_validator

from .contracts import Contract, Request, parse_category_request
from .phone_profiles import materialize_request_version


class UniqueLoader(yaml.SafeLoader):
    pass


def mapping(loader, node):
    result = {}
    for key_node,value_node in node.value:
        key = loader.construct_object(key_node)
        if not isinstance(key,str):
            raise ValueError('YAML field names must be strings')
        if key in result:
            raise ValueError('Duplicate YAML field')
        result[key] = loader.construct_object(value_node)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,mapping)


def read_yaml(path):
    path = Path(path)
    if path.stat().st_size > 1_000_000:
        raise ValueError('YAML input exceeds one megabyte')
    data = yaml.load(path.read_text(),Loader=UniqueLoader)
    if not isinstance(data,dict):
        raise ValueError('YAML must contain a mapping')
    return data


def sanitize(value):
    text = str(value)
    for key, secret in os.environ.items():
        if re.search(r'(API_KEY|TOKEN|SECRET|PASSWORD)$',key,re.I) and len(secret)>=6:
            text = text.replace(secret,'[REDACTED]')
    return text


def public_data(data):
    if isinstance(data,dict):
        return {sanitize(key):public_data(value) for key,value in data.items()}
    if isinstance(data,(list,tuple)):
        return [public_data(value) for value in data]
    return sanitize(data) if isinstance(data,str) else data


class ModelSpec(Contract):
    model: str = Field(min_length=3)
    efforts: list[str] = Field(default_factory=list)
    effort_parameter: str = 'reasoning_effort'
    context_tokens: int = Field(default=64000,ge=100)
    output_tokens: int = Field(default=4096,ge=1)
    output_parameter: str = 'max_tokens'
    input_cost_per_million: float | None = Field(default=None,ge=0)
    output_cost_per_million: float | None = Field(default=None,ge=0)

    @model_validator(mode='after')
    def capabilities(self):
        if ':' not in self.model or self.output_tokens >= self.context_tokens:
            raise ValueError('Model requires provider:model and output below context limit')
        if self.effort_parameter not in ('reasoning_effort','reasoning'):
            raise ValueError('Unsupported effort parameter')
        if self.output_parameter not in ('max_tokens','max_completion_tokens','max_output_tokens'):
            raise ValueError('Unsupported output parameter')
        return self


class Choice(Contract):
    model: str
    effort: str | None = None


class StagePolicy(Contract):
    normal: Choice
    escalated: Choice


class Profile(Contract):
    planner: StagePolicy
    generator: StagePolicy
    reviewer: StagePolicy


class Limits(Contract):
    batch_size: int = Field(default=10,ge=1)
    max_words: int = Field(default=5000,ge=1)
    token_budget: int = Field(default=300000,ge=1)
    context_chars: int = Field(default=100000,ge=100)
    attempts: int = Field(default=3,ge=1)
    call_attempts: int = Field(default=2,ge=1)
    render_attempts: int = Field(default=2,ge=1)
    max_captures: int = Field(default=24, ge=1, le=100)
    complex_words: int = Field(default=1500,ge=1)
    word_tolerance: float = Field(default=.3,ge=0,le=1)


class EvaluationSettings(Contract):
    semantic_sample_rate: float = Field(default=.10, ge=0, le=1)
    acceptance_threshold: int = Field(default=90, ge=0, le=100)


class Settings(Contract):
    config_version: int = 1
    data_dir: str = 'data'
    accepted_dir: str = 'data/accepted'
    output_dir: str | None = None
    templates_dir: str | None = None
    native_library_dir: str | None = None
    content_policy: str = ''
    visible_synthetic_marker: bool = False
    layouts: dict[str,str] = Field(default_factory=lambda: {'narrative':'narrative.html','document':'document.html',
                                                          'research_paper':'research_paper.html','data_table':'data_table.html','chart_report':'chart_report.html','dashboard':'dashboard.html'})
    models: dict[str,ModelSpec]
    profiles: dict[str,Profile]
    limits: Limits = Field(default_factory=Limits)
    evaluation: EvaluationSettings = Field(default_factory=EvaluationSettings)

    @model_validator(mode='after')
    def validate_settings(self):
        if self.config_version != 1 or not self.models or not self.profiles or not self.layouts:
            raise ValueError('Configuration version, model catalog, profiles and layouts are required')
        if self.visible_synthetic_marker:
            raise ValueError('Visible synthetic markers are disabled for future generation')
        for name in self.layouts.values():
            if Path(name).is_absolute() or '..' in Path(name).parts:
                raise ValueError('Templates must be relative to the template directory')
        if 'auto' in self.layouts:
            raise ValueError('auto is a selection mode, not a registered template')
        data, accepted = Path(self.data_dir).resolve(),Path(self.accepted_dir).resolve()
        if data==accepted or accepted in data.parents:
            raise ValueError('Accepted PDFs must have a separate directory')
        if self.output_dir is not None:
            if not self.output_dir:
                raise ValueError('Output directory must be nonempty')
            output=Path(self.output_dir).resolve()
            drafts=data/'drafts'
            if output==data or output in data.parents or output==drafts or output in drafts.parents or drafts in output.parents:
                raise ValueError('Output cannot overlap drafts or contain the data store')
        for profile in self.profiles.values():
            for stage in ('planner','generator','reviewer'):
                policy = getattr(profile,stage)
                for choice in (policy.normal,policy.escalated):
                    if choice.model not in self.models:
                        raise ValueError('Routing policy references an unknown model alias')
                    if choice.effort is not None and choice.effort not in self.models[choice.model].efforts:
                        raise ValueError('Routing policy requests unsupported effort')
        return self

    def check_request(self, request: Request):
        if request.capture_count and request.capture_count > self.limits.max_captures:
            raise ValueError(f'capture_count exceeds configured maximum {self.limits.max_captures}')
        if request.category != 'document':
            parse_category_request(request)
        if request.quantity > self.limits.batch_size or request.target_words > self.limits.max_words:
            raise ValueError('Request exceeds configured quantity or length limits')
        if (request.layout!='auto' and request.layout not in self.layouts) or request.routing_profile not in self.profiles:
            raise ValueError('Unknown layout or routing profile')
        policy=self.profiles[request.routing_profile].generator
        capacity=max(self.models[c.model].output_tokens for c in (policy.normal,policy.escalated))
        if request.target_words*3+1024>capacity:
            raise ValueError('Requested length exceeds configured generator output capacity')
        from faker import Faker

        Faker(request.faker.locale)
        return request

    def require_codex_only(self):
        other=[alias for alias,spec in self.models.items() if not spec.model.startswith('codex:')]
        if other:
            raise ValueError(f'Codex is the sole supported live LLM; unsupported model aliases: {other}')
        return self

    def prepare(self):
        for value in (self.data_dir,self.accepted_dir,*([self.output_dir] if self.output_dir else [])):
            original=Path(value).absolute()
            if any(p.is_symlink() for p in (original,*original.parents)):
                raise ValueError('Storage symlinks are not supported')
        data = Path(self.data_dir).resolve()
        accepted = Path(self.accepted_dir).resolve()
        drafts = data/'drafts'
        if accepted==drafts or accepted in drafts.parents or drafts in accepted.parents:
            raise ValueError('Accepted and draft directories cannot overlap')
        for directory in (data,drafts,accepted,*([Path(self.output_dir).resolve()] if self.output_dir else [])):
            if any(p.is_symlink() for p in (directory,*directory.parents)):
                raise ValueError('Storage symlinks are not supported')
            directory.mkdir(parents=True,exist_ok=True)
            import tempfile

            with tempfile.TemporaryFile(dir=directory):
                pass


def load_settings(path):
    return Settings.model_validate(read_yaml(path))


def load_request(path=None, prompt=None, compatibility=False):
    if (path is None)==(prompt is None):
        raise ValueError('Provide exactly one YAML request or prompt')
    if path is not None:
        data=read_yaml(path)
        data = materialize_request_version(data, compatibility=compatibility)
        return parse_category_request(data) if 'category' in data else Request.model_validate(data)
    return Request(prompt=prompt)
