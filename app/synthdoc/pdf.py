import hashlib
import io
import json
import mimetypes
import os
import re
import tempfile
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlparse

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from pypdf import PdfReader, PdfWriter

from .config import sanitize
from .contracts import Content
from .data_visuals import ANALYSIS_LAYOUTS,display_value,structured_pdf_text,visual_context
from .presentation_policy import validate_presentation_html, validate_visible_content
from .temporal_context import validate_time_html
from .time_presentation import format_time


RAW_VISIBLE_TIME=re.compile(r'\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}')


def raw_visible_time_values(content):
    ignored={'time_presentation','timestamp','sent_at','published_at','identity','identities','refusal'}
    values=[]
    def visit(node):
        if isinstance(node,dict):
            for key,value in node.items():
                if key not in ignored:
                    visit(value)
        elif isinstance(node,list):
            for value in node:
                visit(value)
        elif isinstance(node,str) and RAW_VISIBLE_TIME.search(node):
            values.append(node)
    visit(content)
    return values


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def content_hash(version):
    return hashlib.sha256(json.dumps(version['content'],sort_keys=True).encode()).hexdigest()


def manuscript_pdf_values(content):
    paper=Content.model_validate(content,context={'layout':'research_paper'})
    values=[paper.title]
    for author in paper.manuscript.authors:
        values.extend([author.name,*author.affiliations])
    values.extend([paper.manuscript.abstract,*paper.manuscript.keywords])
    for section in paper.manuscript.sections:
        values.extend([section.heading,*section.paragraphs])
    values.extend(paper.manuscript.references)
    return values


def validate_manuscript_claims(text):
    identifier=r'\barxiv\s*:\s*(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z-]+)?/\d{7})'
    claim=r'\b(?:submitted|submission|published|posted|hosted|available|accepted)\s+(?:(?:to|on|at|by|via)\s+)?arxiv\b|\barxiv\s+(?:submission|identifier|id|preprint)\b|\barxiv\.org/'
    if re.search(identifier+'|'+claim,text,re.I):
        raise ValueError('Manuscript must not claim an arXiv identifier, submission or hosting')


def manuscript_text_key(value):
    return ''.join(unicodedata.normalize('NFKC',value).split())


def validate_manuscript_geometry(document):
    for page in document.pages:
        active=[]
        descendants=list(page._page_box.descendants())
        if any(box.style.get('transform') for box in descendants):
            raise ValueError('Manuscript CSS transforms are unsupported; use untransformed page layout')
        boxes=[box for box in descendants if getattr(box,'text','').strip()]
        for box in sorted(boxes,key=lambda item:item.position_y):
            x0,y0=box.position_x,box.position_y
            x1,y1=x0+box.width,y0+box.height
            if x0<-.5 or y0<-.5 or x1>page.width+.5 or y1>page.height+.5:
                raise ValueError('Manuscript text exceeds the PDF page bounds')
            active=[previous for previous in active if previous[3]>y0+.5]
            if any(min(x1,previous[2])-max(x0,previous[0])>.5 and min(y1,previous[3])-max(y0,previous[1])>.5 for previous in active):
                raise ValueError('Manuscript text boxes overlap')
            active.append((x0,y0,x1,y1))


def validate_manuscript_pdf_positions(reader):
    for page in reader.pages:
        def check(text,cm,tm,font,size):
            if not text.strip():
                return
            x=tm[4]*cm[0]+tm[5]*cm[2]+cm[4]
            y=tm[4]*cm[1]+tm[5]*cm[3]+cm[5]
            if not float(page.mediabox.left)-.5<=x<=float(page.mediabox.right)+.5 or not float(page.mediabox.bottom)-.5<=y<=float(page.mediabox.top)+.5:
                raise ValueError('Manuscript text exceeds the PDF page bounds')
        page.extract_text(visitor_text=check)


