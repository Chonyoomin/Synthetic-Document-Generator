import fcntl
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .contracts import Request
from .config import public_data
from .pdf import digest, validate_pdf
from .presentation_policy import validate_requested_presentation
from .presentation_versions import record_policy_conflict
from .temporal_context import validate_prompt_time


class Decisions:
    def __init__(self, engine):
        self.engine=engine
        self.store=engine.store
        self.settings=engine.settings

    @contextmanager
    def lock(self,document_id):
        version_id=''.join(c for c in document_id if c.isalnum())
        if version_id!=document_id or not document_id:
            raise ValueError('Invalid document ID')
        with (Path(self.settings.data_dir)/(document_id+'.approval.lock')).open('a') as stream:
            fcntl.flock(stream,fcntl.LOCK_EX)
            yield

    def accept(self,document_id,number):
        with self.lock(document_id):
            version=self.store.version(document_id,number)
            if version.get('package_id') or self.store.member_package(document_id=document_id,version=number):
                raise ValueError('This member requires accept-package with its reviewed package fingerprint')
            if version['status']=='accepted':
                path=Path(version['decision']['accepted_path'])
                if not path.is_file() or digest(path)!=version['pdf_hash']:
                    raise ValueError('Accepted PDF is missing or changed')
                return self.publish_output(version)
            if version['status'] not in ('pending_human_review','approval_in_progress') or version['phase']!='rendered':
                raise ValueError('Only a completed PDF pending human review can be accepted')
            destination=Path(self.settings.accepted_dir).resolve()/f'{document_id}__{number}.pdf'
            source=Path(version['pdf_path'])
            if version['status']=='approval_in_progress':
                if str(destination)!=version['approval_destination']:
                    raise ValueError('Recover approval with its original accepted-folder configuration')
            else:
                if not source.is_file() or digest(source)!=version['pdf_hash']:
                    raise ValueError('PDF is missing or changed since generation')
                validate_pdf(source,version)
                self.store.update_version(document_id,number,status='approval_in_progress',approval_destination=str(destination))
            temporary=None
            try:
                if destination.exists():
                    if destination.is_symlink() or digest(destination)!=version['pdf_hash']:
                        raise ValueError('Accepted destination already contains different bytes')
                else:
                    if not source.is_file() or digest(source)!=version['pdf_hash']:
                        raise ValueError('Original PDF is missing or changed; approval remains recoverable')
                    with tempfile.NamedTemporaryFile(dir=destination.parent,prefix='.staging-',delete=False) as stream:
                        temporary=Path(stream.name)
                        with source.open('rb') as original:
                            shutil.copyfileobj(original,stream)
                        stream.flush()
                        os.fsync(stream.fileno())
                    if digest(temporary)!=version['pdf_hash']:
                        raise ValueError('PDF changed while acceptance was being committed')
                    os.link(temporary,destination)
                validate_pdf(destination,version)
                accepted=self.store.commit_decision(document_id,number,'accept',accepted_path=str(destination))
                return self.publish_output(accepted)
            finally:
                if temporary:
                    temporary.unlink(missing_ok=True)

    def publish_output(self,version):
        if version.get('package_id') or self.store.member_package(document_id=version['document_id'],version=version['version']):
            raise ValueError('Package output publication uses the package gate, not a flat member output')
        if version['status']!='accepted' or version.get('decision',{}).get('action')!='accept':
            raise ValueError('Only a human-accepted document can be published to output')
        if not self.settings.output_dir:
            return version
        source=Path(version['decision']['accepted_path'])
        if source.is_symlink() or not source.is_file() or digest(source)!=version['pdf_hash']:
            raise ValueError('Accepted PDF is missing or changed')
        validate_pdf(source,version)
        directory=Path(self.settings.output_dir).absolute()
        if any(path.is_symlink() for path in (directory,*directory.parents)):
            raise ValueError('Output symlinks are not supported')
        directory.mkdir(parents=True,exist_ok=True)
        destination=directory/f"{version['document_id']}__{version['version']}.pdf"
        temporary=None
        try:
            if destination.exists() or destination.is_symlink():
                if destination.is_symlink() or not destination.is_file() or digest(destination)!=version['pdf_hash']:
                    raise ValueError('Output destination already contains different bytes')
            else:
                with tempfile.NamedTemporaryFile(dir=directory,prefix='.staging-',delete=False) as stream:
                    temporary=Path(stream.name)
                    with source.open('rb') as original:
                        shutil.copyfileobj(original,stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                if digest(temporary)!=version['pdf_hash']:
                    raise ValueError('Accepted PDF changed during output publication')
                os.link(temporary,destination)
            validate_pdf(destination,version)
            result=version if version.get('output_path')==str(destination.resolve()) else self.store.update_version(version['document_id'],version['version'],output_path=str(destination.resolve()))
            previous=self.store.events(version['run_id'],'accepted_output_published')
            if not any(event['document_id']==version['document_id'] and event['version']==version['version'] and event['output_path']==str(destination.resolve()) for event in previous):
                self.store.event('accepted_output_published',version['run_id'],document_id=version['document_id'],version=version['version'],output_path=str(destination.resolve()),pdf_hash=version['pdf_hash'])
            return result
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    def reject(self,document_id,number,feedback=''):
        with self.lock(document_id):
            version=self.store.version(document_id,number)
            package_id=version.get('package_id') or self.store.member_package(document_id=document_id,version=number)
            if package_id:
                from .package_review import PackageReview
                with PackageReview(self.settings) as review:
                    return review.reject_member(package_id,document_id=document_id,version=number,feedback=feedback)
            if version['status']=='rejected':
                return version
            if version['status']!='pending_human_review':
                raise ValueError('Only a completed pending PDF can be rejected')
            return self.store.commit_decision(document_id,number,'reject',feedback=feedback)

    def revise(self,document_id,number,feedback):
        if not feedback.strip():
            raise ValueError('Revision requires nonempty feedback')
        with self.lock(document_id):
            original=self.store.version(document_id,number)
            if original['status'] not in ('pending_human_review','accepted','rejected'):
                raise ValueError('Read a completed PDF before requesting revision')
            package_id=original.get('package_id') or self.store.member_package(document_id=document_id,version=number)
            binding=None
            if package_id:
                from .package_review import PackageReview
                with PackageReview(self.settings) as review:
                    binding=review.revision_binding(package_id,document_id=document_id,version=number)
            request=Request.model_validate(dict(self.store.run(original['run_id'])['request'], quantity=1,package_connected=None,
                                                presentation_policy_version=2))
            self.settings.check_request(request)
            prior=(original.get('content') or {}).get('time_presentation')
            try:
                feedback_request=request.model_copy(update={'prompt':feedback})
                validate_requested_presentation(feedback_request)
                validate_prompt_time(feedback_request)
                time_context=self.engine.time_context(request,prior)
            except ValueError as error:
                record_policy_conflict(self.settings.data_dir,request,error,'normal_pdf_revision_feedback',source=f'{document_id}:{number}')
                raise
            run=self.store.create_run(public_data(request.model_dump()),public_data(self.settings.model_dump()),parent={'document_id':document_id,'version':number,'run_id':original['run_id'],'feedback':feedback})
            run=self.store.update_run(run['id'],time_presentation=time_context)
            if original.get('template_selection'):
                run=self.store.update_run(run['id'],template_selection=original['template_selection'])
            self.engine.prepare_versions(run)
            version=self.store.versions(run['id'])[0]
            if binding:
                self.store.update_run(run['id'],package_revision=binding)
                self.store.update_version(version['document_id'],version['version'],package_id=package_id)
            self.store.event('revision_requested',original['run_id'],document_id=document_id,version=number,
                             next_version=version['version'],next_run_id=run['id'],feedback=feedback)
            return run['id']
