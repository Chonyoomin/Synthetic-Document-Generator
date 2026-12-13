from .activity_rendering import validate_activity_html
import hashlib
import io
import os
import re
import struct
import tempfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, meta, select_autoescape
from pypdf import PdfReader, PdfWriter

from .contracts import DESKTOP_PLATFORMS, GENERATION_SCOPES, VisualParameters, resolve_social_platform, resolve_surface_platform
from .phone_profiles import PHONE_CATEGORIES, PhoneDevice
from .social_presentation import social_presentation
from .email_presentation import email_presentation
from .chat_presentation import chat_presentation
from .webpage_presentation import webpage_presentation
from .forum_presentation import forum_presentation
from .addressing import resolve_web_address
from .presentation_policy import validate_visible_content, validate_presentation_html
from .time_presentation import capture_clock, format_time
from .temporal_context import display_time, prepare_time_content, validate_time_html
from .record_formats import RECORD_TYPES, record_presentation


SCREEN_CATEGORIES = {'messaging', 'social_media', 'video_comments', 'video_platform', 'blogs',
                     'blog', 'customer_service', 'forums', 'forum', 'visual_text',
                     'product_labels', 'signs', 'subtitles', 'email', 'webpage'}
@dataclass(frozen=True)
class TemplateSpec:
    template_id: str
    category: str
    html_file: str
    css_file: str
    default_format: str
    supported_formats: tuple[str, ...] = ('png', 'pdf', 'html')
    shared_css: tuple[str, ...] = ()


def _layout(name):
    if name == 'messaging':
        return 'messaging.html', 'messaging.css'
    if name in ('medical', 'medical_record', 'test_result', 'prescription'):
        return 'medical.html', 'medical.css'
    if name == 'insurance':
        return 'insurance.html', 'insurance.css'
    if name == 'financial':
        return 'financial.html', 'financial.css'
    return ('screen.html' if name in SCREEN_CATEGORIES else 'report.html'), 'artifact.css'


SPECS = {
    name: TemplateSpec(name, name, *_layout(name),
                       'png' if name in SCREEN_CATEGORIES else 'pdf',
                       ('png','pdf') if name=='document' else ('png','pdf','html'))
    for name in (
        'messaging', 'social_media', 'video_comments', 'video_platform', 'blogs', 'blog',
        'customer_service', 'forums', 'forum', 'visual_text', 'document',
        'medical', 'insurance', 'financial', 'corporate', 'civil_records', 'civil_record', 'immigration',
        'legal', 'personal_letters', 'product_labels', 'signs', 'interview_transcripts',
        'fiction', 'subtitles', 'therapy_worksheets', 'recovery_stories',
        'birth_certificate', 'marriage_certificate', 'divorce_certificate', 'death_certificate',
        'immigration_form', 'contract', 'court_filing', 'medical_record', 'test_result',
        'prescription', 'novel', 'fan_fiction', 'creative_manuscript',
        'news_investigation', 'police_report', 'data_table', 'personal_journal',
        'creative', 'investigation',
    )
}


PLATFORM_SPECS = {
    (category, platform): TemplateSpec(platform, category, f'{platform}.html', f'{platform}.css', 'png')
    for category in ('social_media', 'video_platform', 'video_comments')
    for platform in GENERATION_SCOPES['video_platform' if category == 'video_comments' else category]
    if platform != 'dating_profile'
}

RECORD_SPECS = {
    (category, kind): TemplateSpec(f'{category}__{kind}', category, 'record.html', 'record.css', 'pdf', ('pdf',))
    for category, kind in RECORD_TYPES
}


