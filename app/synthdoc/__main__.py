import argparse
import json
import os
import sys
from pathlib import Path

import yaml
from pydantic import ValidationError

from .config import load_request, load_settings, public_data, read_yaml, sanitize
from .contracts import Request
from .decisions import Decisions
from .engine import Engine
from .fixtures import FixtureBackend, fixture_settings


def _confirmation(value):
    item=value[0] if isinstance(value,list) and len(value)==1 else value
    if not isinstance(item,dict) or item.get('status')!='confirmation_required':
        return None
    result=dict(item)
    confirmation_id=result['confirmation_id']
    fingerprint=result['fingerprint']
    result.setdefault('actions',dict(confirm=f'synthdoc confirm-count {confirmation_id} --fingerprint {fingerprint}',
                                     cancel=f'synthdoc cancel-count {confirmation_id}',
                                     status=f'synthdoc count-status {confirmation_id}'))
    return result


def _count_result(value):
    gate=_confirmation(value)
    if gate is not None:
        return gate
    if isinstance(value,list):
        return dict(status='pending_human_review' if value and all(item.get('status')=='pending_human_review' for item in value) else 'incomplete',
                    job_id=value[0].get('job_id') if value else '',documents=value)
    return value


def _html_status(value):
    if not isinstance(value,list):
        return value.get('status','incomplete')
    statuses={item.get('status') for item in value}
    return next(iter(statuses)) if len(statuses)==1 else 'incomplete'


def parser():
    root=argparse.ArgumentParser(description='Generate local synthetic documents and screenshots')
    root.add_argument('--config',type=Path,default=Path(os.environ.get('SYNTHDOC_CONFIG',str(Path(__file__).with_name('codex.yaml')))))
    commands=root.add_subparsers(dest='command',required=True)
    creator=commands.add_parser('persona-create', help='Create and preview reusable texting personas')
    creator.add_argument('--mode', choices=['randomized','custom','describe'])
    creator.add_argument('--count', type=int)
    creator.add_argument('--description', default='')
    commands.add_parser('persona-list', help='List saved reusable personas')
    show_persona=commands.add_parser('persona-show', help='Inspect a saved persona')
    show_persona.add_argument('persona_id')
    generate=commands.add_parser('generate')
    generate.add_argument('--persona', action='append', default=[], metavar='ROLE=PERSONA_ID')
    request=generate.add_mutually_exclusive_group(required=True)
    request.add_argument('--request',type=Path)
    request.add_argument('--prompt')
    orchestrate=commands.add_parser('orchestrate',help='Interpret a natural-language request and route its generation')
    orchestrate.add_argument('--prompt',required=True)
    orchestrate.add_argument('--persona',action='append',default=[],metavar='ROLE=PERSONA_ID')
    orchestrate.add_argument('--plan-only',action='store_true')
    generate_v2=commands.add_parser('generate-v2',help='Generate category-scoped PNG/PDF artifacts')
    generate_v2.add_argument('--request',type=Path,required=True)
    generate_v2.add_argument('--seed',type=int,default=0)
    generate_v2.add_argument('--persona',action='append',default=[],metavar='ROLE=PERSONA_ID')
    dataset_v2=commands.add_parser('dataset-v2',help='Generate a balanced dataset from multiple category requests')
    dataset_v2.add_argument('--plan',type=Path,required=True)
    template_v2=commands.add_parser('template-v2',help='Author a reusable versioned template with Codex')
    template_v2.add_argument('--category',required=True)
    template_v2.add_argument('--platform',required=True)
    template_v2.add_argument('--surface',choices=['mobile','desktop_app','desktop_web'],default='mobile')
    template_v2.add_argument('--brief',required=True)
    template_v2.add_argument('--catalog-root',type=Path)
    for name in ('status','resume'):
        sub=commands.add_parser(name)
        sub.add_argument('run_id')
    inspect_html=commands.add_parser('inspect-html',help='Inspect a pending HTML artifact and its reviewed files')
    inspect_html.add_argument('job_id')
    inspect_html.add_argument('artifact_id')
    resume_html=commands.add_parser('resume-html',help='Resume a saved HTML generation job')
    resume_html.add_argument('job_id')
    for name in ('confirm-count','cancel-count','count-status'):
        sub=commands.add_parser(name)
        sub.add_argument('confirmation_id')
        if name!='count-status':
            sub.add_argument('--fingerprint',required=name=='confirm-count')
    package_status=commands.add_parser('package-status',help='Inspect an exact connected package before approval')
    package_status.add_argument('package_id')
    accept_package=commands.add_parser('accept-package',help='Approve an exact connected package after human review')
    accept_package.add_argument('package_id')
    accept_package.add_argument('--fingerprint',required=True)
    accept_package.add_argument('--human-approved',action='store_true',required=True)
    for name in ('inspect','accept','reject','revise'):
        sub=commands.add_parser(name)
        sub.add_argument('document_id')
        sub.add_argument('--version',type=int,required=True)
        if name in ('reject','revise'):
            sub.add_argument('--feedback',default='' if name=='reject' else None,required=name=='revise')
    for name in ('accept-artifact','reject-artifact'):
        sub=commands.add_parser(name)
        sub.add_argument('job_id')
        sub.add_argument('artifact_id')
        if name=='reject-artifact':
            sub.add_argument('--feedback',default='')
    revise_artifact=commands.add_parser('revise-artifact')
    revise_artifact.add_argument('job_id')
    revise_artifact.add_argument('artifact_id')
    revise_artifact.add_argument('--feedback',required=True)
    revise_artifact.add_argument('--voice-guidance')
    revise_artifact.add_argument('--speaker-style',action='append',default=[])
    revise_artifact.add_argument('--speaker-profile',action='append',default=[])
    revise_artifact.add_argument('--identity-handle',action='append',default=[])
    revise_artifact.add_argument('--title')
    revise_artifact.add_argument('--generated-profile-picture',action='store_true')
    review=commands.add_parser('review')
    review.add_argument('action',choices=['list'])
    demo=commands.add_parser('demo',help='Run an offline fixture; does not measure model quality')
    demo.add_argument('--data-dir',type=Path,default=Path('data/demo'))
    return root


