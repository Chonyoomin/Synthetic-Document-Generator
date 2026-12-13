import copy
import re
from pathlib import Path

import pytest
from pypdf import PdfReader,PdfWriter

from research_paper_helpers import build_paper,extended_manuscript
from synthdoc.pdf import content_hash,digest,manuscript_pdf_values,manuscript_text_key,validate_pdf


@pytest.fixture(scope='module')
def rendered(tmp_path_factory):
    engine,version=build_paper(tmp_path_factory.mktemp('paper-pdf'))
    assert version['status']=='pending_human_review',version['issues']
    yield engine,version
    engine.store.close()


def test_compact_paper_is_complete_serif_pending_and_metadata_free(rendered):
    engine,version=rendered
    reader=PdfReader(version['pdf_path'])
    assert len(reader.pages)==1
    assert dict(reader.metadata)=={'/Title':version['content']['title']}
    assert '/Metadata' not in reader.trailer['/Root']
    assert version['provenance_location']=='internal' and version['content_sha256']==content_hash(version)
    assert digest(version['pdf_path'])==version['pdf_hash']
    text=' '.join(page.extract_text() for page in reader.pages)
    assert 'Abstract' in text and 'Keywords:' in text and 'References' in text
    assert '[1]' in text and '[2]' in text
    assert '1Methods' in manuscript_text_key(text)
    assert not re.search(r'arxiv|synthetic|fictional|PERSON_|DocumentID',text,re.I)
    fonts=[str(font.get_object()['/BaseFont']) for page in reader.pages for font in page['/Resources']['/Font'].get_object().values()]
    assert all('Times' in name or 'LiberationSerif' in name for name in fonts),fonts
    assert validate_pdf(Path(version['pdf_path']),version)==1
    assert not list(Path(engine.settings.accepted_dir).rglob('*'))
    assert not engine.store.events(version['run_id'],'decision')


@pytest.mark.parametrize('field',['author','affiliation','abstract','keyword','heading','paragraph','reference'])
def test_missing_manuscript_value_fails_actual_pdf_validation(rendered,field):
    _,original=rendered
    value=copy.deepcopy(original);paper=value['content']['manuscript']
    replacement='Unprinted manuscript component'
    if field=='author':paper['authors'][0]['name']=replacement
    if field=='affiliation':paper['authors'][0]['affiliations'][0]=replacement
    if field=='abstract':paper['abstract']=replacement
    if field=='keyword':paper['keywords'][0]=replacement
    if field=='heading':paper['sections'][0]['heading']=replacement
    if field=='paragraph':paper['sections'][0]['paragraphs'][0]=replacement
    if field=='reference':paper['references'][0]=replacement
    value['content_sha256']=content_hash(value)
    with pytest.raises(ValueError,match='missing expected content'):
        validate_pdf(Path(original['pdf_path']),value)


@pytest.mark.parametrize('field',['authors','sections','references'])
def test_changed_manuscript_order_fails_actual_pdf_validation(rendered,field):
    _,original=rendered
    value=copy.deepcopy(original)
    value['content']['manuscript'][field].reverse()
    value['content_sha256']=content_hash(value)
    with pytest.raises(ValueError,match='order changed'):
        validate_pdf(Path(original['pdf_path']),value)


def test_repeated_affiliation_is_required_for_each_author(rendered):
    _,original=rendered
    value=copy.deepcopy(original)
    value['content']['manuscript']['authors'][1]['affiliations']=[value['content']['manuscript']['authors'][0]['affiliations'][0]]
    value['content_sha256']=content_hash(value)
    with pytest.raises(ValueError,match='missing expected content'):
        validate_pdf(Path(original['pdf_path']),value)


def test_long_paper_preserves_every_value_in_order_across_pages(tmp_path):
    engine,version=build_paper(tmp_path,extended_manuscript())
    assert version['status']=='pending_human_review',version['issues']
    reader=PdfReader(version['pdf_path'])
    assert len(reader.pages)>=2
    text=[]
    for index,page in enumerate(reader.pages,1):
        extracted=page.extract_text()
        assert f'{index}/{len(reader.pages)}' in manuscript_text_key(extracted)
        text.append(re.sub(rf'\n{index}\s*/\s*{len(reader.pages)}\s*$', '',extracted))
    remaining=manuscript_text_key(' '.join(text))
    for expected in manuscript_pdf_values(version['content']):
        key=manuscript_text_key(expected)
        position=remaining.find(key)
        assert position>=0,expected
        remaining=remaining[position+len(key):]
    assert validate_pdf(Path(version['pdf_path']),version)==len(reader.pages)
    assert not list(Path(engine.settings.accepted_dir).rglob('*'))
    engine.store.close()


@pytest.mark.parametrize('claim',['arXiv:2511.12345v1','arXiv:hep-th/9901001','Submitted to arXiv','Available on arXiv','https://arxiv.org/abs/2511.12345'])
def test_arxiv_identity_and_submission_claims_cannot_render(tmp_path,claim):
    value=extended_manuscript();value['manuscript']['references'][0]=claim
    engine,version=build_paper(tmp_path,value)
    assert version['status']=='failed'
    assert 'arXiv' in str(version['issues'])
    assert not list(Path(engine.settings.data_dir).rglob('document.pdf'))
    assert not list(Path(engine.settings.accepted_dir).rglob('*'))
    engine.store.close()


def test_manuscript_metadata_tampering_is_rejected(rendered,tmp_path):
    _,version=rendered
    target=tmp_path/'changed.pdf'
    writer=PdfWriter(clone_from=version['pdf_path'])
    writer.add_metadata({'/Producer':'Generator'})
    writer.write(target)
    with pytest.raises(ValueError,match='embedded generation metadata'):
        validate_pdf(target,version)


def test_optional_keywords_can_be_omitted(tmp_path):
    value=extended_manuscript();value['manuscript']['keywords']=[]
    engine,version=build_paper(tmp_path,value)
    assert version['status']=='pending_human_review',version['issues']
    assert 'Keywords:' not in ''.join(page.extract_text() for page in PdfReader(version['pdf_path']).pages)
    engine.store.close()


@pytest.mark.parametrize('style',["body { transform: translateX(-400px); }", "body { transform: translateX(140px); }", ".paper-section { transform: scale(1.5); }", "h1 { transform: rotate(8deg); }", ".paper-section { position: absolute; top: 0; }"])
def test_broken_page_geometry_cannot_create_pending_paper(tmp_path,monkeypatch,style):
    import weasyprint
    render=weasyprint.HTML.render
    def changed(source,*args,**kwargs):
        kwargs['stylesheets']=[weasyprint.CSS(string=style)]
        return render(source,*args,**kwargs)
    monkeypatch.setattr(weasyprint.HTML,'render',changed)
    engine,version=build_paper(tmp_path)
    assert version['status']=='failed',version
    if 'transform:' in style:
        assert 'transforms are unsupported' in str(version['issues'])
    assert not list(Path(engine.settings.data_dir).rglob('document.pdf'))
    assert not list(Path(engine.settings.accepted_dir).rglob('*'))
    engine.store.close()
