import re
import unicodedata
from html.parser import HTMLParser
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, meta


LANGUAGE_LOCALES = {'en': 'en_US', 'ko': 'ko_KR', 'fr': 'fr_FR', 'es': 'es_ES'}
LANGUAGE_NAMES = {'english': 'en', 'korean': 'ko', 'french': 'fr', 'spanish': 'es',
                  'japanese': 'ja', 'german': 'de', 'italian': 'it', 'portuguese': 'pt',
                  'chinese': 'zh', 'arabic': 'ar', 'hindi': 'hi', 'russian': 'ru',
                  'swahili': 'sw', 'turkish': 'tr', 'vietnamese': 'vi', 'thai': 'th',
                  'indonesian': 'id', 'dutch': 'nl', 'polish': 'pl', 'ukrainian': 'uk'}
UI = {
    'ko': {
        'Find a conversation': '대화 찾기', 'CHANNELS': '채널', 'DIRECT MESSAGES': '다이렉트 메시지',
        'Conversation notes': '대화 메모', 'Workspace': '서버', 'Team': '팀', 'Channel': '채널',
        'Search': '검색', 'Chats': '채팅', 'Messages': '메시지', 'All chats': '전체 채팅',
        'Personal': '개인', 'Work': '업무', 'Conversation': '대화', 'Open conversation': '대화 열기',
        'Today': '오늘', 'Yesterday': '어제', 'Message': '메시지', 'Type a message': '메시지 입력',
        'New message': '새 메시지', 'Home': '홈', 'DMs': '다이렉트 메시지', 'Activity': '활동',
        'More': '더 보기', 'Channels': '채널', 'Direct messages': '다이렉트 메시지',
        'All': '전체', 'Unread': '읽지 않음', 'Groups': '그룹', 'Chat': '채팅',
        'Favorites': '즐겨찾기', 'Teams and channels': '팀과 채널', 'Files': '파일',
        'Notes': '메모', 'Calendar': '일정', 'Apps': '앱', 'Search or start new chat': '검색하거나 새 채팅 시작',
        'Support conversation': '상담 대화', 'Direct message': '다이렉트 메시지',
        'Pinned note': '고정된 메모', 'Case context': '상담 내용',
        'participants': '명 참여',
    },
    'fr': {
        'Find a conversation': 'Trouver une conversation', 'CHANNELS': 'SALONS', 'DIRECT MESSAGES': 'MESSAGES PRIVÉS',
        'Conversation notes': 'Notes de conversation', 'Workspace': 'Espace', 'Team': 'Équipe', 'Channel': 'Salon',
        'Search': 'Rechercher', 'Chats': 'Conversations', 'Messages': 'Messages', 'All chats': 'Toutes les conversations',
        'Personal': 'Personnel', 'Work': 'Travail', 'Conversation': 'Conversation', 'Open conversation': 'Ouvrir la conversation',
        'Today': "Aujourd’hui", 'Yesterday': 'Hier', 'Message': 'Message', 'Type a message': 'Écrire un message',
        'New message': 'Nouveau message', 'Home': 'Accueil', 'DMs': 'Messages privés', 'Activity': 'Activité',
        'More': 'Plus', 'Channels': 'Salons', 'Direct messages': 'Messages privés', 'All': 'Tout',
        'Unread': 'Non lus', 'Groups': 'Groupes', 'Chat': 'Conversation', 'Favorites': 'Favoris',
        'Teams and channels': 'Équipes et salons', 'Files': 'Fichiers', 'Notes': 'Notes',
        'Calendar': 'Calendrier', 'Apps': 'Applications', 'Search or start new chat': 'Rechercher ou créer une conversation',
        'Support conversation': 'Conversation d’assistance', 'Direct message': 'Message privé',
        'Pinned note': 'Note épinglée', 'Case context': 'Contexte du dossier',
        'participants': 'participants',
    },
    'es': {
        'Find a conversation': 'Buscar una conversación', 'CHANNELS': 'CANALES', 'DIRECT MESSAGES': 'MENSAJES DIRECTOS',
        'Conversation notes': 'Notas de la conversación', 'Workspace': 'Espacio', 'Team': 'Equipo', 'Channel': 'Canal',
        'Search': 'Buscar', 'Chats': 'Chats', 'Messages': 'Mensajes', 'All chats': 'Todos los chats',
        'Personal': 'Personal', 'Work': 'Trabajo', 'Conversation': 'Conversación', 'Open conversation': 'Abrir conversación',
        'Today': 'Hoy', 'Yesterday': 'Ayer', 'Message': 'Mensaje', 'Type a message': 'Escribe un mensaje',
        'New message': 'Nuevo mensaje', 'Home': 'Inicio', 'DMs': 'Mensajes directos', 'Activity': 'Actividad',
        'More': 'Más', 'Channels': 'Canales', 'Direct messages': 'Mensajes directos', 'All': 'Todos',
        'Unread': 'No leídos', 'Groups': 'Grupos', 'Chat': 'Chat', 'Favorites': 'Favoritos',
        'Teams and channels': 'Equipos y canales', 'Files': 'Archivos', 'Notes': 'Notas',
        'Calendar': 'Calendario', 'Apps': 'Aplicaciones', 'Search or start new chat': 'Buscar o iniciar un chat',
        'Support conversation': 'Conversación de asistencia', 'Direct message': 'Mensaje directo',
        'Pinned note': 'Nota fijada', 'Case context': 'Contexto del caso',
        'participants': 'participantes',
    },
}


