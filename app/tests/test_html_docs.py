import re
import shlex
from pathlib import Path

from synthdoc.__main__ import parser
from synthdoc.config import load_request
from synthdoc.rendering import TemplateRegistry


def test_html_operator_examples_preserve_formats_and_phone_contract():
    expected={'html-desktop.yaml':['html','png'],'html-pdf-view.yaml':['pdf','html'],'html-phone.yaml':['html','png']}
    for name,formats in expected.items():
        request=load_request(Path('app/examples')/name)
        assert request.output_formats==formats
        if name=='html-phone.yaml':
            assert request.request_version==2 and request.visual_parameters.device_profile=='android_gesture'
            assert request.message_count.minimum==request.message_count.maximum==12
        else:
            spec=TemplateRegistry().resolve(request.category,request.platform,request.visual_parameters.surface)
            assert all(value in spec.supported_formats for value in formats)


def test_html_readme_commands_parse_without_generation_or_approval():
    section=Path('README.md').read_text().split('## Standalone HTML exports\n',1)[1].split('\n## ',1)[0]
    commands=re.findall(r'^(?:PLAYWRIGHT_BROWSERS_PATH=\S+ )?\.venv/bin/synthdoc (.+)$',section,re.M)
    assert len(commands)==9
    for command in commands:
        args=parser().parse_args(shlex.split(command))
        assert args.command in {'generate','accept-artifact','reject-artifact','revise-artifact','package-status','accept-package'}
        if args.command=='generate' and args.request:assert args.request.is_file()
        if args.command=='accept-package':assert args.human_approved and args.fingerprint=='HASH'


def test_operator_guidance_keeps_html_review_and_storage_scope_explicit():
    text=Path('app/CONFIGURATION.md').read_text().split('## Standalone HTML export\n',1)[1]
    for value in ['pending_human_review','capture-set','conversation.html','accepted_dir/','output_dir/','package-status','--fingerprint','PDF-only','PNG plus optional HTML']:
        assert value in text
    assert 'does not create a connected package' in text
    assert 'output_dir/JOB_ID_ARTIFACT_ID/' in text
    assert 'quarantined and needs a new revision' in text