def validate_pdf(path, version):
    reader=PdfReader(path)
    if reader.is_encrypted or not reader.pages:
        raise ValueError('PDF is encrypted or empty')
    metadata=reader.metadata or {}
    expected={'/DocumentID':version['document_id'],'/DocumentVersion':str(version['version']),
              '/Synthetic':'true','/ContentHash':content_hash(version)}
    if version.get('provenance_location','embedded')=='internal':
        if set(metadata)-{'/Title'} or '/Metadata' in reader.trailer['/Root']:
            raise ValueError('PDF contains embedded generation metadata')
        if version.get('content_sha256')!=content_hash(version):
            raise ValueError('Internal content provenance does not match the document version')
    elif any(metadata.get(k)!=v for k,v in expected.items()):
        raise ValueError('PDF metadata does not match the document version')
    page_text=[]
    for i,page in enumerate(reader.pages,1):
        page_text.append(re.sub(rf'\n{i}\s*/\s*{len(reader.pages)}\s*$', '',page.extract_text()))
    text=''.join(' '.join(page_text).split())
    for value in [version['content']['title'],*version['content']['paragraphs'],*structured_pdf_text(version['content'])]:
        if ''.join(value.split()) not in text:
            raise ValueError('PDF is missing expected content or supported glyphs')
    if version['content'].get('manuscript') is not None or version.get('template')=='research_paper.html':
        if version.get('provenance_location')!='internal' or set(metadata)-{'/Title'} or '/Metadata' in reader.trailer['/Root']:
            raise ValueError('Manuscript provenance must remain internal')
        extracted=manuscript_text_key(' '.join(page_text))
        cursor=0
        for value in manuscript_pdf_values(version['content']):
            expected=manuscript_text_key(value)
            position=extracted.find(expected,cursor)
            if position<0:
                raise ValueError('PDF manuscript is missing expected content or its order changed')
            cursor=position+len(expected)
        validate_manuscript_claims(' '.join(page_text))
        validate_manuscript_pdf_positions(reader)
    return len(reader.pages)


