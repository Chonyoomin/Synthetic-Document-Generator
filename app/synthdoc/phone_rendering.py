from .activity_rendering import validate_activity_html
import hashlib
import json
import os
import re
import shutil
import struct
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from PIL import Image, ImageDraw

from .chat_presentation import chat_presentation
from .presentation_policy import validate_visible_content, validate_presentation_html
from .time_presentation import capture_clock, format_time
from .temporal_context import display_time, prepare_time_content, validate_time_html
from .phone_pagination import iphone_peek_offsets, split_offsets
from .social_presentation import social_presentation
from .avatar_stage import AvatarCleanupPending, AvatarLease, EMPTY_AVATARS, TrustedAvatars, avatar_plan, reject_model_images


MEASURE = '''() => {
    const pane = document.querySelector('#phone-pane');
    const content = document.querySelector('#phone-content');
    if (!pane || !content) throw new Error('Phone template lacks a content pane');
    pane.scrollTop = 0;
    const viewport = pane.getBoundingClientRect();
    const blocks = [...content.querySelectorAll('[data-phone-block]')].map(element => {
        const rect = element.getBoundingClientRect();
        return {id:element.dataset.phoneBlock, top:rect.top-viewport.top, bottom:rect.bottom-viewport.top};
    });
    if (new Set(blocks.map(block => block.id)).size !== blocks.length) throw new Error('Duplicate phone content ID');
    const lines = [];
    const nodes = [...content.querySelectorAll('[data-required]')];
    window.phoneMeasuredElements = nodes;
    nodes.forEach((element, elementIndex) => {
        const style = getComputedStyle(element);
        if (style.display === 'none' || style.visibility !== 'visible' || Number(style.opacity) < 1) throw new Error('Required phone text is hidden');
        for(let parent=element.parentElement;parent;parent=parent.parentElement) {
            const inherited=getComputedStyle(parent);
            if(inherited.display==='none'||inherited.visibility!=='visible'||Number(inherited.opacity)<1) throw new Error('Required phone text ancestor is hidden');
        }
        const block = element.closest('[data-phone-block]');
        if (!block) throw new Error('Required text lacks a semantic ID');
        const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
        const rows = new Map();
        let node;
        while (node = walker.nextNode()) {
            for (let index=0; index<node.length; index++) {
                if (!node.textContent[index].trim()) continue;
                const range = document.createRange();
                range.setStart(node,index); range.setEnd(node,index+1);
                for (const rect of range.getClientRects()) {
                    if (!rect.width || !rect.height) continue;
                    const key = Math.round(rect.top*10)/10;
                    const row = rows.get(key) || {left:rect.left,right:rect.right,top:rect.top,bottom:rect.bottom};
                    row.left=Math.min(row.left,rect.left); row.right=Math.max(row.right,rect.right);
                    row.bottom=Math.max(row.bottom,rect.bottom); rows.set(key,row);
                }
            }
        }
        if (element.textContent.trim() && !rows.size) throw new Error('Required text has no visible lines');
        [...rows.values()].forEach((rect,index) => {
            if (rect.left < viewport.left-.2 || rect.right > viewport.right+.2) throw new Error('Phone text overflows horizontally');
            lines.push({id:`${block.dataset.phoneBlock}:${elementIndex}:${index}`,block:block.dataset.phoneBlock,
                element:elementIndex,left:rect.left,right:rect.right,top:rect.top-viewport.top,bottom:rect.bottom-viewport.top});
        });
    });
    content.style.paddingBottom = `${viewport.height}px`;
    return {height:viewport.height,pane:{x:viewport.x,y:viewport.y,width:viewport.width,height:viewport.height},lines,blocks};
}'''