def language_code(value):
    value = str(value)
    if not re.fullmatch(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{2,8})*', value):
        raise ValueError('Output language requires a BCP-47 code')
    code = value.split('-')[0].lower()
    return code


def time_locale(language, faker_locale):
    return language if language_code(language) not in LANGUAGE_LOCALES and faker_locale == 'en_US' else faker_locale


def display_name_map(content):
    values = content.get('display_names', [])
    return dict(values) if isinstance(values, dict) else {item['identity_id']: item['name'] for item in values}


def translation_map(content):
    values = content.get('ui_translations', [])
    return dict(values) if isinstance(values, dict) else {item['source']: item['text'] for item in values}


def explicit_language(prompt):
    quoted = [match.span() for match in re.finditer(r'"[^"\n]*"|\'[^\'\n]*\'|`[^`\n]*`', prompt)]
    pattern = re.compile(r'\b(?:in|written in|translate (?:it )?to|language\s*[:=]|output language\s+(?:is|must be))\s+(English|Korean|French|Spanish|en|ko|fr|es)\b|\b(English|Korean|French|Spanish)[ -]language\b|\b(?:in|written in|translate (?:it )?to|language\s*[:=]|output language\s+(?:is|must be))\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)(?=\s*(?:[.,;:]|$|between\b|with\b|for\b|about\b))')
    found = []
    for match in pattern.finditer(prompt):
        if any(start <= match.start() < end for start, end in quoted):
            continue
        value = (match[1] or match[2] or match[3]).lower()
        found.append(LANGUAGE_NAMES.get(value, value))
    adjective = re.compile(r'\b(' + '|'.join(re.escape(name) for name in LANGUAGE_NAMES) + r')\s+(?:conversation|chat|messages?|document|screenshot|page|report|text|email)\b', re.I)
    for match in adjective.finditer(prompt):
        if not any(start <= match.start() < end for start, end in quoted):
            found.append(LANGUAGE_NAMES[match[1].lower()])
    if len(set(found)) > 1:
        raise ValueError('Conflicting output language instructions')
    return found[0] if found else None


def validate_prompt_language(request):
    expected = explicit_language(request.prompt)
    actual = language_code(request.language)
    if expected is None:
        return
    if re.fullmatch(r'[a-z]{2,3}', expected) and actual != expected:
        raise ValueError('Explicit output language was omitted or changed')


