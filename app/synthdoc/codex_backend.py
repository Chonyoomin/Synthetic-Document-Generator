import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from langchain_core.runnables import RunnableLambda

from .config import sanitize
from .routing import Result


def strict_schema(schema):
    if isinstance(schema,list):
        return [strict_schema(value) for value in schema]
    if not isinstance(schema,dict):
        return schema
    if schema.get('type')=='object' and 'additionalProperties' in schema and not schema.get('properties'):
        return {'type':'array','items':{'type':'object','properties':{
            'key':{'type':'string'},'value':strict_schema(schema['additionalProperties'])},
            'required':['key','value'],'additionalProperties':False}}
    omitted={'default','title','minLength','maxLength','minItems','maxItems','minProperties','maxProperties','minimum','maximum','pattern','format'}
    result={}
    for key,value in schema.items():
        if key in omitted:
            continue
        if key in ('properties','$defs','definitions'):
            result[key]={name:strict_schema(item) for name,item in value.items()}
        else:
            result[key]=strict_schema(value)
    if result.get('type')=='object':
        result['additionalProperties']=False
        result['required']=list(result.get('properties',{}))
    return result


def restore_maps(value):
    if isinstance(value,list):
        if value and all(isinstance(item,dict) and set(item)=={'key','value'} for item in value):
            return {item['key']:restore_maps(item['value']) for item in value}
        return [restore_maps(item) for item in value]
    if isinstance(value,dict):
        return {key:restore_maps(item) for key,item in value.items()}
    return value


def diagnostic(text):
    text=sanitize(text)
    text=re.sub(r'\bsk-[A-Za-z0-9_-]+','[REDACTED]',text)
    text=re.sub(r'(?i)Bearer\s+\S+','Bearer [REDACTED]',text)
    return text[-2000:]


def events_from(text):
    if isinstance(text,bytes):
        text=text.decode('utf-8',errors='replace')
    events=[]
    for line in (text or '').splitlines():
        try:
            event=json.loads(line)
        except (ValueError,TypeError):
            continue
        if isinstance(event,dict):
            events.append(event)
    return events


def reported_usage(events):
    usage=[]
    for event in events:
        if event.get('type')!='turn.completed':
            continue
        value=event.get('usage') or {}
        if not all(type(value.get(key)) is int and value[key]>=0 for key in ('input_tokens','output_tokens')):
            return None
        if any(type(value.get(key,0)) is not int or value.get(key,0)<0 for key in ('cached_input_tokens','reasoning_output_tokens')):
            return None
        usage.append(value)
    if not usage:
        return None
    inputs=sum(u['input_tokens'] for u in usage)
    outputs=sum(u['output_tokens'] for u in usage)
    return dict(input_tokens=inputs,output_tokens=outputs,total_tokens=inputs+outputs,
                cached_input_tokens=sum(u.get('cached_input_tokens',0) for u in usage),
                reasoning_output_tokens=sum(u.get('reasoning_output_tokens',0) for u in usage))


class CodexBackend:
    name='codex-cli'

    def __init__(self,executable=None,timeout=None):
        self.executable=executable or os.environ.get('SYNTHDOC_CODEX_BIN','codex')
        self.timeout=float(timeout if timeout is not None else os.environ.get('SYNTHDOC_CODEX_TIMEOUT_SECONDS','180'))
        if not 0<self.timeout<=1800:
            raise ValueError('Codex timeout must be between 0 and 1800 seconds')

    def invoke(self,spec,effort,schema,messages,output_tokens):
        return RunnableLambda(self._invoke).invoke(dict(spec=spec,effort=effort,schema=schema,messages=messages,output_tokens=output_tokens))

    def _invoke(self,call):
        spec,effort,schema,messages,output_tokens=(call[key] for key in ('spec','effort','schema','messages','output_tokens'))
        executable=shutil.which(self.executable)
        if executable is None:
            raise ValueError('Codex CLI was not found. Install Codex or set SYNTHDOC_CODEX_BIN, then run codex login.')
        model=spec.model.removeprefix('codex:')
        if not spec.model.startswith('codex:') or not model or model.startswith('-'):
            raise ValueError('Codex routes require codex:MODEL_ID')
        if effort is not None and effort not in spec.efforts:
            raise ValueError('Codex route requests unsupported reasoning effort')
        metadata=dict(backend=self.name,model=model,effort=effort,requested_output_tokens=output_tokens,
                      output_limit_enforced=False,output_limit_policy='Prompt guidance and post-response byte guard; Codex CLI exposes no verified hard output-token cap',
                      usage_source='codex exec turn.completed',worker_mode='read-only isolated text generation')
        prompt='Act as a text-generation backend. Use no tools, do not inspect files, and do not change the environment. Return only JSON matching the supplied output schema. '
        prompt+=f'Keep the final response within {output_tokens} output tokens. Follow the role messages below.\n'
        prompt+=json.dumps(messages,ensure_ascii=False,separators=(',',':'))
        with tempfile.TemporaryDirectory(prefix='synthdoc-codex-') as temporary:
            directory=Path(temporary).resolve()
            schema_path=directory/'schema.json'
            output_path=directory/'result.json'
            schema_path.write_text(json.dumps(strict_schema(schema.model_json_schema())))
            command=[executable,'exec','--ignore-user-config','--ephemeral','--skip-git-repo-check',
                     '--sandbox','read-only','--cd',str(directory),'--json','--color','never',
                     '--model',model,'--output-schema',str(schema_path),'--output-last-message',str(output_path),
                     '-c','approval_policy="never"','-c','web_search="disabled"','-c','project_doc_max_bytes=0']
            for feature in ('shell_tool','apps','browser_use','computer_use','view_image','multi_agent'):
                command.extend(['--disable',feature])
            if effort is not None:
                command.extend(['-c','model_reasoning_effort='+json.dumps(effort)])
            command.append('-')
            try:
                response=subprocess.run(command,input=prompt,text=True,capture_output=True,
                                        cwd=directory,timeout=self.timeout,check=False)
            except subprocess.TimeoutExpired as error:
                return Result(None,reported_usage(events_from(error.stdout)),f'Codex timed out after {self.timeout:g} seconds; no fixture was substituted',metadata)
            events=events_from(response.stdout)
            usage=reported_usage(events)
            if response.returncode:
                errors=[e.get('error') or e.get('message') for e in events if e.get('type') in ('turn.failed','error')]
                detail=json.dumps(errors[-1]) if errors else response.stderr
                return Result(None,usage,f'Codex exited with status {response.returncode}: '+diagnostic(detail),metadata)
            if not output_path.is_file():
                return Result(None,usage,'Codex returned no final structured response',metadata)
            if output_path.stat().st_size>min(1_000_000,output_tokens*16):
                return Result(None,usage,'Codex final response exceeded the configured byte guard',metadata)
            try:
                data=json.loads(output_path.read_text())
            except (ValueError,UnicodeError):
                return Result(None,usage,'Codex returned invalid JSON',metadata)
            return Result(restore_maps(data),usage,metadata=metadata)