def _desktop_spec(category, platform, surface):
    if category == 'messaging' and platform == 'ai_chatbot':
        return TemplateSpec(f'{surface}__{category}__{platform}', category, 'desktop_ai_chatbot.html',
                            'desktop_ai_chatbot.css', 'png', ('png','html'), ('desktop.css',))
    if category == 'messaging' and platform in {'slack', 'microsoft_teams'}:
        return TemplateSpec(f'{surface}__{category}__{platform}', category,
                            f'desktop_{platform}.html', f'desktop_{platform}.css', 'png', shared_css=('desktop.css',))
    if category == 'forum' and platform == 'yahoo_news_comments':
        return TemplateSpec(f'{surface}__{category}__{platform}', category, 'desktop_yahoo_news.html', 'desktop_yahoo_news.css', 'png', shared_css=('desktop.css',))
    if category == 'forum' and platform == 'yahoo_answers':
        return TemplateSpec(f'{surface}__{category}__{platform}', category, 'desktop_yahoo_answers.html', 'desktop_yahoo_answers.css', 'png', shared_css=('desktop.css',))
    if category == 'forum' and platform == 'quora':
        return TemplateSpec(f'{surface}__{category}__{platform}', category, 'desktop_quora.html', 'desktop_quora.css', 'png', shared_css=('desktop.css',))
    if category == 'forum' and platform == 'generic_forum':
        return TemplateSpec(f'{surface}__{category}__{platform}', category, 'desktop_forum_thread.html', 'desktop_forum_thread.css', 'png', shared_css=('desktop.css','desktop_webpage.css'))
    if category in {'social_media', 'video_platform'}:
        stem, shared = f'desktop_{platform}', ('desktop.css', 'desktop_social.css')
    elif category == 'webpage':
        stem, shared = f'desktop_{platform}', ('desktop.css', 'desktop_webpage.css')
    elif category in {'email', 'messaging'}:
        stem, shared = f'desktop_{category}', ('desktop.css',)
    else:
        return TemplateSpec(f'{surface}__{category}__{platform}', category,
                            'desktop_placeholder.html', 'desktop.css', 'png')
    return TemplateSpec(f'{surface}__{category}__{platform}', category,
                        f'{stem}.html', f'{stem}.css', 'png', shared_css=shared)


DESKTOP_SPECS = {
    (category, platform, surface): _desktop_spec(category, platform, surface)
    for (category, surface), platforms in DESKTOP_PLATFORMS.items() for platform in platforms
    if category != 'forum' or platform in {'generic_forum','quora','yahoo_answers','yahoo_news_comments'}
}


def desktop_context(category, platform, surface):
    labels = {'gmail': 'Gmail', 'outlook': 'Outlook', 'yahoo_mail': 'Yahoo Mail', 'apple_mail': 'Mail',
              'discord': 'Discord', 'telegram': 'Telegram', 'whatsapp': 'WhatsApp', 'imessage': 'Messages',
              'messenger': 'Messenger', 'slack': 'Slack', 'microsoft_teams': 'Microsoft Teams', 'ai_chatbot': 'Assistant',
              'reddit': 'Reddit', 'instagram': 'Instagram', 'x': 'X',
              'youtube_comments': 'YouTube', 'livestream_chat': 'YouTube'}
    host = {'email': 'mail.atrium.example', 'messaging': 'chat.atrium.example',
            'social_media': 'circle.atrium.example', 'video_platform': 'video.atrium.example',
            'video_comments': 'video.atrium.example'}.get(category, 'pages.atrium.example')
    return dict(surface=surface, platform=platform, app_title=labels.get(platform, 'Atrium Pages'), address=host)


class _ResourceGuard(HTMLParser):
    def __init__(self, trusted_images=None):
        super().__init__()
        self.disallowed = []
        self.trusted_images = trusted_images
        self.image_placements = []
        self.in_style = False

    def handle_starttag(self, tag, attrs):
        if len(attrs) != len({key for key, _ in attrs}):
            self.disallowed.append('duplicate attributes')
        if tag == 'style':
            self.in_style = True
        if tag == 'meta' and dict(attrs).get('http-equiv', '').lower() == 'refresh':
            self.disallowed.append('meta refresh')
        allowed_image = False
        if tag == 'img':
            if self.trusted_images is None:
                self.disallowed.append('untrusted image')
            else:
                self.image_placements.append(self.trusted_images.check_image(dict(attrs)))
                allowed_image = True
        if tag in ('script', 'iframe', 'object', 'embed', 'form'):
            self.disallowed.append(tag)
        for key, value in attrs:
            if allowed_image and key == 'src':
                continue
            if key == 'style' and value and re.search(r'url\s*\(|@import', value, re.I):
                self.disallowed.append('external style')
            if key.startswith('on') or (key in ('src', 'href', 'action', 'poster', 'srcset') or key.endswith(':href')) and value and not value.startswith('#'):
                self.disallowed.append(f'{tag}:{key}')

    def handle_endtag(self, tag):
        if tag == 'style':
            self.in_style = False

    def handle_data(self, data):
        if self.in_style and re.search(r'url\s*\(|@import', data, re.I):
            self.disallowed.append('external stylesheet resource')