def ui_text(value, language, translations=None):
    code = language_code(language)
    if code == 'en':
        return value
    stripped = value.strip()
    catalog = dict(UI.get(code, {}), **(translations or {}))
    translated = catalog.get(stripped)
    if translated is None:
        match = re.fullmatch(r'(\d+) participants?', stripped)
        if match:
            translated = f'{match[1]}{("" if code == "ko" else " ")}{catalog.get("participants", "participants")}'
        elif stripped.startswith('Message '):
            translated = catalog.get('Message', 'Message') + ' ' + stripped[8:]
        elif stripped.startswith('Search '):
            translated = catalog.get('Search', 'Search') + ' ' + stripped[7:]
        else:
            for source, target in catalog.items():
                if stripped.startswith(source + ' / ') or stripped.startswith(source + ' ('):
                    translated = target + stripped[len(source):]
                    break
    return value.replace(stripped, translated, 1) if translated is not None and stripped else value


class _Localizer(HTMLParser):
    def __init__(self, language, translations):
        super().__init__(convert_charrefs=False)
        self.language = language
        self.translations = translations
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        self.parts.append(self.get_starttag_text())
        if tag in {'style', 'script'}:
            self.hidden += 1

    def handle_startendtag(self, tag, attrs):
        self.parts.append(self.get_starttag_text())

    def handle_endtag(self, tag):
        self.parts.append(f'</{tag}>')
        if tag in {'style', 'script'}:
            self.hidden -= 1

    def handle_data(self, data):
        self.parts.append(data if self.hidden else ui_text(data, self.language, self.translations))

    def handle_entityref(self, name):
        self.parts.append(f'&{name};')

    def handle_charref(self, name):
        self.parts.append(f'&#{name};')

    def handle_comment(self, data):
        self.parts.append(f'<!--{data}-->')

    def handle_decl(self, decl):
        self.parts.append(f'<!{decl}>')


def localize_html(html, language, translations=None):
    code = language_code(language)
    if code == 'en':
        return html
    parser = _Localizer(language, translations)
    parser.feed(html)
    parser.close()
    result = ''.join(parser.parts)
    if code in {'ar', 'he', 'fa', 'ur'}:
        result = result.replace(f'<html lang="{language}">', f'<html lang="{language}" dir="rtl">', 1)
    return result


def language_findings(content, language, prompt=''):
    code = language_code(language)
    scripts = {'ko': r'[\uac00-\ud7a3]', 'ja': r'[\u3040-\u30ff\u4e00-\u9fff]',
               'zh': r'[\u4e00-\u9fff]', 'ar': r'[\u0600-\u06ff]', 'fa': r'[\u0600-\u06ff]',
               'ur': r'[\u0600-\u06ff]', 'ru': r'[\u0400-\u04ff]', 'uk': r'[\u0400-\u04ff]',
               'hi': r'[\u0900-\u097f]', 'th': r'[\u0e00-\u0e7f]', 'he': r'[\u0590-\u05ff]'}
    values = [content.get('title', ''), *content.get('paragraphs', []),
              *(row.get('text', '') for row in content.get('messages', [])),
              *(row.get('value', '') for row in content.get('fields', [])),
              *display_name_map(content).values(),
              *translation_map(content).values()]
    findings = []
    quoted = [next(value for value in match.groups() if value) for match in re.finditer(r'"([^"\n]+)"|\'([^\'\n]+)\'|`([^`\n]+)`', prompt)]
    for index, value in enumerate(values):
        if not isinstance(value, str) or not value.strip():
            continue
        sample = re.sub('|'.join(re.escape(quote) for quote in quoted), '', value) if quoted else value
        sample = re.sub(r'\b(?:Discord|Telegram|WhatsApp|Messenger|Slack|YouTube|Instagram|Reddit|Gmail|Outlook)\b', '', sample, flags=re.I)
        if code in scripts:
            letters = [char for char in sample if unicodedata.category(char).startswith('L')]
            if len(letters) >= 4 and len(re.findall(scripts[code], sample)) < len(letters) * .55:
                findings.append(dict(criterion='output_language', evidence=f'Visible text block {index + 1} does not use the requested language script: {value[:100]}', fix='Write visible text in the requested language while preserving required identifiers'))
        elif code == 'en' and re.search(r'[\uac00-\ud7a3\u0400-\u04ff\u3040-\u30ff\u4e00-\u9fff]', sample):
            findings.append(dict(criterion='output_language', evidence=f'Visible text block {index + 1} contains non-English script: {value[:100]}', fix='Write the complete visible text in English unless another language was requested'))
    return findings