ORACLE = '''({offset,lines,blocks,natural=[]}) => {
    const pane=document.querySelector('#phone-pane');
    pane.scrollTop=offset;
    if (Math.abs(pane.scrollTop-offset)>.6) throw new Error('Phone scroll offset was clamped');
    document.querySelector('#phone-content').style.transform=`translateY(${pane.scrollTop-offset}px)`;
    const view=pane.getBoundingClientRect();
    const blockElements=new Map([...pane.querySelectorAll('[data-phone-block]')].map(element=>[element.dataset.phoneBlock,element]));
    for(const element of blockElements.values()) { element.style.visibility=''; element.style.clipPath=''; }
    const masked=[];
    const continued=[];
    for(const block of blocks) {
        const element=blockElements.get(block.id);
        if(!element) throw new Error('Measured phone block is missing');
        const size=block.bottom-block.top;
        const visible=block.top>=offset-.1 && block.bottom<=offset+view.height+.1;
        if(natural.includes(block.id)) continue;
        if(size<=view.height+.1) {
            if(!visible) {
                element.style.visibility='hidden';
                if(block.bottom>offset && block.top<offset+view.height) masked.push(block.id);
            }
        } else {
            const complete=lines.filter(line=>line.block===block.id && line.top>=offset-.1 && line.bottom<=offset+view.height+.1);
            if(!complete.length) element.style.visibility='hidden';
            else {
                const top=Math.max(0,Math.min(...complete.map(line=>line.top))-block.top-.5);
                const bottom=Math.max(0,block.bottom-Math.max(...complete.map(line=>line.bottom))-.5);
                element.style.clipPath=`inset(${top}px 0px ${bottom}px 0px)`;
                continued.push(block.id);
            }
        }
    }
    const overlays=[...document.querySelectorAll('*')].filter(element => {
        const style=getComputedStyle(element);
        return ['fixed','sticky','absolute'].includes(style.position) && style.visibility==='visible' && style.display!=='none' && Number(style.opacity)>0 && !element.contains(pane);
    });
    const covered=[];
    for (const line of lines) {
        const top=view.top+line.top-offset,bottom=view.top+line.bottom-offset;
        if(top<view.top-.1 || bottom>view.bottom+.1) continue;
        const element=window.phoneMeasuredElements[line.element];
        if(getComputedStyle(element.closest('[data-phone-block]')).visibility!=='visible') continue;
        let clear=true;
        for(let ancestor=element;ancestor;ancestor=ancestor.parentElement) {
            const style=getComputedStyle(ancestor),rect=ancestor.getBoundingClientRect();
            if(['hidden','clip','auto','scroll'].includes(style.overflowY) && (top<rect.top-.1||bottom>rect.bottom+.1)) clear=false;
            if(['hidden','clip','auto','scroll'].includes(style.overflowX) && (line.left<rect.left-.1||line.right>rect.right+.1)) clear=false;
        }
        for (const overlay of overlays) {
            if(overlay.contains(element)||element.contains(overlay)) continue;
            const rect=overlay.getBoundingClientRect();
            if(rect.left<line.right-.1 && rect.right>line.left+.1 && rect.top<bottom-.1 && rect.bottom>top+.1) clear=false;
        }
        for(let x=line.left+.5;x<line.right;x+=3) {
            const hit=document.elementFromPoint(x,(top+bottom)/2);
            if(!hit || !(element.contains(hit)||hit.contains(element))) clear=false;
        }
        if(clear) covered.push(line.id);
    }
    const coveredBlocks=blocks.filter(block=>block.top>=offset-.1 && block.bottom<=offset+view.height+.1 &&
        getComputedStyle(blockElements.get(block.id)).visibility==='visible' &&
        lines.filter(line=>line.block===block.id).every(line=>covered.includes(line.id))).map(block=>block.id);
    const naturalGeometry=natural.map(id=>{
        const element=blockElements.get(id),bubble=element.querySelector('.phone-chat-bubble')||element;
        const rect=bubble.getBoundingClientRect(),style=getComputedStyle(element);
        return {block_id:id,message_id:element.dataset.messageId,top:rect.top-view.top,bottom:rect.bottom-view.top,
            visibility:style.visibility,clip_path:style.clipPath};
    });
    return {lines:covered,blocks:coveredBlocks,masked,continued,natural_geometry:naturalGeometry};
}'''



