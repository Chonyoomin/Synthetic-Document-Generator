import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

from pypdf import PdfReader

from .contracts import parse_category_request
from .html_builder import validate_draft,validate_html_content
from .html_export import prepare_export,save_export


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def publish_stage(stage,target):
    if target.exists() or target.is_symlink():raise ValueError('HTML draft destination already exists')
    for path in stage.rglob('*'):
        if path.is_file():
            with path.open('rb') as stream:os.fsync(stream.fileno())
    os.replace(stage,target)
    descriptor=os.open(target.parent,os.O_RDONLY)
    try:os.fsync(descriptor)
    finally:os.close(descriptor)


def prepare_html_draft(brief,draft,directory):
    from .addressing import materialize_web_address
    from .avatar_stage import AvatarCleanupPending,AvatarLease,avatar_plan
    from .news_designs import news_design_html
    from .phone_rendering import phone_html
    from .rendering import TemplateRegistry
    from .temporal_context import prepare_time_content
    value=validate_draft(draft,brief)
    request=parse_category_request(brief['request_snapshot']).model_copy(update={'presentation_policy_version':2})
    visual=request.visual_parameters
    directory=Path(directory);stage=Path(tempfile.mkdtemp(prefix='.source-',dir=directory));target=directory/'source'
    lease=None;bundle=None
    try:
        if value.article:
            content=value.article.model_dump()
            if request.captured_at:
                from .time_presentation import validate_timestamp
                zone=request.time_zone or 'UTC'
                if validate_timestamp(content['captured_at'],zone)!=validate_timestamp(request.captured_at,zone):raise ValueError('HTML Builder changed the explicit capture instant')
            if request.site_name:content['publisher']=request.site_name
            if request.site_host:content['host']=request.site_host
            if request.page_path:content['path']=request.page_path
            validate_html_content(content)
            raw,expected,metadata=news_design_html(content,value.design.profile,source=True,locale=request.faker.locale,time_zone=request.time_zone or 'UTC',language=request.language)
            validate_html_content(dict(content,web_address=metadata['web_address']))
            document,_,_=prepare_export(raw,dict(content,presentation_policy_version=2))
        else:
            people=[dict(person.model_dump(),username=person.handle,handle_recipe_version=1,handle_family='explicit',handle_seed='html-builder') for person in value.identities]
            content=dict(value.content.model_dump(),presentation_policy_version=2,identities=people)
            if people:content['identity']=people[0]
            if request.chat_title:content['chat_title']=request.chat_title
            if request.assistant_persona:content['assistant_persona']=request.assistant_persona.model_dump()
            content=materialize_web_address(content,request,people)
            content=prepare_time_content(content,locale=request.faker.locale,time_zone=request.time_zone or 'UTC',captured_at=request.captured_at)
            effective=dict(content)
            if request.assistant_persona:effective['assistant_persona']={'display_name':request.assistant_persona.display_name}
            validate_html_content(effective)
            if request.request_version==2:
                if visual.profile_pictures:
                    lease=AvatarLease(directory/'.avatar-work',directory.name,'source')
                    bundle=lease.generate(avatar_plan(content,request.category,request.platform,request.avatar_style,directory.name))
                raw,moment,template_id,version=phone_html(content,request.category,request.platform,visual.device,visual.theme,request.language,request.captured_at,bundle)
                metadata=dict(template_id=template_id,template_version=version,captured_at=moment,device=visual.device.model_dump(),request_version=2,
                              avatars=bundle.metadata() if bundle else dict(enabled=False,assets=[]))
            else:
                raw,spec,version=TemplateRegistry().render_html(content,request.category,request.platform,False,request.language,visual.theme,visual.surface)
                metadata=dict(template_id=spec.template_id,template_version=version)
            document,expected,_=prepare_export(raw,content,bundle,phone=request.request_version==2)
            if content.get('web_address'):metadata['web_address']=content['web_address']
            if content.get('time_presentation'):metadata['time_presentation']=content['time_presentation']
        metadata.update(viewport=dict(width=visual.width,height=visual.height),category=request.category,platform=request.platform,surface=visual.surface)
        saved=save_export(document,expected,stage/'source.html',metadata,visual.device if request.request_version==2 else None)
        (stage/'render.html').write_text(raw,encoding='utf-8')
        if lease is not None:
            closing=lease;lease=None
            try:closing.close()
            except Exception:raise AvatarCleanupPending(closing.lease_id) from None
        publish_stage(stage,target)
        return dict(path=str(target/'source.html'),sha256=saved['sha256'],render_path=str(target/'render.html'),render_sha256=digest(target/'render.html'),
                    expected=expected,metadata=metadata,validation=saved['export_validation'],content=content)
    finally:
        if stage.exists():shutil.rmtree(stage)
        if lease is not None:
            try:lease.close()
            except Exception:raise AvatarCleanupPending(lease.lease_id) from None