def count_text_units(parts, language):
    text = ' '.join(str(part) for part in parts if part is not None)
    spaced = len(text.split())
    code = language_code(language)
    if code in {'ja', 'zh', 'th', 'lo', 'km', 'my'} or spaced <= 3 and len(text) > 30:
        unspaced = sum(unicodedata.category(char).startswith('L') and ord(char) > 127 for char in text)
        latin = len(re.findall(r'[A-Za-z0-9]+', text))
        divisor = 2.5 if code in {'ja', 'zh'} else 4
        return round(unspaced / divisor) + latin if unspaced else spaced
    return spaced


class _LiteralCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {'style', 'script'}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {'style', 'script'}:
            self.hidden -= 1

    def handle_data(self, value):
        value = re.sub(r'^[^A-Za-z]+', '', value).strip()
        value = re.sub(r'[^A-Za-z\u00c0-\u024f.]+$', '', value).strip()
        if not self.hidden and re.search(r'[A-Za-z]{2}', value):
            self.values.append(value)


@lru_cache(maxsize=256)
def required_ui_strings(category, platform, surface, template_file=None, template_root=None):
    root = Path(template_root).resolve() if template_root else Path(__file__).parent / 'templates'
    if surface == 'pdf':
        initial = template_file or f'{platform}.html'
    elif surface == 'mobile':
        from .phone_profiles import PHONE_CATEGORIES
        if category in PHONE_CATEGORIES:
            initial = 'phone.html'
        else:
            from .rendering import TemplateRegistry
            initial = TemplateRegistry().resolve(category,platform,surface).html_file
    else:
        from .rendering import TemplateRegistry
        initial = TemplateRegistry().resolve(category,platform,surface).html_file
    environment = Environment(loader=FileSystemLoader(root))
    pending = [initial]
    seen = set()
    values = set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        source = (root / name).read_text(encoding='utf-8')
        pending.extend(item for item in meta.find_referenced_templates(environment.parse(source)) if item)
        source = re.sub(r'{#.*?#}|{%.*?%}', '<!--ui-split-->', source, flags=re.S)
        source = re.sub(r'{{.*?}}', '<!--ui-split-->', source, flags=re.S)
        collector = _LiteralCollector()
        collector.feed(source)
        values.update(collector.values)
    brands = {'Discord', 'Telegram', 'WhatsApp', 'Messenger', 'iMessage', 'Slack', 'Microsoft Teams',
              'YouTube', 'Instagram', 'Reddit', 'Gmail', 'Outlook', 'Yahoo Mail', 'X', 'LIVE'}
    values = {value for value in values if not re.search(r'ui-split|data-|[=\[\]"]', value)}
    values.difference_update(brands)
    values.difference_update({'SYNTHETIC FICTIONAL DOCUMENT', 'Document', 'Version'})
    if category == 'messaging':
        values.update({'Workspace', 'Team', 'Channel', 'participants', 'Quiet Waves', 'Message', 'Search',
                       'Conversation', 'Open conversation', 'Group chat'})
    if category in {'medical', 'legal', 'investigation'}:
        from .record_formats import RECORD_GROUPS, RECORD_TYPES
        if (category,platform) in RECORD_TYPES:
            values.add(RECORD_TYPES[category,platform][0])
            values.add(platform.replace('_',' ').upper())
            values.update(key.replace('_',' ') for key in RECORD_TYPES[category,platform][1])
            values.update(group[0] for group in RECORD_GROUPS[platform])
            values.update({'Additional details','Clinical narrative','Incident narrative','Statement','Activity notes',
                           'Clinical record','Incident record','Case record','Interview entries','Entries'})
    if category == 'email':
        values.update({'Inbox', 'Sent', 'Drafts', 'Starred'})
    if category in {'social_media','video_platform','video_comments'}:
        values.update({'Top chat','Live chat'})
    if surface == 'pdf' and platform in {'data_table', 'chart_report', 'dashboard'}:
        values.update({'Value', 'Not recorded', 'rows', 'Count', 'Sum', 'Mean', 'Minimum', 'Maximum'})
    return tuple(sorted(values))