def _safe_html(html, trusted_images=None):
    if trusted_images is not None:
        from .avatar_stage import TrustedAvatars

        if not isinstance(trusted_images, TrustedAvatars):
            raise ValueError('Image sources must come from the trusted local avatar stage')
    guard = _ResourceGuard(trusted_images)
    guard.feed(html)
    if guard.disallowed:
        raise ValueError('Template attempted to load an external or unsupported resource')
    if trusted_images is not None and (set(guard.image_placements) != set(trusted_images.plan['placements']) or len(guard.image_placements) != len(set(guard.image_placements))):
        raise ValueError('Avatar assets are unreferenced or duplicated in the rendered template')


class TemplateRegistry:
    def __init__(self, root=None):
        self.root = Path(root).resolve() if root else Path(__file__).parent / 'templates'
        self.env = Environment(loader=FileSystemLoader(self.root),
                               autoescape=select_autoescape(['html', 'xml']), undefined=StrictUndefined)

    def resolve(self, category, platform=None, surface='mobile'):
        if surface == 'mobile' and (category, platform) in RECORD_SPECS:
            return RECORD_SPECS[category, platform]
        if surface != 'mobile':
            canonical = 'video_platform' if category == 'video_comments' else category
            platform, _, _ = resolve_surface_platform(canonical, platform or '', '', surface)
            try:
                return DESKTOP_SPECS[canonical, platform, surface]
            except KeyError as error:
                raise ValueError(f'No desktop template registered for {category}/{platform}/{surface}') from error
        if category == 'messaging':
            platform, _, _ = resolve_surface_platform(category, platform or '', '', surface)
        if category not in SPECS:
            raise ValueError(f'No template registered for category: {category}')
        platform = resolve_social_platform(category, platform or '')
        if (category, platform) in PLATFORM_SPECS:
            return PLATFORM_SPECS[category, platform]
        return SPECS[category]

    def _stylesheet(self, spec):
        names = list(dict.fromkeys(('artifact.css', *spec.shared_css, spec.css_file, 'theme.css')))
        if spec.template_id.startswith('desktop_') and (spec.category in {'email','messaging','forum','social_media','video_platform'} or spec.template_id.endswith('__webpage__forum_thread')) and (self.root/'activity.css').is_file():
            names.append('activity.css')
        stylesheet = '\n'.join((self.root / name).read_text(encoding='utf-8') for name in names)
        if re.search(r'(?i)@import|url\s*\(', stylesheet):
            raise ValueError('Template stylesheet references an external resource')
        return stylesheet

    def fingerprint(self, category, platform=None, surface='mobile'):
        spec = self.resolve(category, platform, surface)
        sources = self.env.loader.get_source(self.env, spec.html_file)[0]
        if surface != 'mobile':
            pending, dependencies = [spec.html_file], {}
            while pending:
                name = pending.pop()
                if name in dependencies:
                    continue
                source = self.env.loader.get_source(self.env, name)[0]
                dependencies[name] = source
                referenced = list(meta.find_referenced_templates(self.env.parse(source)))
                if None in referenced:
                    raise ValueError('Desktop templates require static local dependencies')
                pending.extend(referenced)
            sources = spec.template_id + '\x00' + '\x00'.join(name + '\x00' + dependencies[name] for name in sorted(dependencies))
        return hashlib.sha256(sources.encode() + self._stylesheet(spec).encode()).hexdigest()[:16]

    def render_html(self, content, category, platform=None, marker=False, language='en', theme='light', surface='mobile'):
        if not isinstance(content,dict) or not content.get('title'):
            raise ValueError('Structured content requires a title')
        if category in SCREEN_CATEGORIES or content.get('time_presentation'):
            content=prepare_time_content(content,locale=language,record=(category,platform) in RECORD_TYPES)
        time_context=content.get('time_presentation')
        if surface != 'mobile':
            platform, _, _ = resolve_surface_platform('video_platform' if category == 'video_comments' else category,
                                                      platform or '', '', surface)
        spec = self.resolve(category, platform, surface)
        if not isinstance(content, dict) or not content.get('title'):
            raise ValueError('Structured content requires a title')
        if not re.fullmatch(r'[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*', language):
            raise ValueError('Invalid document language')
        if theme not in ('light', 'dark'):
            raise ValueError('Unknown visual theme')
        stylesheet = self._stylesheet(spec)
        template = self.env.get_template(spec.html_file)
        online_discussion=category in {'forum','forums','blog','blogs'} and any(person.get('handle_recipe_version') for person in [content.get('identity') or {},*content.get('identities',[])])
        presentation = social_presentation(content, platform,time_context=time_context) if category in {'social_media', 'video_platform', 'video_comments'} or online_discussion else None
        email = email_presentation(content,time_context=time_context) if category == 'email' else None
        chat = chat_presentation(content, platform,time_context=time_context,language=language) if category == 'messaging' and surface != 'mobile' else None
        webpage = webpage_presentation(content,time_context=time_context) if category == 'webpage' else forum_presentation(content,platform,time_context=time_context) if category == 'forum' and surface == 'desktop_web' else None
        record = record_presentation(content, category, platform) if (category, platform) in RECORD_TYPES else None
        desktop = desktop_context(category, platform, surface)
        address=resolve_web_address(content,category,platform,surface)
        if webpage:
            desktop.update(app_title=webpage['site_name'], address=webpage['host'])
        if address:
            desktop.update(address=address['address'],address_version=address['url_derivation_version'])
        policy=content.get('presentation_policy_version') or 1
        validate_visible_content(content)
        if policy==2 and surface=='desktop_web' and address is None:
            raise ValueError('New browser output requires its canonical version-2 address')
        html = template.render(presentation_policy_version=policy,content=content, category=category, platform=platform or category,
                               presentation=presentation, email=email, chat=chat, webpage=webpage, record=record, surface=surface,
                               desktop=desktop,activity_plan=content.get('activity_plan'),
                               time_context=time_context,format_time=lambda value,style='datetime':display_time(value,time_context,style),phone_clock=capture_clock(time_context) if time_context else '',
                               marker=marker, language=language, theme=theme, stylesheet=stylesheet)
        from .output_language import localize_html
        from .output_language import translation_map
        html = localize_html(html,language,translation_map(content))
        _safe_html(html)
        if surface!='mobile':
            validate_activity_html(html,content,chat=chat,email=email,presentation=presentation,webpage=webpage)
        if policy==2:
            validate_presentation_html(html)
        if time_context:
            validate_time_html(html)
        return html, spec, self.fingerprint(category, platform, surface)


