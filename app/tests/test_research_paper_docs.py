import re
from pathlib import Path

import yaml

from synthdoc.contracts import Content,Request
from synthdoc.data_visuals import content_words
from synthdoc.template_selection import select_template
from synthdoc.config import Settings
from test_contracts import settings_data
from test_research_paper import paper_plan


def test_operator_request_and_content_examples_match_typed_contract(tmp_path):
    section=Path('app/CONFIGURATION.md').read_text().split('## Research paper manuscripts\n',1)[1].split('\n## ',1)[0]
    request_data,content_data=[yaml.safe_load(value) for value in re.findall(r'```yaml\n(.*?)\n```',section,re.S)]
    request=Request.model_validate(request_data)
    content=Content.model_validate(content_data,context={'layout':request.layout})
    assert request.category=='document' and request.output_formats==['pdf']
    assert content.manuscript.authors[0].affiliations==['Atrium Methods Institute']
    assert content.manuscript.sections[1].heading=='Results and limitations'
    assert len(content.manuscript.references)==1 and content_words(content,request.layout)>0
    settings=Settings.model_validate(settings_data(tmp_path))
    assert select_template(request,paper_plan('document'),settings.layouts,request.model_fields_set)['selected_layout']=='research_paper'
    automatic=request.model_copy(update={'layout':'auto','prompt':'Write a research paper about topic grouping in an invented card archive.'})
    assert select_template(automatic,paper_plan('dashboard'),settings.layouts,automatic.model_fields_set)['selected_layout']=='research_paper'


def test_readme_paper_review_commands_parse_without_execution():
    import shlex
    from synthdoc.__main__ import parser
    section=Path('README.md').read_text().split('## Research paper PDFs\n',1)[1].split('\n## ',1)[0]
    commands=re.findall(r'^\.venv/bin/synthdoc (.+)$',section,re.M)
    assert len(commands)==3
    for command in commands:
        parsed=parser().parse_args(shlex.split(command.replace('VERSION','1')))
        assert parsed.command in {'generate','inspect','revise'}
        if parsed.command!='generate':
            assert parsed.document_id=='DOCUMENT_ID' and parsed.version==1