def export_html_draft(brief,source,directory,source_binding,max_captures=24):
    request=parse_category_request(brief['request_snapshot']);visual=request.visual_parameters
    directory=Path(directory);source_root=directory/'source'
    for key,hash_key in [('path','sha256'),('render_path','render_sha256')]:
        path=Path(source[key])
        if path.parent!=source_root or any(p.is_symlink() for p in (path,*path.parents)) or digest(path)!=source[hash_key]:raise ValueError('HTML source changed before export')
    stage=Path(tempfile.mkdtemp(prefix='.exports-',dir=directory));target=directory/'drafts'
    rows=[]
    try:
        html=Path(source['path']).read_text(encoding='utf-8')
        raw=Path(source['render_path']).read_text(encoding='utf-8')
        for index,format in enumerate(brief['format_order'],1):
            path=stage/f'{index:02d}-page.{format}'
            extra={}
            if format=='html':shutil.copyfile(source['path'],path)
            elif format=='png' and request.request_version==2:
                from .phone_rendering import render_phone_set
                meta=source['metadata']
                result=render_phone_set(source['content'],request.category,path,visual.device,request.platform,visual.theme,request.language,
                    request.capture_count,request.mockup,request.captured_at,max_captures,
                    _prepared_source=(raw,meta['captured_at'],meta['template_id'],meta['template_version'],meta['avatars']))
                if meta['avatars'].get('enabled'):result['generation_audit']['avatar_cleanup']='complete'
                extra=result
                path=Path(result['path'])
            else:
                extra=render_source_format(html,path,format,visual.width,visual.height,source['expected'],source['content']['title'])
            rows.append({**source['metadata'],**extra,'path':str(path),'sha256':digest(path),'format':format,'source_binding':source_binding,
                             'source_sha256':source['render_sha256'],'standalone_sha256':source['sha256']})
        publish_stage(stage,target)
        def relocate(value):
            if isinstance(value,str) and value.startswith(str(stage)+os.sep):return str(target)+value[len(str(stage)):]
            if isinstance(value,list):return [relocate(child) for child in value]
            if isinstance(value,dict):return {key:relocate(child) for key,child in value.items()}
            return value
        return relocate(rows)
    finally:
        if stage.exists():shutil.rmtree(stage)


def render_source_format(html,path,format,width,height,expected,title):
    from playwright.sync_api import sync_playwright
    from .rendering import _clean_record_metadata
    if format not in {'png','pdf'}:raise ValueError('Unsupported HTML export format')
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(headless=True)
        try:
            context=browser.new_context(viewport=dict(width=width,height=height),service_workers='block')
            blocked=[]
            def reject(route):
                blocked.append(route.request.url);route.abort()
            context.route('**/*',reject)
            page=context.new_page();page.set_content(html,wait_until='load');page.evaluate('document.fonts.ready')
            geometry=page.evaluate('({width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight})')
            if blocked or geometry['width']>width or geometry['height']>32767:raise ValueError('HTML export exceeds safe geometry or requested an external resource')
            if format=='png':
                clipped=page.evaluate(r'''expected=>{
                    const normalize=value=>value.replace(/\s+/g,' ').trim();
                    const values=expected.map(normalize),walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
                    let node;
                    while(node=walker.nextNode()){
                        const text=normalize(node.textContent);
                        if(!text||!values.some(value=>value.includes(text)||text.includes(value)))continue;
                        const range=document.createRange();range.selectNodeContents(node);
                        for(const box of range.getClientRects()){
                            for(let parent=node.parentElement;parent&&parent!==document.body;parent=parent.parentElement){
                                const style=getComputedStyle(parent),rect=parent.getBoundingClientRect();
                                if(/hidden|auto|scroll|clip/.test(style.overflowY)&&(box.top<rect.top-1||box.bottom>rect.bottom+1))return text;
                                if(/hidden|auto|scroll|clip/.test(style.overflowX)&&(box.left<rect.left-1||box.right>rect.right+1))return text;
                            }
                        }
                    }
                    return '';
                }''',expected)
                if clipped:raise ValueError('HTML PNG would clip required content in a fixed pane; choose HTML only, shorter content, or a native phone route')
                page.screenshot(path=str(path),full_page=True,animations='disabled')
                from PIL import Image
                with Image.open(path) as image:
                    if image.size!=(width,geometry['height']):raise ValueError('HTML PNG dimensions changed')
                return dict(pixel_dimensions=dict(width=width,height=geometry['height']),network_requests=0,chromium_version=browser.version)
            page.pdf(path=str(path),print_background=True,width=f'{width}px',height=f'{height}px',prefer_css_page_size=False)
            _clean_record_metadata(path,title)
            reader=PdfReader(path)
            normalize=lambda text:''.join(text.split()).casefold()
            observed=normalize(''.join(page.extract_text() or '' for page in reader.pages))
            if not reader.pages or any(normalize(text) not in observed for text in expected):raise ValueError('HTML PDF lost required source text')
            return dict(pages=len(reader.pages),network_requests=0,chromium_version=browser.version)
        finally:browser.close()