def _browser_render(html, destination, output_format, width, height, raster_scale=1):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RuntimeError('Install Playwright and local Chromium to render screenshots') from error
    blocked = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=raster_scale,
                                          service_workers='block')
            def reject(route):
                blocked.append(route.request.url)
                route.abort()
            context.route('**/*', reject)
            page = context.new_page()
            page.set_content(html, wait_until='load')
            if blocked:
                raise ValueError('Template attempted a network request')
            overflow = page.evaluate('''() => {
                const clipped = [];
                const visible = (style) => style.display !== 'none' && style.visibility !== 'hidden' && Number(style.opacity) !== 0;
                const overlays = [...document.querySelectorAll('*')].filter(element => {
                    const style = getComputedStyle(element);
                    return visible(style) && ['fixed', 'sticky'].includes(style.position);
                });
                for (const required of document.querySelectorAll('[data-required]')) {
                    let invalid = !visible(getComputedStyle(required));
                    const walker = document.createTreeWalker(required, NodeFilter.SHOW_TEXT);
                    let node;
                    while ((node = walker.nextNode())) {
                        if (!node.textContent.trim()) continue;
                        if(node.parentElement.closest('[data-activity-kind]') && parseFloat(getComputedStyle(node.parentElement).fontSize)<11) invalid=true;
                        const range = document.createRange();
                        range.selectNodeContents(node);
                        const rects = [...range.getClientRects()];
                        if (!rects.length) invalid = true;
                        for (const rect of rects) {
                            if (rect.width <= 0 || rect.height <= 0 || rect.left < -1 || rect.top < -1 || rect.right > innerWidth + 1 || rect.bottom > innerHeight + 1) invalid = true;
                            for (let ancestor = node.parentElement; ancestor; ancestor = ancestor.parentElement) {
                                const style = getComputedStyle(ancestor);
                                const bounds = ancestor.getBoundingClientRect();
                                if (!visible(style)) invalid = true;
                                if(node.parentElement.closest('[data-activity-kind]') && (style.transform !== 'none' || Number(style.zoom || 1) < 1)) invalid = true;
                                if (/(auto|scroll|hidden|clip)/.test(style.overflowX) && (rect.left < bounds.left - 1 || rect.right > bounds.right + 1)) invalid = true;
                                if (/(auto|scroll|hidden|clip)/.test(style.overflowY) && (rect.top < bounds.top - 1 || rect.bottom > bounds.bottom + 1)) invalid = true;
                            }
                            for (const x of [rect.left + 1, (rect.left + rect.right) / 2, rect.right - 1]) {
                                const y = (rect.top + rect.bottom) / 2;
                                const top = document.elementFromPoint(x, y);
                                if (top && top !== node.parentElement && !top.contains(node.parentElement) && !node.parentElement.contains(top)) invalid = true;
                            }
                            for (const overlay of overlays) {
                                if (overlay.contains(node.parentElement) || node.parentElement.contains(overlay)) continue;
                                const style = getComputedStyle(overlay);
                                const boxes = [];
                                if (style.backgroundColor !== 'rgba(0, 0, 0, 0)' && style.backgroundColor !== 'transparent') boxes.push(overlay.getBoundingClientRect());
                                const overlayRange = document.createRange();
                                overlayRange.selectNodeContents(overlay);
                                if (overlay.textContent.trim()) boxes.push(...overlayRange.getClientRects());
                                for (const box of boxes) {
                                    const left = Math.max(rect.left, box.left);
                                    const right = Math.min(rect.right, box.right);
                                    const top = Math.max(rect.top, box.top);
                                    const bottom = Math.min(rect.bottom, box.bottom);
                                    if (right - left <= 1 || bottom - top <= 1) continue;
                                    const previous = overlay.getAttribute('style');
                                    try {
                                        overlay.style.setProperty('pointer-events', 'auto', 'important');
                                        const painted = document.elementFromPoint((left + right) / 2, (top + bottom) / 2);
                                        if (painted && (painted === overlay || overlay.contains(painted))) invalid = true;
                                    } finally {
                                        if (previous === null) overlay.removeAttribute('style');
                                        else overlay.setAttribute('style', previous);
                                    }
                                }
                            }
                        }
                    }
                    if (invalid) clipped.push(required.getAttribute('data-required') || required.tagName);
                }
                return {width: document.documentElement.scrollWidth > innerWidth,
                        height: document.documentElement.scrollHeight > innerHeight, clipped};
            }''')
            if overflow['width'] or output_format == 'png' and overflow['height']:
                raise ValueError('Template content overflows the requested viewport')
            if output_format == 'png' and overflow.get('clipped'):
                raise ValueError('Required text is clipped or covered: ' + ', '.join(overflow['clipped'][:10]))
            if output_format == 'png':
                page.screenshot(path=str(destination), full_page=False)
            else:
                page.pdf(path=str(destination), print_background=True,
                         width=f'{width}px', height=f'{height}px', prefer_css_page_size=False)
        finally:
            browser.close()