def main(argv=None):
    args=parser().parse_args(argv)
    engine=None
    try:
        if args.command in {'persona-create','persona-list','persona-show'}:
            from .persona_creator import library, run_creator

            settings=load_settings(args.config)
            if args.command=='persona-create':
                result=run_creator(settings, prompt=args.description, count=args.count, mode=args.mode)
            elif args.command=='persona-list':
                result=dict(personas=[dict(id=item['id'],name=item['name']) for item in library(settings)])
            else:
                matches=[item for item in library(settings) if item['id']==args.persona_id]
                if not matches:
                    raise ValueError('Unknown saved persona ID')
                result=matches[0]
        elif args.command=='demo':
            native=str(Path('.runtime/pdf/lib').resolve()) if Path('.runtime/pdf/lib').is_dir() else None
            settings=fixture_settings(args.data_dir,native)
            args.data_dir.mkdir(parents=True,exist_ok=True)
            config_path=(args.data_dir/'config.yaml').resolve()
            config_path.write_text(yaml.safe_dump(settings.model_dump(),sort_keys=False))
            engine=Engine(settings,FixtureBackend())
            run_id=engine.submit(Request(prompt='Produce an explicitly fictional offline plumbing fixture.',topic='A visit to a fictional community archive',target_words=100))
            result=engine.execute(run_id)
            result.update(fixture=True,config_path=str(config_path),message='Offline fixture only. Read the PDF before an explicit accept, reject or revise command.')
        elif args.command=='orchestrate' or (args.command=='generate' and args.prompt is not None):
            from .intent_agent import IntentAgent, IntentExecutionError

            settings=load_settings(args.config)
            try:
                plan=IntentAgent(settings).plan(args.prompt)
            except IntentExecutionError as error:
                print(json.dumps({'status':'incomplete','stage':'intent','error':sanitize(str(error))},indent=2))
                return 1
            if plan['route']=='persona_creator':
                from .persona_creator import run_creator

                if args.persona:
                    raise ValueError('--persona selects speakers for document generation, not persona creation')
                result=dict(status='planned',intent=plan) if args.command=='orchestrate' and args.plan_only else dict(
                    run_creator(settings,prompt=args.prompt,count=plan['count'],mode=plan['mode']),intent=plan)
                print(json.dumps(public_data(result),indent=2))
                return 0
            if args.persona:
                from .persona_creator import apply_saved_personas

                selected=apply_saved_personas(settings,Request.model_validate(plan['request_fields']),args.persona)
                plan['request_fields']=selected.model_dump()
                plan['request']=public_data(selected.model_dump())
            result={'intent':plan}
            if not (args.command=='orchestrate' and args.plan_only):
                if plan['route']=='html':
                    from .html_workflow import HtmlWorkflow

                    request=Request.model_validate(plan['request_fields'])
                    generation=HtmlWorkflow(settings).run_batch(request)
                    gate=_confirmation(generation)
                    if gate is not None:
                        result=dict(gate,intent=plan,route='html')
                    elif isinstance(generation,dict):
                        result=dict(generation,intent=plan,route='html')
                    else:
                        result['generation']=generation
                elif plan['route']=='pdf':
                    engine=Engine(settings)
                    request=Request.model_validate(plan['request_fields'])
                    result['generation']=engine.execute(engine.submit(request))
                else:
                    from .new_workflow import ArtifactWorkflow

                    request=Request.model_validate(plan['request_fields'])
                    generation=ArtifactWorkflow(settings).run_batch(request,require_human_review=True)
                    gate=_confirmation(generation)
                    if gate is not None:
                        result=dict(gate,intent=plan)
                    else:
                        result['generation']=generation
            if plan['route']=='html' and not (args.command=='orchestrate' and args.plan_only):
                result.setdefault('route','html')
                result['status']=_html_status(result['generation']) if 'generation' in result else result.get('status','incomplete')
            elif result.get('status')!='confirmation_required':
                result['status']='planned' if args.command=='orchestrate' and args.plan_only else 'pending_human_review' if (
                    plan['route']=='pdf' and result['generation']['run']['status']=='generation_complete'
                    or plan['route']=='artifact' and all(item['status']=='pending_human_review' for item in result['generation'])) else 'incomplete'
        elif args.command in ('confirm-count','cancel-count','count-status'):
            from .new_workflow import ArtifactWorkflow

            settings=load_settings(args.config)
            workflow=ArtifactWorkflow(settings)
            if args.command=='confirm-count':
                result=_count_result(workflow.confirm_count(args.confirmation_id,args.fingerprint))
            elif args.command=='cancel-count':
                result=workflow.cancel_count(args.confirmation_id,args.fingerprint)
            else:
                result=workflow.count_status(args.confirmation_id)
        elif args.command in ('inspect-html','resume-html'):
            from .html_workflow import HtmlWorkflow

            settings=load_settings(args.config)
            workflow=HtmlWorkflow(settings)
            result=(workflow.inspect(args.job_id,args.artifact_id) if args.command=='inspect-html' else
                    _count_result(workflow.resume(args.job_id)))
            result=dict(result,route='html')
        elif args.command in ('package-status','accept-package'):
            from .package_review import PackageReview

            settings=load_settings(args.config)
            review=PackageReview(settings)
            try:
                result=(review.status(args.package_id) if args.command=='package-status' else
                        review.accept(args.package_id,args.fingerprint,human_approved=args.human_approved))
            finally:
                review.close()
        elif args.command in ('accept-artifact','reject-artifact'):
            from .new_workflow import ArtifactWorkflow

            settings=load_settings(args.config)
            result=ArtifactWorkflow(settings).decide_artifact(
                args.job_id,args.artifact_id,'accept' if args.command=='accept-artifact' else 'reject',
                getattr(args,'feedback',''))
        elif args.command=='revise-artifact':
            from .new_workflow import ArtifactWorkflow
            from .html_workflow import HtmlWorkflow

            settings=load_settings(args.config)
            html=HtmlWorkflow(settings)
            if html.owns(args.job_id,args.artifact_id):
                if args.voice_guidance or args.speaker_style or args.speaker_profile or args.identity_handle:
                    raise ValueError('HTML revisions support feedback and title; speaker overrides are unavailable')
                result=_count_result(html.revise_artifact(args.job_id,args.artifact_id,args.feedback,title=args.title))
            else:
                styles={}
                for item in args.speaker_style:
                    if '=' not in item:
                        raise ValueError('Speaker styles must use ROLE=GUIDANCE')
                    role,guidance=item.split('=',1)
                    if role in styles:
                        raise ValueError('Speaker style roles cannot repeat')
                    styles[role]=guidance
                profiles={}
                for item in args.speaker_profile:
                    if '=' not in item or '.' not in item.split('=',1)[0]:
                        raise ValueError('Speaker profiles must use ROLE.FIELD=VALUE')
                    target,value=item.split('=',1)
                    role,field=target.split('.',1)
                    if field in profiles.get(role,{}):
                        raise ValueError('Speaker profile fields cannot repeat')
                    profiles.setdefault(role,{})[field]=value
                handles={}
                for item in args.identity_handle:
                    if '=' not in item:
                        raise ValueError('Identity handles must use ROLE=HANDLE')
                    role,value=item.split('=',1)
                    if role in handles:
                        raise ValueError('Identity handle roles cannot repeat')
                    handles[role]=value
                result=ArtifactWorkflow(settings).revise_artifact(
                    args.job_id,args.artifact_id,args.feedback,
                    speaker_styles=styles if args.speaker_style else None,
                    voice_guidance=args.voice_guidance,
                    speaker_profiles=profiles if args.speaker_profile else None,
                    identity_handles=handles if args.identity_handle else None,title=args.title,
                    generated_profile_picture=args.generated_profile_picture)
                result=_count_result(result)
        elif args.command=='generate-v2':
            from .new_workflow import ArtifactWorkflow

            settings=load_settings(args.config)
            settings.require_codex_only()
            request=load_request(args.request,compatibility=True)
            if args.persona:
                from .persona_creator import apply_saved_personas

                request=apply_saved_personas(settings,request,args.persona)
            if 'html' in request.output_formats:
                from .html_workflow import HtmlWorkflow

                documents=HtmlWorkflow(settings).run_batch(request,seed=args.seed)
                gate=_confirmation(documents)
                result=dict(gate,route='html') if gate is not None else dict(documents,route='html') if isinstance(documents,dict) else dict(route='html',status=_html_status(documents),documents=documents)
            else:
                documents=ArtifactWorkflow(settings).run_batch(request,seed=args.seed)
                gate=_confirmation(documents)
                result=gate if gate is not None else {'job_id':documents[0]['job_id'],
                        'status':'approved' if all(document['status']=='approved' for document in documents) else 'quarantined',
                        'documents':documents}
        elif args.command=='dataset-v2':
            from .dataset import run_dataset

            settings=load_settings(args.config)
            result=run_dataset(read_yaml(args.plan),settings)
            result['status']='confirmation_required' if result.get('pending_confirmations') else 'canceled' if result.get('canceled_confirmations') else 'pending_human_review' if result.get('pending_artifacts',0)>0 and result['quarantined_artifacts']==0 else 'approved' if result['quarantined_artifacts']==0 else 'quarantined'
        elif args.command=='template-v2':
            from .template_authoring import author_template
            from .new_workflow import RENDER_CATEGORIES

            settings=load_settings(args.config)
            settings.require_codex_only()
            policy=settings.profiles['balanced'].generator.normal
            spec=settings.models[policy.model]
            catalog=args.catalog_root or Path(settings.data_dir)/'templates'
            result=author_template(spec,RENDER_CATEGORIES.get(args.category,args.category),args.platform,args.brief,catalog,
                                   effort=policy.effort,surface=args.surface)
        elif args.command=='generate':
            settings=load_settings(args.config)
            request=load_request(args.request)
            if args.persona:
                from .persona_creator import apply_saved_personas

                request=apply_saved_personas(settings,request,args.persona)
            settings.check_request(request)
            if 'html' in request.output_formats:
                from .html_workflow import HtmlWorkflow

                documents=HtmlWorkflow(settings).run_batch(request)
                gate=_confirmation(documents)
                result=dict(gate,route='html') if gate is not None else dict(documents,route='html') if isinstance(documents,dict) else dict(route='html',status=_html_status(documents),documents=documents)
            elif request.category!='document':
                from .new_workflow import ArtifactWorkflow

                documents=ArtifactWorkflow(settings).run_batch(request,require_human_review=True)
                gate=_confirmation(documents)
                result=gate if gate is not None else {'job_id':documents[0]['job_id'],
                        'status':'pending_human_review' if all(document['status']=='pending_human_review' for document in documents) else 'incomplete',
                        'documents':documents}
            else:
                fixture=all(m.model.startswith('fixture:') for m in settings.models.values())
                engine=Engine(settings,FixtureBackend() if fixture else None)
                result=engine.execute(engine.submit(request))
        else:
            settings=load_settings(args.config)
            fixture=all(m.model.startswith('fixture:') for m in settings.models.values())
            engine=Engine(settings,FixtureBackend() if fixture else None)
            decisions=Decisions(engine)
            if args.command=='resume':
                result=engine.execute(args.run_id)
            elif args.command=='status':
                result=engine.status(args.run_id)
            elif args.command=='inspect':
                result=engine.store.version(args.document_id,args.version)
            elif args.command=='accept':
                result=decisions.accept(args.document_id,args.version)
            elif args.command=='reject':
                result=decisions.reject(args.document_id,args.version,args.feedback)
            elif args.command=='revise':
                result=engine.execute(decisions.revise(args.document_id,args.version,args.feedback))
            else:
                rows=engine.store.db.execute('SELECT data FROM versions ORDER BY rowid')
                versions=[json.loads(row['data']) for row in rows]
                result={'documents':[dict(document_id=v['document_id'],version=v['version'],status=v['status'],pdf_path=v.get('pdf_path')) for v in versions if v['status']=='pending_human_review']}
        print(json.dumps(public_data(result),indent=2))
        return 1 if result.get('run',{}).get('status')=='incomplete' or result.get('status') in ('quarantined','incomplete','awaiting_html_builder','awaiting_html_evaluator','awaiting_html_export') else 0
    except ValidationError as error:
        details=error.errors(include_url=False,include_input=False,include_context=False)
        print(json.dumps({'error':'Validation failed','details':public_data(details)}),file=sys.stderr)
        return 2
    except yaml.YAMLError:
        print(json.dumps({'error':'Invalid YAML syntax'}),file=sys.stderr)
        return 2
    except (ValueError,OSError,ImportError,KeyError) as error:
        print(json.dumps({'error':sanitize(str(error))}),file=sys.stderr)
        return 2
    finally:
        if engine is not None:
            engine.store.close()


if __name__=='__main__':
    raise SystemExit(main())