def render_pdf(store,settings,version):
    if version['phase']!='reviewed' or any(i['criterion']!='execution' for i in version['issues']):
        raise ValueError('Only a completed passing review can be rendered')
    root=Path(settings.templates_dir).resolve() if settings.templates_dir else Path(__file__).parent/'templates'
    path=Path(settings.data_dir).resolve()/'drafts'/version['document_id']/str(version['version'])/'document.pdf'
    path.parent.mkdir(parents=True,exist_ok=True)
    request=store.run(version['run_id'])['request']
    selected=settings.layouts[request['layout']]
    template_version=hashlib.sha256(b''.join(p.read_bytes() for p in sorted(root.rglob('*')) if p.is_file())).hexdigest()
    version=store.update_version(version['document_id'],version['version'],
                                 provenance_location='embedded' if settings.visible_synthetic_marker else 'internal',
                                 content_sha256=content_hash(version))
    def finish():
        count=validate_pdf(path,version)
        store.update_version(version['document_id'],version['version'],pdf_path=str(path),pdf_hash=digest(path),
                             template=selected,template_version=(PdfReader(path).metadata or {}).get('/TemplateVersion',version.get('template_version',template_version)),pages=count,
                             phase='rendered',status='pending_human_review',issues=[])
    if path.exists():
        try:
            finish()
            return
        except (ValueError,OSError):
            pass
    env=Environment(loader=FileSystemLoader(root),autoescape=select_autoescape(['html','xml']),undefined=StrictUndefined)
    env.filters['cell_value']=display_value
    content=Content.model_validate(version['content'],context={'layout':request['layout']}).model_dump()
    if content.get('display_names') and version['identity'].get('identity_id'):
        from .new_workflow import presentation_content
        content=presentation_content(content,[version['identity']])
    time_context=content.get('time_presentation')
    if time_context:
        env.globals['format_time']=lambda value,style='datetime': format_time(value,time_context,style)
    if content.get('presentation_policy_version') == 2:
        validate_visible_content(content)
    stylesheet=(root/'style.css').read_text()
    if store.run(version['run_id'])['request']['layout'] in ANALYSIS_LAYOUTS:
        stylesheet+='\n'+(root/'analysis.css').read_text()
    if request['layout']=='research_paper':
        stylesheet+='\n'+(root/'research_paper.css').read_text()
    html=env.get_template(selected).render(content=content,document=version,visuals=visual_context(content),
                                           marker=settings.visible_synthetic_marker,
                                           presentation_policy_version=content.get('presentation_policy_version') or 1,
                                           time_context=time_context,
                                           language=store.run(version['run_id'])['request']['language'],
                                           stylesheet=stylesheet)
    from .output_language import localize_html
    from .output_language import translation_map
    html=localize_html(html,store.run(version['run_id'])['request']['language'],translation_map(content))
    if content.get('presentation_policy_version') == 2:
        validate_presentation_html(html)
        if time_context:
            validate_time_html(html)
    if request['layout']=='research_paper':
        from .presentation_policy import PresentationText
        visible=PresentationText()
        visible.feed(html)
        validate_manuscript_claims(' '.join(visible.values))
    if settings.native_library_dir and Path(settings.native_library_dir).is_dir():
        os.environ['DYLD_FALLBACK_LIBRARY_PATH']=str(Path(settings.native_library_dir).resolve())
    try:
        from weasyprint import HTML
        from weasyprint.urls import URLFetcher, URLFetcherResponse
    except OSError:
        raise ValueError('WeasyPrint native libraries are unavailable; configure native_library_dir or install Pango') from None
    blocked=[]
    class LocalFetcher(URLFetcher):
        def fetch(self,url,headers=None):
            parsed=urlparse(url)
            local=Path(unquote(parsed.path)).resolve()
            if parsed.scheme!='file' or root not in local.parents or not local.is_file() or local.stat().st_size>5_000_000:
                blocked.append(url)
                raise ValueError('Only local template assets are allowed')
            return URLFetcherResponse(url,local.read_bytes(),{'Content-Type':mimetypes.guess_type(local.name)[0] or 'application/octet-stream'})
    last_error='PDF rendering attempts exhausted'
    for attempt in range(version.get('render_attempts',0)+1,settings.limits.render_attempts+1):
        version=store.update_version(version['document_id'],version['version'],render_attempts=attempt,template=selected,template_version=template_version)
        temporary=None
        try:
            source=HTML(string=html,base_url=str(root)+'/',url_fetcher=LocalFetcher())
            if request['layout']=='research_paper':
                document=source.render()
                validate_manuscript_geometry(document)
                raw=document.write_pdf()
            else:
                raw=source.write_pdf()
            if blocked:
                raise ValueError('Template attempted to load a disallowed external asset')
            writer=PdfWriter(clone_from=io.BytesIO(raw))
            if settings.visible_synthetic_marker:
                writer.add_metadata({'/Synthetic':'true','/DocumentID':version['document_id'],
                                     '/DocumentVersion':str(version['version']),'/ContentHash':content_hash(version),
                                     '/TemplateVersion':template_version,'/RunID':version['run_id']})
            else:
                writer.metadata=None
                writer.add_metadata({'/Title':version['content']['title']})
                writer.root_object.pop('/Metadata',None)
                writer.compress_identical_objects()
            with tempfile.NamedTemporaryFile(dir=path.parent,suffix='.pdf',delete=False) as stream:
                temporary=Path(stream.name)
                writer.write(stream)
                stream.flush()
                os.fsync(stream.fileno())
            validate_pdf(temporary,version)
            temporary.replace(path)
            finish()
            return
        except Exception as error:
            last_error=sanitize(str(error))
            store.event('render_failed',version['run_id'],document_id=version['document_id'],version=version['version'],attempt=attempt,error=last_error)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
    raise ValueError(last_error)