def _native_pdf(html, destination, native_library_dir=None):
    if native_library_dir:
        library = Path(native_library_dir).resolve()
        if not library.is_dir():
            raise ValueError('Native library directory does not exist')
        os.environ['DYLD_FALLBACK_LIBRARY_PATH'] = str(library)
    try:
        from weasyprint import HTML
    except OSError as error:
        raise RuntimeError('WeasyPrint native libraries are unavailable') from error
    def reject(url):
        raise ValueError('External resources are blocked during PDF rendering')
    HTML(string=html, url_fetcher=reject).write_pdf(destination)


def _clean_record_metadata(path, title):
    writer = PdfWriter(clone_from=path)
    writer.metadata = None
    writer.add_metadata({'/Title': title})
    writer.root_object.pop('/Metadata', None)
    writer.compress_identical_objects()
    stream = io.BytesIO()
    writer.write(stream)
    Path(path).write_bytes(stream.getvalue())


def _validate_pdf_content(reader, content, category=None, platform=None):
    from .record_formats import DATE_FIELDS, field_key
    time_context=content.get('time_presentation') if (category,platform) in RECORD_TYPES else None
    pages = [page.extract_text() or '' for page in reader.pages]
    if any(not text.strip() for text in pages):
        raise ValueError('PDF contains a page with no extractable text')
    extracted = re.sub(r'\s+', '', ''.join(pages)).casefold()
    expected = [content['title'], *content.get('paragraphs', [])]
    expected.extend(display_time(field['value'],time_context) if time_context and field_key(field.get('label','')) in DATE_FIELDS else field.get('value','') for field in content.get('fields',[]))
    expected.extend(message.get('text', '') for message in content.get('messages', []))
    if content.get('email'):
        email = email_presentation(content,time_context=content.get('time_presentation'))
        expected.extend((email['summary'], email['time'], email['mailbox']))
        for party in [email['sender'], *email['to'], *email['cc']]:
            expected.extend((party['name'], party['address']))
    if content.get('webpage'):
        webpage = webpage_presentation(content,time_context=content.get('time_presentation'))
        expected.extend((webpage['site_name'], webpage['host'], webpage['section'], webpage['author'], webpage.get('published_time',webpage['published_at'])))
        expected.extend(webpage['navigation'])
        for section in webpage['sections']:
            expected.extend((section['heading'], *section['paragraphs']))
        for card in webpage['cards']:
            expected.extend((card['title'], card['text']))
    for item in content.get('line_items', []):
        expected.extend((item.get('description', ''), str(item.get('quantity', '')),
                         f"{item.get('unit_price', 0):.2f}", f"{item.get('total', 0):.2f}"))
    if content.get('line_items'):
        expected.append(f"{sum(item.get('total', 0) for item in content['line_items']):.2f}")
    for table in content.get('tables', []):
        expected.append(table.get('title', ''))
        expected.extend(column.get('label', '') for column in table.get('columns', []))
        expected.extend(display_time(value,time_context) if time_context and table['columns'][index]['key']=='timestamp' else str(value) for row in table.get('rows',[]) for index,value in enumerate(row) if value is not None)
    for value in expected:
        if value and re.sub(r'\s+', '', str(value)).casefold() not in extracted:
            raise ValueError('PDF is missing expected content or supported glyphs')