def bubble_peeks(offsets, lines, blocks, height):
    by_id = {block['id']: block for block in blocks}
    line_blocks = {line['id']: line['block'] for line in lines}
    pages = [[] for _ in offsets]
    for index, entry in enumerate(offsets[:-1]):
        offset = entry['offset']
        edge = offset + height
        shown = {line_blocks[line] for line in entry['line_ids'] if line_blocks[line].startswith('message-')}
        for block in blocks:
            if not block['id'].startswith('message-') or not offset - .1 <= block['top'] < edge - .1 or block['bottom'] <= edge + .1:
                continue
            if not any(other != block['id'] and by_id[other]['bottom'] <= block['top'] + .1 for other in shown):
                continue
            following = offsets[index + 1]['offset']
            if not offset < following < block['bottom'] or following + height <= block['top']:
                raise ValueError('capture_count cannot preserve the next iPhone message bubble continuation')
            pages[index].append(dict(block_id=block['id'], message_id=block['id'].removeprefix('message-'),
                                     top=block['top'] - offset, bottom=block['bottom'] - offset,
                                     visible_height=edge - block['top'], next_page_index=index + 2,
                                     next_scroll_offset=following))
    return pages


def capture_time(content, explicit=None):
    def parsed(value):
        try:
            return datetime.fromisoformat(value.replace('Z', '+00:00'))
        except (ValueError, TypeError, AttributeError):
            return None
    if explicit is not None:
        selected = parsed(explicit)
        if selected is None:
            raise ValueError('captured_at must be an ISO date and time')
    else:
        values = []
        def visit(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    if key in {'timestamp', 'published_at', 'sent_at'}:
                        candidate = parsed(item)
                        if candidate:
                            values.append(candidate)
                    else:
                        visit(item)
            elif isinstance(value, list):
                for item in value:
                    visit(item)
        visit(content)
        selected = max(values, key=lambda item: (item if item.tzinfo else item.replace(tzinfo=timezone.utc)).timestamp()) + timedelta(minutes=5) if values else datetime(2026, 1, 1, 9, 41)
    return selected.isoformat(), selected.strftime('%H:%M')


def message_manifest(content):
    return [dict(message_id=item.get('message_id') or f'message_{index}',
                 sender=item['sender'], timestamp=item.get('timestamp', ''),
                 text_sha256=hashlib.sha256(item['text'].encode('utf-8')).hexdigest())
            for index,item in enumerate(content.get('messages', []), 1)]


def phone_html(content, category, platform, device, theme, language, captured_at=None, avatar_bundle=None):
    from .rendering import _safe_html
    content=prepare_time_content(content,locale=language,captured_at=captured_at)
    time_context=content.get('time_presentation')
    if content.get('presentation_policy_version')==2 and time_context is None:
        raise ValueError('A new phone without source timestamps requires an explicit capture instant')
    reject_model_images(content)
    if avatar_bundle is not None and not isinstance(avatar_bundle, TrustedAvatars):
        raise ValueError('Avatar images must come from the trusted local stage')
    category = {'video_comments': 'video_platform', 'forums': 'forum', 'blogs': 'blog'}.get(category, category)
    root = Path(__file__).parent / 'templates'
    environment = Environment(loader=FileSystemLoader(root), autoescape=select_autoescape(['html']), undefined=StrictUndefined)
    css = (root / 'phone.css').read_text()
    if re.search(r'url\s*\(|@import', css, re.I):
        raise ValueError('Phone CSS cannot load external resources')
    moment, clock = (time_context['captured_at'],capture_clock(time_context)) if time_context else capture_time(content, captured_at)
    chat = chat_presentation(content, platform or '',time_context=time_context,language=language)
    if content.get('chat_title'):
        chat['header'] = content['chat_title']
    linkedin_subject = next((field['value'] for field in content.get('fields', []) if field.get('label', '').strip().casefold() == 'subject'), content['title'])
    discussion=content
    if content.get('forum') and content.get('activity_plan'):
        forum=content['forum']
        discussion=dict(content,social=dict(author=forum['author'],timestamp=forum['published_at'],context=forum['context']))
    presentation = social_presentation(discussion, 'reddit' if category == 'forum' else platform,time_context=time_context)
    handles = {item.get('message_id') or f'message_{index}': item.get('handle', '')
               for index, item in enumerate(content.get('messages', []), 1)}
    for item in presentation['messages']:
        item['source_handle'] = handles[item['message_id']]
    policy=content.get('presentation_policy_version') or 1
    validate_visible_content(content)
    html = environment.get_template('phone.html').render(activity_plan=content.get('activity_plan'),presentation_policy_version=policy,content=content, category=category, platform=platform or category,
        device=device.model_dump(), theme=theme, language=language, captured_at=moment, clock=clock,
        time_context=time_context,format_time=lambda value,style='datetime':display_time(value,time_context,style),phone_clock=clock,
        chat=chat, linkedin_subject=linkedin_subject, presentation=presentation, stylesheet=css, marker=False,
        avatars=avatar_bundle.context() if avatar_bundle is not None else EMPTY_AVATARS)
    from .output_language import localize_html
    from .output_language import translation_map
    html = localize_html(html,language,translation_map(content))
    _safe_html(html, avatar_bundle)
    validate_activity_html(html,content,chat=chat,presentation=presentation)
    if policy==2:
        validate_presentation_html(html)
    if time_context:
        validate_time_html(html)
    version = hashlib.sha256(((root / 'phone.html').read_text() + css).encode()).hexdigest()[:16]
    return html, moment, f'phone-v2:{category}:{platform or "generic"}:{device.profile}', version


def render_phone_set(content, category, output_path, device, platform=None, theme='light', language='en',
                     capture_count=None, mockup=False, captured_at=None, max_captures=24, requested_alias='',
                     profile_pictures=False, avatar_style=None, avatar_root=None, avatar_job_id='', avatar_chat_id='', avatar_generator=None, _prepared_source=None, image_generation=False, product_image=None):
    from playwright.sync_api import sync_playwright
    path = Path(output_path)
    if path.suffix.lower() != '.png':
        raise ValueError('Phone capture output path must use .png')
    target = path.parent / f'{path.stem}.capture-set'
    if target.exists() or target.is_symlink():
        raise ValueError('Phone capture set destination already exists')
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.phone-', dir=path.parent))
    lease = None
    bundle = None
    result = None
    html = ''
    try:
        content=prepare_time_content(content,locale=language,captured_at=captured_at)
        reject_model_images(content)
        if profile_pictures or product_image:
            plan = avatar_plan(content, category, platform, avatar_style, avatar_chat_id or avatar_job_id, product_image, profile_pictures)
            lease = AvatarLease(avatar_root or path.parent / '.avatar-work', avatar_job_id or path.parent.name, path.stem)
            if image_generation and avatar_generator is None:
                from .image_generation import generate_image
                avatar_generator = generate_image
            bundle = lease.generate(plan, avatar_generator, generated=image_generation)
        if _prepared_source is None:
            html, moment, template_id, version = phone_html(content, category, platform, device, theme, language, captured_at, bundle)
        else:
            if profile_pictures:raise ValueError('Prepared phone source already owns its local image assets')
            html, moment, template_id, version, prepared_avatars = _prepared_source
        artifacts = []
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = browser.new_context(viewport=dict(width=device.width, height=device.height), device_scale_factor=device.raster_scale, service_workers='block')
                blocked = []
                def reject(route):
                    blocked.append(route.request.url)
                    route.abort()
                context.route('**/*', reject)
                page = context.new_page()
                page.set_content(html, wait_until='load')
                page.evaluate('document.fonts.ready')
                if bundle is not None or _prepared_source is not None and '<img' in html:
                    page.evaluate('''async () => {
                        await Promise.all([...document.querySelectorAll('img')].map(image => image.decode()));
                        for(const image of document.querySelectorAll('img')) {
                            const rect=image.getBoundingClientRect();
                            if(!image.complete||!image.naturalWidth||rect.width<=0||rect.height<=0) throw new Error('Avatar image is not visible');
                        }
                    }''')
                measured = page.evaluate(MEASURE)
                pane = measured['pane']
                if pane['height'] <= 0 or pane['y'] < device.safe_area.top or pane['y'] + pane['height'] > device.height - device.safe_area.bottom or pane['x'] < 0 or pane['x'] + pane['width'] > device.width:
                    raise ValueError('Phone content pane overlaps system safe areas')
                splitter = iphone_peek_offsets if category == 'messaging' and device.os_family == 'ios' else split_offsets
                offsets = splitter(measured['lines'], measured['blocks'], measured['height'], capture_count, max_captures)
                peek_enabled = category == 'messaging' and device.os_family == 'ios' and len(offsets) > 1
                peeks = bubble_peeks(offsets, measured['lines'], measured['blocks'], measured['height']) if peek_enabled else [[] for _ in offsets]
                all_covered = set()
                all_blocks = set()
                for number, entry in enumerate(offsets, 1):
                    natural = [item['block_id'] for item in peeks[number - 1]]
                    if number > 1:
                        natural += [item['block_id'] for item in peeks[number - 2]]
                    visible = page.evaluate(ORACLE, dict(offset=entry['offset'], lines=measured['lines'],blocks=measured['blocks'],natural=natural))
                    for peek in peeks[number - 1]:
                        geometry = next(item for item in visible['natural_geometry'] if item['block_id'] == peek['block_id'])
                        if geometry['visibility'] != 'visible' or geometry['clip_path'] != 'none' or not 0 <= geometry['top'] < measured['height'] < geometry['bottom']:
                            raise ValueError('Next iPhone message bubble is not naturally visible at the pane boundary')
                    visible_lines=set(visible['lines'])
                    visible_blocks=set(visible['blocks'])
                    missing_lines=set(entry['line_ids'])-visible_lines
                    missing_blocks=set(entry.get('block_ids', []))-visible_blocks
                    if missing_lines or missing_blocks:
                        raise ValueError(f'Phone line coverage failed: text is clipped or obscured; lines={sorted(missing_lines)} blocks={sorted(missing_blocks)}')
                    if not visible_lines-all_covered and not visible_blocks-all_blocks:
                        raise ValueError('Phone page adds no new complete text line or block')
                    all_covered.update(visible_lines)
                    all_blocks.update(visible_blocks)
                    file = f'{path.stem}_p{number:03d}.png'
                    page.screenshot(path=str(stage / file), full_page=False, animations='disabled')
                    raw = (stage / file).read_bytes()
                    if raw[:8] != b'\x89PNG\r\n\x1a\n' or len(raw) < 24 or struct.unpack('>II', raw[16:24]) != (device.width*device.raster_scale, device.height*device.raster_scale):
                        raise ValueError('Phone PNG dimensions do not match the profile raster scale')
                    with Image.open(stage / file) as image:
                        image.verify()
                    artifacts.append(dict(file=file, sha256=hashlib.sha256((stage / file).read_bytes()).hexdigest(),
                        format='png', role='capture', page_index=number, scroll_offset=entry['offset'], overlap=entry['overlap'],
                        coverage=visible['lines'],block_ids=visible['blocks'],
                        masked_blocks=visible['masked'],continued_blocks=visible['continued'],
                        first_content_id=entry['first_content_id'], last_content_id=entry['last_content_id'],
                        pixel_dimensions=dict(width=device.width*device.raster_scale,height=device.height*device.raster_scale)))
                    if peek_enabled:
                        artifacts[-1]['bubble_peeks'] = peeks[number - 1]
                        artifacts[-1]['natural_bubble_geometry'] = visible['natural_geometry']
                        artifacts[-1]['continuing_peek_ids'] = [item['message_id'] for item in peeks[number - 2]] if number > 1 else []
                fitting_blocks={block['id'] for block in measured['blocks'] if block['bottom']-block['top']<=measured['height']+.1}
                if all_covered != {line['id'] for line in measured['lines']} or not fitting_blocks.issubset(all_blocks) or blocked:
                    raise ValueError('Incomplete phone coverage or external asset request')
                chromium = browser.version
            finally:
                browser.close()
        if mockup:
            for capture in list(artifacts):
                image = Image.open(stage / capture['file']).convert('RGB')
                border = 48
                canvas = Image.new('RGB', (image.width + border*2, image.height + border*2), '#e7e8eb')
                ImageDraw.Draw(canvas).rounded_rectangle((12,12,canvas.width-12,canvas.height-12), radius=65, fill='#101114')
                canvas.paste(image,(border,border))
                file = capture['file'].replace('.png', '_mockup.png')
                canvas.save(stage / file)
                artifacts.append(dict(file=file, sha256=hashlib.sha256((stage / file).read_bytes()).hexdigest(),format='png',
                    role='mockup',page_index=capture['page_index'],capture_sha256=capture['sha256'],
                    pixel_dimensions=dict(width=canvas.width,height=canvas.height)))
        common = dict(template_id=template_id,template_version=version,device=device.model_dump(),device_profile=device.profile,
            os_family=device.os_family,raster_scale=device.raster_scale,viewport=dict(width=device.width,height=device.height),
            request_version=2,platform=platform or '',surface='mobile',requested_alias=requested_alias,
            renderer='playwright',synthetic=True,captured_at=moment)
        if content.get('time_presentation'):
            common['time_presentation']=content['time_presentation']
        artifacts = [dict(common, **item) for item in artifacts]
        manifest = dict(schema_version=1,pagination_version=2,artifact_id=path.stem,**common,chromium_version=chromium,
            source_sha256=hashlib.sha256(json.dumps(content,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
            content_pane=measured['pane'],lines=measured['lines'],blocks=measured['blocks'],
            artifacts=artifacts,capture_count=len(offsets))
        if peek_enabled:
            manifest['bubble_peek_version'] = 1
        if content.get('activity_plan'):
            manifest['activity_plan']=content['activity_plan']
            manifest['activity_messages']=message_manifest(content) if 'thread_entries' in content['activity_plan']['targets'] else []
        if category == 'messaging':
            manifest['message_count'] = len(content.get('messages', []))
            manifest['messages'] = message_manifest(content)
        manifest['avatars'] = prepared_avatars if _prepared_source is not None else bundle.metadata() if bundle is not None else dict(enabled=False,matrix_version=1,assets=[])
        if image_generation:
            from .image_generation import DEFAULT_MODEL
            manifest['avatars']['generator'] = 'codex-cli-image-tool'
            manifest['avatars']['codex_model'] = os.environ.get('SYNTHDOC_IMAGE_CODEX_MODEL', DEFAULT_MODEL)
        raw = (json.dumps(manifest,sort_keys=True,indent=2)+'\n').encode()
        (stage / 'manifest.json').write_bytes(raw)
        for item in stage.iterdir():
            with item.open('rb') as stream:
                os.fsync(stream.fileno())
        os.replace(stage,target)
        files = [dict(item,path=str((target/item['file']).resolve())) for item in artifacts]
        result = dict(files[0],artifacts=files,capture_manifest=dict(path=str((target/'manifest.json').resolve()),
                    sha256=hashlib.sha256(raw).hexdigest(),manifest=manifest),
                    generation_audit=dict(version=1,stages=['avatar','pagination','render_validation','cleanup'] if bundle is not None else ['pagination','render_validation'],
                                          avatar_cleanup='complete' if bundle is not None else 'not_needed',capture_count=len(offsets),
                                          message_count=len(content.get('messages',[])),network_requests=0))
        return result
    finally:
        html = ''
        try:
            if stage.exists():
                shutil.rmtree(stage)
        finally:
            if lease is not None:
                try:
                    lease.close()
                except Exception:
                    if result is not None:
                        result['generation_audit']['avatar_cleanup'] = 'pending'
                    raise AvatarCleanupPending(lease.lease_id, result) from None