def render_local(content, category, output_path, output_format=None, platform=None, renderer=None,
                 viewport=None, marker=False, language='en', registry=None, native_library_dir=None,
                 theme='light', surface='mobile', requested_alias='', request_version=1,
                 device_profile=None, os_family=None, device=None, capture_count=None, mockup=False,
                 captured_at=None, max_captures=24, profile_pictures=False, avatar_style=None,
                 avatar_root=None, avatar_job_id='', avatar_chat_id='', avatar_generator=None, image_generation=False, product_image=None):
    if request_version not in (1, 2):
        raise ValueError('Unsupported rendering request version')
    if output_format=='html':
        content=dict(content,presentation_policy_version=2)
    phone = {}
    if request_version == 2:
        category = {'video_comments': 'video_platform', 'forums': 'forum', 'blogs': 'blog'}.get(category, category)
        if category not in PHONE_CATEGORIES or surface != 'mobile':
            raise ValueError('Version-2 phone rendering requires an in-scope mobile category')
        if output_format not in (None, 'png','html'):
            raise ValueError('Version-2 phone output supports PNG and an HTML companion')
        selected = device.profile if isinstance(device, PhoneDevice) else device.get('profile') if isinstance(device, dict) else None
        phone = dict(device_profile=device_profile or selected or 'iphone_island',
                     os_family=os_family, device=device)
    elif device_profile is not None or os_family is not None or device is not None:
        raise ValueError('Phone device options require request_version: 2')
    visual = VisualParameters.model_validate(dict(surface=surface, theme=theme, **phone,
                                                  **(dict(width=viewport[0], height=viewport[1]) if viewport else {})))
    platform, _, requested_alias = resolve_surface_platform(
        'video_platform' if category == 'video_comments' else category, platform or '', '', surface, requested_alias)
    if request_version == 2 and platform == 'imessage' and visual.os_family != 'ios':
        raise ValueError('iMessage requires an iPhone device_profile')
    if request_version==2 or category in SCREEN_CATEGORIES or output_format=='png':
        content=prepare_time_content(content,locale=language,captured_at=captured_at,record=(category,platform) in RECORD_TYPES)
    if request_version==2 and output_format=='html':
        if image_generation or product_image:
            raise ValueError('Image generation currently supports phone PNG only')
        from .html_export import render_phone_export
        return render_phone_export(content,category,output_path,visual.device,platform,theme,language,captured_at,requested_alias,
                                   profile_pictures,avatar_style,avatar_root,avatar_job_id,avatar_chat_id,avatar_generator)
    if request_version == 2:
        from .phone_rendering import render_phone_set

        return render_phone_set(content, category, output_path, visual.device, platform, theme, language,
                                capture_count, mockup, captured_at, max_captures, requested_alias,
                                profile_pictures, avatar_style, avatar_root, avatar_job_id, avatar_chat_id, avatar_generator,
                                image_generation=image_generation, product_image=product_image)
    if profile_pictures:
        raise ValueError('Avatars require version-2 mobile phone rendering')
    registry = registry or TemplateRegistry()
    address=resolve_web_address(content,category,platform,surface)
    html, spec, version = registry.render_html(content, category, platform, marker, language, theme, surface)
    output_format = output_format or spec.default_format
    if output_format not in spec.supported_formats:
        raise ValueError('Template does not support requested format')
    if output_format=='html':
        from .html_export import prepare_export,save_export
        document,expected,_=prepare_export(html,content)
        metadata=dict(template_id=spec.template_id,template_version=version,platform=platform or '',surface=surface,requested_alias=requested_alias,
                      viewport=dict(width=visual.width,height=visual.height))
        if address:metadata['web_address']=address
        if content.get('time_presentation'):metadata['time_presentation']=content['time_presentation']
        return save_export(document,expected,output_path,metadata)
    renderer = renderer or ('playwright' if output_format == 'png' or spec.default_format == 'png' else 'weasyprint')
    if output_format == 'png' and renderer != 'playwright' or renderer not in ('playwright', 'weasyprint'):
        raise ValueError('Unsupported renderer and format combination')
    width, height = visual.width, visual.height
    raster_scale = visual.device.raster_scale if visual.device else 1
    if not (isinstance(width, int) and isinstance(height, int) and 200 <= width <= 4096 and 200 <= height <= 4096):
        raise ValueError('Viewport dimensions must be integers between 200 and 4096')
    path = Path(output_path)
    if path.suffix.lower() != f'.{output_format}':
        raise ValueError('Output path extension must match requested format')
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=path.suffix, delete=False) as stream:
            temporary = Path(stream.name)
        if renderer == 'playwright':
            if request_version == 2:
                _browser_render(html, temporary, output_format, width, height, raster_scale=raster_scale)
            else:
                _browser_render(html, temporary, output_format, width, height)
        else:
            _native_pdf(html, temporary, native_library_dir)
        if output_format == 'pdf' and ((category, platform) in RECORD_TYPES or content.get('presentation_policy_version')==2):
            _clean_record_metadata(temporary, content['title'])
        raw = temporary.read_bytes()
        if output_format == 'png':
            if len(raw) < 24 or raw[:8] != b'\x89PNG\r\n\x1a\n':
                raise ValueError('Renderer did not produce a valid PNG')
            rendered_width, rendered_height = struct.unpack('>II', raw[16:24])
            if (rendered_width, rendered_height) != (width * raster_scale, height * raster_scale):
                raise ValueError('PNG dimensions do not match the viewport')
            pages = None
        else:
            reader = PdfReader(temporary)
            if reader.is_encrypted or not reader.pages:
                raise ValueError('Renderer did not produce a readable PDF')
            _validate_pdf_content(reader, content,category,platform)
            pages = len(reader.pages)
        os.replace(temporary, path)
        phone_metadata = dict(request_version=2, device_profile=visual.device_profile, os_family=visual.os_family,
                              device=visual.device.model_dump(), raster_scale=raster_scale,
                              pixel_dimensions=dict(width=width * raster_scale, height=height * raster_scale)) if visual.device else {}
        return {'path': str(path.resolve()), 'sha256': hashlib.sha256(raw).hexdigest(),
                **({'web_address':address} if address else {}),
                **({'time_presentation':content['time_presentation']} if content.get('time_presentation') else {}),
                'format': output_format, 'renderer': renderer, 'template_id': spec.template_id,
                'template_version': version, 'platform': platform or '', 'surface': surface,
                'requested_alias': requested_alias, 'viewport': {'width': width, 'height': height},
                'pages': pages, 'synthetic': True, **phone_metadata}
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
