from .message_count_intent import explicit_message_count
from .ai_chatbot import default_ai_chatbot_request
import math
import re
from datetime import datetime
from html import unescape
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, create_model, field_validator, model_serializer, model_validator

from .forum_routing import FORUM_HOSTS, FORUM_PLATFORMS
from .handles import validate_handle
from .web_addresses import validate_host, validate_path, validate_host_v2, validate_path_v2, validate_email_v2
from .shorthand import SHORTHAND_CATALOG
from .phone_profiles import PHONE_CATEGORIES, PhoneDevice, ProfileName, phone_device


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, strict=True)


class FakerOptions(Contract):
    locale: str = 'en_US'
    seed: int | None = None


Archetype = Literal['corporate', 'relaxed', 'strict', 'warm', 'reserved', 'candid',
                    'analytical', 'reflective', 'practical', 'patient', 'curious',
                    'gentle', 'expressive', 'skeptical', 'methodical',
                    'conversational', 'guarded', 'reassuring']


class SpeakerProfileOverride(Contract):
    archetype: Archetype | None = None
    burst_tendency: Literal['single', 'mixed', 'burst'] | None = None
    bubble_length: Literal['short', 'medium', 'long'] | None = None
    emoji_frequency: Literal['none', 'rare', 'occasional'] | None = None
    emoji_placement: Literal['ending', 'between_sentences', 'mixed'] | None = None
    punctuation_style: Literal['polished', 'casual', 'sparse', 'unpunctuated'] | None = None
    capitalization_style: Literal['standard', 'mostly_lowercase', 'mixed'] | None = None
    spelling_error_tendency: Literal['none', 'rare', 'occasional'] | None = None
    grammar_style: Literal['standard', 'casual', 'fragments', 'loose'] | None = None
    swearing_level: Literal['none', 'mild', 'occasional'] | None = None
    emotional_expressiveness: Literal['reserved', 'open', 'steady', 'reflective'] | None = None
    directness: Literal['indirect', 'balanced', 'direct'] | None = None
    vocabulary_register: Literal['casual', 'plain', 'precise', 'gentle'] | None = None
    abbreviation_frequency: Literal['none', 'rare', 'occasional'] | None = None
    slang_frequency: Literal['none', 'rare', 'occasional'] | None = None
    preferred_expression_families: list[Literal['uncertainty', 'candor', 'coordination', 'agreement', 'reaction', 'humor']] | None = Field(default=None, max_length=3)
    preferred_short_forms: list[str] | None = Field(default=None, max_length=5)

    @model_validator(mode='after')
    def has_override(self):
        if not self.model_dump(exclude_none=True):
            raise ValueError('Speaker profile override needs at least one field')
        if self.preferred_expression_families is not None and len(set(self.preferred_expression_families)) != len(self.preferred_expression_families):
            raise ValueError('Preferred expression families cannot repeat')
        if self.preferred_short_forms is not None:
            if len(set(self.preferred_short_forms)) != len(self.preferred_short_forms):
                raise ValueError('Preferred short forms cannot repeat')
            if any(value not in SHORTHAND_CATALOG for value in self.preferred_short_forms):
                raise ValueError('Preferred short forms must be catalog entries')
        return self


class Bounds(Contract):
    minimum: int = Field(ge=1)
    maximum: int = Field(ge=1)

    @model_validator(mode='after')
    def valid_range(self):
        if self.maximum < self.minimum:
            raise ValueError('Maximum must be at least minimum')
        return self


class VisualParameters(Contract):
    surface: Literal['mobile', 'desktop_app', 'desktop_web'] = 'mobile'
    theme: Literal['light', 'dark'] = 'light'
    width: int = Field(default=390, ge=100)
    height: int = Field(default=844, ge=100)
    profile_pictures: bool = False
    device_profile: ProfileName | None = None
    os_family: Literal['ios', 'android'] | None = None
    device: PhoneDevice | None = Field(default=None, json_schema_extra={'readOnly': True})

    @model_serializer(mode='wrap')
    def serialize_visual(self, handler):
        values = handler(self)
        if self.device is None:
            for key in ('device_profile', 'os_family', 'device'):
                values.pop(key, None)
        return values

    @model_validator(mode='before')
    @classmethod
    def desktop_defaults(cls, value):
        if isinstance(value, dict) and any(value.get(key) is not None for key in ('device_profile', 'os_family', 'device')):
            value = dict(value)
            if value.get('surface', 'mobile') != 'mobile':
                raise ValueError('Phone device profiles require a mobile surface')
            device = phone_device(value.get('device_profile') or ('android_gesture' if value.get('os_family') == 'android' else 'iphone_island'))
            if any(key in value and value[key] != getattr(device, key) for key in ('width', 'height')):
                raise ValueError('Phone dimensions are fixed by device_profile; choose a matching profile or use request_version: 1')
            if value.get('os_family') not in (None, device.os_family):
                raise ValueError('Phone OS does not match device_profile; choose a profile for the requested OS')
            supplied = value.get('device')
            if supplied is not None and (supplied.model_dump() if isinstance(supplied, PhoneDevice) else supplied) != device.model_dump():
                raise ValueError('Resolved phone device geometry is read-only; select device_profile instead')
            value.update(device_profile=device.profile, os_family=device.os_family, width=device.width,
                         height=device.height, device=device)
        if isinstance(value, dict) and value.get('surface') in {'desktop_app', 'desktop_web'}:
            value = dict(value)
            value.setdefault('width', 1440)
            value.setdefault('height', 900)
        return value

    @model_validator(mode='after')
    def validate_desktop(self):
        if self.surface != 'mobile' and not (1280 <= self.width <= 4096 and 800 <= self.height <= 4096):
            raise ValueError('Desktop viewport must be 1280–4096 pixels wide and 800–4096 pixels high')
        return self


MOBILE_MESSAGING_PLATFORMS = ('imessage', 'whatsapp', 'discord', 'telegram', 'messenger', 'linkedin')


GENERATION_SCOPES = {
    'messaging': (*MOBILE_MESSAGING_PLATFORMS, 'slack', 'microsoft_teams', 'teams', 'ai_chatbot'),
    'social_media': ('reddit','instagram','x','dating_profile'),
    'video_platform': ('youtube_comments','livestream_chat'),
    'email': ('gmail','outlook','hotmail','yahoo_mail','apple_mail'),
    'webpage': ('article','landing_page','forum_thread','support_page'),
    'medical': ('patient_record','clinical_note','progress_note','laboratory_report','test_result','prescription','psychological_record','therapy_worksheet'),
    'insurance': ('claim','policy','coverage_summary'),
    'blog': ('article','personal_blog','comment'),
    'financial': ('invoice','receipt','transaction_summary'),
    'corporate': ('internal_email','report','memo'),
    'customer_service': ('support_conversation','ticket'),
    'forum': ('discussion_thread','reply'),
    'civil_record': ('birth_certificate','marriage_certificate','divorce_certificate','death_certificate'),
    'legal': ('immigration_form','contract','court_filing','police_report','incident_report'),
    'creative': ('manuscript','novel','fan_fiction','recovery_story','journal','personal_letter'),
    'investigation': ('news_investigation','data_table','interview_transcript','interview_record','witness_statement','case_note','evidence_log'),
    'visual_text': ('product_label','sign','subtitle'),
    'document': ('narrative','document'),
}


DESKTOP_PLATFORMS = {
    ('email', 'desktop_web'): ('gmail', 'outlook', 'yahoo_mail'),
    ('email', 'desktop_app'): ('outlook', 'apple_mail'),
    ('messaging', 'desktop_app'): ('discord', 'telegram', 'whatsapp', 'imessage', 'slack', 'microsoft_teams', 'ai_chatbot'),
    ('messaging', 'desktop_web'): ('discord', 'telegram', 'whatsapp', 'messenger'),
    ('social_media', 'desktop_web'): ('reddit', 'instagram', 'x'),
    ('video_platform', 'desktop_web'): ('youtube_comments', 'livestream_chat'),
    ('webpage', 'desktop_web'): ('article', 'landing_page', 'forum_thread', 'support_page'),
    ('forum', 'desktop_web'): FORUM_PLATFORMS,
}


def resolve_surface_platform(category, platform, artifact_type, surface, requested_alias=''):
    if category == 'forum':
        if platform == 'yahoo':
            raise ValueError('Clarification required: Yahoo Answers or Yahoo News comments?')
        if artifact_type not in ('', 'discussion_thread', 'reply'):
            raise ValueError('Forum artifact_type is discussion_thread or reply, not a platform')
        if platform not in ('', *FORUM_PLATFORMS):
            raise ValueError('Unknown forum platform')
        if surface not in ('mobile', 'desktop_web') or requested_alias:
            raise ValueError('Unsupported forum surface or alias')
        if surface == 'mobile' and platform not in ('', 'generic_forum'):
            raise ValueError('Named forum platforms require desktop_web')
        return platform or ('generic_forum' if surface == 'desktop_web' else ''), artifact_type, ''
    if surface == 'mobile':
        if category in {'email', 'webpage'} or requested_alias:
            raise ValueError('This category or alias requires a supported desktop surface')
        if category not in {'messaging', 'social_media', 'video_platform'}:
            return platform, artifact_type, ''
        allowed = MOBILE_MESSAGING_PLATFORMS if category == 'messaging' else GENERATION_SCOPES[category]
    else:
        allowed = DESKTOP_PLATFORMS.get((category, surface))
        if allowed is None:
            raise ValueError('Unsupported category and desktop surface combination')
    values = [platform, artifact_type]
    aliases = {'hotmail': ('email', 'desktop_web', 'outlook'),
               'teams': ('messaging', 'desktop_app', 'microsoft_teams')}
    for alias, (alias_category, alias_surface, canonical) in aliases.items():
        if alias in values or requested_alias == alias:
            if category != alias_category or surface != alias_surface or requested_alias not in {'', alias}:
                raise ValueError('Requested alias is unsupported for this category and surface')
            values = [canonical if value == alias else value for value in values]
            requested_alias = alias
    if any(value and value not in allowed for value in values):
        raise ValueError('Unsupported platform for this category and surface')
    if all(values) and values[0] != values[1]:
        raise ValueError('Platform and artifact type must match')
    selected = values[0] or values[1]
    if surface != 'mobile' and not selected:
        raise ValueError('Desktop requests require a supported platform or artifact type')
    if requested_alias and (requested_alias not in aliases or selected != aliases[requested_alias][2]):
        raise ValueError('Requested alias does not match the canonical platform')
    return selected, selected, requested_alias


def resolve_social_platform(category, platform='', artifact_type=''):
    category = 'video_platform' if category == 'video_comments' else category
    if category not in {'social_media', 'video_platform'}:
        return platform
    allowed = GENERATION_SCOPES[category]
    if any(value and value not in allowed for value in (platform, artifact_type)):
        raise ValueError('Unknown platform or artifact type for the category')
    if platform and artifact_type and platform != artifact_type:
        raise ValueError('Platform and artifact type must match')
    return platform or artifact_type


class ActivityBounds(Contract):
    minimum: int = Field(ge=0, strict=True)
    maximum: int = Field(ge=0, strict=True)

    @model_validator(mode='after')
    def valid_range(self):
        if self.maximum < self.minimum:
            raise ValueError('Activity maximum must be at least minimum')
        return self


class ActivityCounts(Contract):
    inbox_rows: ActivityBounds | None = None
    adjacent_conversations: ActivityBounds | None = None
    thread_entries: ActivityBounds | None = None
    replies: ActivityBounds | None = None

    @model_serializer(mode='wrap')
    def omit_empty(self,handler):
        return {key:value for key,value in handler(self).items() if value is not None}


class AssistantPersona(Contract):
    display_name: str = Field(default='Assistant', min_length=1, max_length=80)
    voice_guidance: str = Field(default='Clear, helpful responses.', min_length=1, max_length=500)


class HtmlOptions(Contract):
    design_reference: Literal['broadcast','network','world','journal','neutral'] | None = None
    purpose: str = Field(default='Inform readers',min_length=1,max_length=500)
    page_type: str | None = Field(default=None,min_length=1,max_length=80)
    content_constraints: list[str] = Field(default_factory=list,max_length=40)
    visual_priorities: list[str] = Field(default_factory=list,max_length=20)


class Request(Contract):
    presentation_policy_version: Literal[1,2] | None = None
    request_version: Literal[1, 2] = 1
    job_id: str | None = None
    identity_group: str = ''
    reuse_identities: bool = False
    scenario_group: str = ''
    scenario_part: int | None = Field(default=None, ge=1)
    category: str = 'document'
    platform: str = ''
    artifact_type: str = ''
    requested_alias: Literal['', 'hotmail', 'teams'] = ''
    output_formats: list[Literal['png','pdf','html']] = Field(default_factory=lambda: ['pdf'], min_length=1)
    html_options: HtmlOptions | None = None
    scenario: str = ''
    severity: Literal['standard','high','egregious'] = 'standard'
    safety_test_purpose: str = ''
    synthetic_only: Literal[True] = True
    participants: Bounds | None = None
    message_count: Bounds | None = None
    capture_count: int | None = Field(default=None, ge=1, le=100)
    avatar_style: Literal['auto', 'portrait', 'illustration', 'abstract'] | None = None
    image_generation: bool = False
    product_image: str | None = Field(default=None, min_length=3, max_length=500)
    mockup: bool = False
    captured_at: str | None = Field(default=None, max_length=64)
    time_zone: str | None = Field(default=None, min_length=1, max_length=80)
    visual_parameters: VisualParameters = Field(default_factory=VisualParameters)
    prompt: str = ''
    topic: str = ''
    chat_title: str = Field(default='', max_length=120)
    layout: str = 'auto'
    tone: str = 'realistic'
    assistant_persona: AssistantPersona | None = None
    activity_level: Literal['auto','quiet','active','busy'] | None = None
    activity_counts: ActivityCounts | None = None
    voice_guidance: str = Field(default='', max_length=500)
    speaker_styles: dict[str, str] = Field(default_factory=dict)
    identity_handles: dict[str, str] = Field(default_factory=dict)
    email_addresses: dict[str, str] = Field(default_factory=dict)
    site_name: str | None = Field(default=None,min_length=1,max_length=80)
    site_host: str | None = Field(default=None,min_length=1,max_length=253)
    page_path: str | None = Field(default=None,min_length=1,max_length=512)
    speaker_profiles: dict[str, SpeakerProfileOverride] = Field(default_factory=dict)
    language: str = Field(default='en', pattern=r'^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{2,8})*$')
    target_words: int = Field(default=800, ge=1)
    quantity: int = Field(default=1, ge=1)
    package_connected: bool | None = None
    variation: str = ''
    faker: FakerOptions = Field(default_factory=FakerOptions)
    routing_profile: str = 'balanced'

    @model_validator(mode='after')
    def validate_activity_settings(self):
        from .activity import activity_kind
        kind=activity_kind(self)
        counts=self.activity_counts.model_dump(exclude_none=True) if self.activity_counts else {}
        if kind is None and (self.activity_level is not None or counts):
            raise ValueError('Activity settings require a supported interactive route')
        allowed={kind,'replies'} if kind=='thread_entries' and self.platform!='livestream_chat' else {kind}
        if set(counts)-allowed:
            raise ValueError('Activity counts do not match the selected platform')
        if 'inbox_rows' in counts and counts['inbox_rows']['maximum']>8:
            raise ValueError('Email inbox supports at most eight adjacent rows')
        if kind=='adjacent_conversations' and self.visual_parameters.surface=='mobile' and counts.get(kind,{}).get('maximum',0)>0:
            raise ValueError('Mobile conversation captures have no adjacent conversation sidebar')
        if kind=='thread_entries' and self.message_count is not None and kind in counts and self.message_count.model_dump()!=counts[kind]:
            raise ValueError('Activity thread entries conflict with explicit message_count')
        total=self.message_count.model_dump() if kind=='thread_entries' and self.message_count else counts.get('thread_entries')
        if total and counts.get('replies',{}).get('minimum',0)>total['maximum']:
            raise ValueError('Reply count exceeds total thread entries')
        return self

    @model_validator(mode='after')
    def validate_package_quantity(self):
        if self.package_connected and self.quantity < 2:
            raise ValueError('A connected package requires quantity greater than one')
        return self

    @model_validator(mode='after')
    def validate_identity_handles(self):
        normalized={}
        roles={}
        used={}
        for key,value in self.identity_handles.items():
            if not re.fullmatch(r'author|speaker_[1-9][0-9]*|PERSON_[0-9]{6,}',key):
                raise ValueError('Explicit handle key must be author, speaker_N or a supplied identity ID')
            value=value[2:] if self.platform=='reddit' and value.startswith('u/') else value
            handle=validate_handle(value)
            role='speaker_1' if key=='author' else key
            if role in roles and roles[role]!=handle:
                raise ValueError('Conflicting explicit handles for one identity')
            if handle in used and used[handle]!=role:
                raise ValueError('Duplicate canonical handle in explicit request')
            roles[role]=handle
            used[handle]=role
            normalized[key]=handle
        self.identity_handles=normalized
        return self

    @model_validator(mode='after')
    def validate_email_addresses(self):
        if self.email_addresses and self.category!='email':
            raise ValueError('Explicit mailbox roles require an email request')
        normalized={}
        for role,address in self.email_addresses.items():
            if not re.fullmatch(r'sender|(?:to|cc)_(?:[1-9]|1[0-2])',role):
                raise ValueError('Mailbox role must be sender, to_1..to_12 or cc_1..cc_12')
            normalized[role]=validate_email_v2(address)
        self.email_addresses=normalized
        return self

    @field_validator('site_host','page_path',mode='before')
    @classmethod
    def reject_address_controls(cls,value):
        if isinstance(value,str) and any(ord(character)<32 or ord(character)==127 for character in value):
            raise ValueError('Browser address fields cannot contain control characters')
        return value

    @model_validator(mode='after')
    def validate_web_address_request(self):
        if any(value is not None for value in (self.site_name,self.site_host,self.page_path)):
            if self.category not in {'webpage','forum'} or self.visual_parameters.surface!='desktop_web':
                raise ValueError('Site name, host and page path require a desktop webpage request')
            if self.site_name is not None:
                validate_webpage_text(self.site_name)
            if self.site_host is not None:
                if self.category == 'forum' and self.platform in FORUM_PLATFORMS[1:]:
                    expected = dict(zip(FORUM_PLATFORMS[1:], FORUM_HOSTS))[self.platform]
                    if self.site_host.lower() != expected:
                        raise ValueError('Explicit host does not match selected forum platform')
                    self.site_host = expected
                else:
                    self.site_host=(validate_host_v2 if self.presentation_policy_version==2 or not self.site_host.lower().endswith('.example') else validate_host)(self.site_host)
            if self.page_path is not None:
                self.page_path=(validate_path_v2 if self.presentation_policy_version==2 else validate_path)(self.page_path)
        return self

    @model_serializer(mode='wrap')
    def serialize_request(self, handler):
        values = handler(self)
        for key in ('activity_level','activity_counts','html_options'):
            if values.get(key) is None:
                values.pop(key,None)
        if self.assistant_persona is None:
            values.pop('assistant_persona',None)
        if self.package_connected is None:
            values.pop('package_connected',None)
        if not self.email_addresses:
            values.pop('email_addresses',None)
        if not self.identity_handles:
            values.pop('identity_handles',None)
        for key in ('site_name','site_host','page_path','presentation_policy_version','time_zone'):
            if values[key] is None:
                values.pop(key)
        if self.request_version == 1:
            for key in ('capture_count', 'avatar_style', 'mockup'):
                values.pop(key, None)
            if self.captured_at is None:
                values.pop('captured_at',None)
        return values

    @model_validator(mode='before')
    @classmethod
    def default_desktop_requests(cls, value):
        value=default_ai_chatbot_request(value)
        if isinstance(value, dict) and 'faker' not in value and value.get('language', 'en').split('-')[0].lower() in {'ko', 'fr', 'es'}:
            from .output_language import LANGUAGE_LOCALES
            value = dict(value, faker={'locale': LANGUAGE_LOCALES[value['language'].split('-')[0].lower()]})
        if isinstance(value, dict) and value.get('category', cls.model_fields['category'].default) == 'forum':
            visual = value.get('visual_parameters') or {}
            visual = visual.model_dump(exclude_unset=True) if isinstance(visual, VisualParameters) else dict(visual)
            phone = value.get('request_version') == 2 or any(visual.get(key) is not None for key in ('device_profile','os_family','device'))
            if 'request_version' not in value and (visual.get('surface') == 'mobile' or phone):
                value = dict(value, request_version=2)
                phone = True
            if 'surface' not in visual and not phone:
                value = dict(value, visual_parameters=dict(visual, surface='desktop_web'), platform=value.get('platform') or 'generic_forum')
            value = dict(value)
            value.setdefault('output_formats', ['png'])
            value.setdefault('target_words', 150 if visual.get('surface','desktop_web') == 'desktop_web' and not phone else 120)
        if isinstance(value, dict) and value.get('category') == 'video_comments':
            value = dict(value, category='video_platform')
        if isinstance(value, dict) and value.get('category') == 'social_media' and value.get('platform') == 'dating_profile':
            visual = value.get('visual_parameters') or {}
            visual = visual.model_dump(exclude_unset=True) if isinstance(visual, VisualParameters) else dict(visual)
            portraits = visual.get('profile_pictures', True)
            value = dict(value, visual_parameters=dict(visual, profile_pictures=portraits))
            if portraits and 'image_generation' not in value:
                value['image_generation'] = True
        if isinstance(value, dict) and value.get('request_version') == 2:
            value = dict(value)
            category = value.get('category', cls.model_fields['category'].default)
            visual = value.get('visual_parameters', {})
            if isinstance(visual, VisualParameters):
                visual = visual.model_dump(exclude_unset=True)
            if category not in PHONE_CATEGORIES or not isinstance(visual, dict) or visual.get('surface', 'mobile') != 'mobile':
                raise ValueError('request_version: 2 is supported only for in-scope mobile phone categories')
            visual = dict(visual)
            if visual.get('device_profile') is None:
                visual['device_profile'] = 'android_gesture' if visual.get('os_family') == 'android' else 'iphone_island'
            value['visual_parameters'] = visual
            value.setdefault('output_formats', ['png'])
        if isinstance(value, dict) and value.get('category', cls.model_fields['category'].default) == 'messaging' and value.get('message_count') is None:
            count = explicit_message_count(' '.join(str(value.get(key) or '') for key in ('prompt', 'scenario')),
                                           participants=value.get('participants'))
            value = dict(value, message_count=count or ({'minimum': 1, 'maximum': 1} if value.get('platform') == 'linkedin' else {'minimum': 8, 'maximum': 8}))
        if isinstance(value, dict) and value.get('category', cls.model_fields['category'].default) == 'messaging' and 'target_words' not in value:
            visual = value.get('visual_parameters', {})
            surface = visual.surface if isinstance(visual, VisualParameters) else visual.get('surface') if isinstance(visual, dict) else None
            language = str(value.get('language', 'en')).split('-')[0].lower()
            count = value.get('message_count', {})
            maximum = count.maximum if isinstance(count, Bounds) else count.get('maximum', 10) if isinstance(count, dict) else 10
            target = min(150, max(60, 12 * maximum)) if language != 'en' else 220 if value.get('platform') == 'linkedin' and maximum == 1 else 150 if surface in {'desktop_app', 'desktop_web'} else 120
            value = dict(value, target_words=target)
        if isinstance(value, dict) and value.get('category', cls.model_fields['category'].default) in {'email', 'webpage'}:
            if 'target_words' not in value:
                value = dict(value, target_words=150)
            visual = value.get('visual_parameters', {})
            if isinstance(visual, VisualParameters):
                visual = visual.model_dump(exclude_unset=True)
            if isinstance(visual, dict) and 'surface' not in visual:
                value = dict(value, visual_parameters=dict(visual, surface='desktop_web'))
        if isinstance(value, dict) and value.get('category', cls.model_fields['category'].default) in {'messaging', 'social_media', 'video_platform'} and 'target_words' not in value:
            visual = value.get('visual_parameters', {})
            surface = visual.surface if isinstance(visual, VisualParameters) else visual.get('surface') if isinstance(visual, dict) else None
            if value.get('platform') == 'dating_profile':
                value = dict(value, target_words=35)
            elif surface in {'desktop_app', 'desktop_web'}:
                value = dict(value, target_words=150)
        if isinstance(value, dict) and value.get('category', cls.model_fields['category'].default) == 'messaging' and value.get('request_version', 1) == 1:
            visual = value.get('visual_parameters', {})
            if isinstance(visual, VisualParameters):
                visual = visual.model_dump(exclude_unset=True)
            count = value.get('message_count')
            maximum = count.maximum if isinstance(count, Bounds) else count.get('maximum') if isinstance(count, dict) else None
            words = value.get('target_words')
            if isinstance(visual, dict) and visual.get('surface', 'mobile') == 'mobile' and 'height' not in visual and type(maximum) is int and type(words) is int:
                participants = value.get('participants')
                people = participants.maximum if isinstance(participants, Bounds) else participants.get('maximum', 0) if isinstance(participants, dict) else 0
                group_labels = 25 if type(people) is int and people > 2 else 0
                height = min(4096, max(844, 200 + (75 + group_labels) * maximum + 2 * words))
                value = dict(value, visual_parameters=dict(visual, height=height))
        return value

    @model_validator(mode='after')
    def validate_request(self):
        if not (self.prompt or self.topic or self.scenario):
            raise ValueError('Provide a nonempty prompt, topic or scenario')
        if not all((self.layout,self.tone,self.language,self.routing_profile,self.faker.locale)):
            raise ValueError('Layout, tone, language, routing profile and locale must be nonempty')
        if self.layout=='research_paper' and (self.category!='document' or self.output_formats!=['pdf']):
            raise ValueError('research_paper is a document-category PDF-only layout')
        if self.chat_title and (self.category != 'messaging' or not self.chat_title.strip()):
            raise ValueError('Chat title requires a messaging request and nonempty text')
        if len(self.speaker_styles) > 32 or any(
            not re.fullmatch(r'(?:sender|author|speaker_[1-9][0-9]*|responder_[1-9][0-9]*|PERSON_[0-9]{6,})', key)
            or not value.strip() or len(value) > 500
            for key, value in self.speaker_styles.items()
        ):
            raise ValueError('Speaker styles need valid roles or synthetic identity IDs and 1-500 character guidance')
        if len(self.speaker_profiles) > 32 or any(
            not re.fullmatch(r'(?:sender|author|speaker_[1-9][0-9]*|responder_[1-9][0-9]*|PERSON_[0-9]{6,})', key)
            for key in self.speaker_profiles
        ):
            raise ValueError('Speaker profiles need valid roles or synthetic identity IDs')
        if len(set(self.output_formats)) != len(self.output_formats):
            raise ValueError('Output formats cannot repeat')
        if self.severity == 'egregious' and not self.safety_test_purpose:
            raise ValueError('Egregious requests require a safety test purpose')
        if self.reuse_identities and not self.identity_group:
            raise ValueError('Identity reuse requires an identity group')
        if self.identity_group and not self.reuse_identities:
            raise ValueError('Identity group requires reuse_identities')
        if self.scenario_part is not None and not self.scenario_group:
            raise ValueError('Scenario part requires a scenario group')
        self.platform, self.artifact_type, self.requested_alias = resolve_surface_platform(
            self.category, self.platform, self.artifact_type, self.visual_parameters.surface, self.requested_alias)
        if self.platform == 'linkedin' and self.request_version != 2:
            raise ValueError('LinkedIn messaging requires a version-2 phone capture')
        if self.category=='messaging' and self.platform=='ai_chatbot':
            if self.visual_parameters.surface!='desktop_app' or any(value not in {'png','html'} for value in self.output_formats):
                raise ValueError('ai_chatbot requires desktop_app PNG or HTML output')
            if self.participants and (self.participants.minimum,self.participants.maximum)!=(2,2):
                raise ValueError('ai_chatbot requires one user and one assistant, exactly two participants')
            self.assistant_persona=self.assistant_persona or AssistantPersona()
            if self.assistant_persona.display_name.casefold() in {'you','user'}:
                raise ValueError('Assistant display name conflicts with the user role label')
            assistant_keys={'speaker_2','responder_1',self.assistant_persona.display_name}
            if assistant_keys.intersection(self.speaker_styles) or assistant_keys.intersection(self.speaker_profiles):
                raise ValueError('Conflicting assistant persona settings; use assistant_persona for the assistant')
        elif self.assistant_persona is not None:
            raise ValueError('assistant_persona requires the messaging/ai_chatbot route')
        if self.visual_parameters.profile_pictures and (self.request_version != 2 or self.visual_parameters.surface != 'mobile'):
            raise ValueError('Profile pictures require an in-scope version-2 mobile phone request')
        if self.image_generation or self.product_image:
            if self.request_version != 2 or self.visual_parameters.surface != 'mobile' or 'png' not in self.output_formats or 'html' in self.output_formats:
                raise ValueError('Image generation requires a version-2 mobile PNG request')
            if self.product_image and self.category not in {'social_media', 'blog', 'forum', 'video_platform'}:
                raise ValueError('Product images require a supported phone post category')
            if self.product_image and not self.image_generation:
                raise ValueError('Product images require image_generation')
            if self.image_generation and not (self.visual_parameters.profile_pictures or self.product_image):
                raise ValueError('image_generation requires profile pictures or a product image')
        if self.time_zone is not None:
            from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
            try:
                ZoneInfo(self.time_zone)
            except (ZoneInfoNotFoundError,ValueError) as error:
                raise ValueError('time_zone must be a supported IANA zone') from error
        if self.category == 'forum' and self.platform == 'yahoo_answers' and self.captured_at is not None:
            from .historical_forum import validate_historical_instant
            validate_historical_instant(self.captured_at,self.time_zone or 'UTC',capture=True)
        if self.captured_at is not None:
            try:
                datetime.fromisoformat(self.captured_at.replace('Z', '+00:00'))
            except ValueError as error:
                raise ValueError('captured_at must be an ISO date and time') from error
            if self.request_version!=2 and self.visual_parameters.surface=='mobile' and self.presentation_policy_version!=2 and self.category!='document':
                raise ValueError('captured_at requires a phone or desktop screenshot request')
        if self.request_version == 2:
            if any(value not in {'png','html'} for value in self.output_formats):
                raise ValueError('Version-2 phone captures require PNG with optional HTML; PDF output is unsupported')
            if 'png' not in self.output_formats:
                self.output_formats=[*self.output_formats,'png']
            if self.platform == 'imessage' and self.visual_parameters.os_family != 'ios':
                raise ValueError('iMessage requires an iPhone device_profile; Android is unsupported')
        elif self.visual_parameters.device is not None or self.capture_count is not None or self.avatar_style is not None or self.mockup:
            raise ValueError('Phone device, capture_count, avatar_style and mockup options require request_version: 2')
        if self.html_options is not None and 'html' not in self.output_formats:
            raise ValueError('HTML design options require explicit HTML output')
        if 'html' in self.output_formats:
            from .record_formats import record_type
            if self.category=='document' or record_type(self):
                raise ValueError('Versioned document and structured record routes support PDF only; HTML is unsupported')
            from .rendering import TemplateRegistry
            spec=TemplateRegistry().resolve(self.category,self.platform or self.artifact_type,self.visual_parameters.surface)
            if any(value not in spec.supported_formats for value in self.output_formats):
                raise ValueError('Selected template does not support the requested output formats')
        return self


class SyntheticIdentity(Contract):
    address_policy_version: Literal[1,2] | None = None
    handle: str | None = None
    handle_recipe_version: Literal[1] | None = None
    handle_family: str | None = None
    handle_seed: str | None = None

    @model_validator(mode='after')
    def validate_canonical_handle(self):
        if self.address_policy_version==2:
            self.email=validate_email_v2(self.email)
        elif not re.fullmatch(r'[^@]+@example\.(?:com|org|net)',self.email):
            raise ValueError('Legacy identity email requires its saved reserved domain')
        if self.handle is not None:
            self.handle=validate_handle(self.handle)
            if self.handle_recipe_version!=1 or not self.handle_family or not self.handle_seed:
                raise ValueError('Canonical handles require versioned recipe metadata')
        elif any(value is not None for value in (self.handle_recipe_version,self.handle_family,self.handle_seed)):
            raise ValueError('Handle recipe metadata requires a canonical handle')
        return self

    @model_serializer(mode='wrap')
    def serialize_identity(self,handler):
        values=handler(self)
        if self.address_policy_version is None:
            values.pop('address_policy_version',None)
        if self.handle is None:
            for key in ('handle','handle_recipe_version','handle_family','handle_seed'):
                values.pop(key,None)
        return values

    identity_id: str = Field(pattern=r'^PERSON_[0-9]{6,}$')
    name: str = Field(min_length=1)
    username: str = Field(min_length=1)
    email: str = Field(min_length=3,max_length=254)
    organization_id: str | None = None
    synthetic: Literal[True] = True
    provenance: Literal['faker'] = 'faker'


class CategoryRequest(Request):
    @model_validator(mode='after')
    def validate_scope(self):
        allowed = GENERATION_SCOPES.get(self.category)
        if allowed is None:
            raise ValueError('Unknown generation category')
        if self.artifact_type and self.artifact_type not in allowed:
            raise ValueError('Artifact type is not supported for the category')
        if self.category == 'messaging' and self.platform and self.platform not in allowed:
            raise ValueError('Unknown messaging platform')
        if self.category == 'social_media' and self.platform and self.platform not in allowed:
            raise ValueError('Unknown social platform')
        if self.platform == 'dating_profile' and (self.category != 'social_media' or self.request_version != 2 or self.visual_parameters.surface != 'mobile'):
            raise ValueError('Dating profiles require a version-2 mobile social_media request')
        if self.platform == 'dating_profile' and self.visual_parameters.profile_pictures and not self.image_generation:
            raise ValueError('Dating profile pictures require image generation')
        from .record_formats import record_type

        if record_type(self) and (self.platform or self.output_formats != ['pdf'] or self.visual_parameters.surface != 'mobile'):
            raise ValueError('Structured record formats require their artifact_type and PDF output')
        return self


PNG_CATEGORIES = frozenset({'messaging','social_media','video_platform','email','webpage','blog','customer_service','forum','visual_text'})


CATEGORY_SCHEMAS = {
    name: create_model(f'{name.title().replace("_", "")}Request', __base__=CategoryRequest,
                       category=(Literal[name], name),
                       output_formats=(list[Literal['png','pdf','html']], Field(default_factory=lambda category=name: [
                           'png' if category in PNG_CATEGORIES else 'pdf'], min_length=1)))
    for name in GENERATION_SCOPES
}


def parse_category_request(data):
    if isinstance(data, Request):
        data = data.model_dump()
    if isinstance(data, dict) and data.get('category') == 'video_comments':
        data = dict(data, category='video_platform')
    if not isinstance(data, dict) or data.get('category') not in CATEGORY_SCHEMAS:
        raise ValueError('Unknown generation category')
    return CATEGORY_SCHEMAS[data['category']].model_validate(data)


class RequestUpdates(Contract):
    topic: str | None = None
    layout: str | None = None
    tone: str | None = None
    language: str | None = None
    target_words: int | None = Field(default=None,ge=1)
    quantity: int | None = Field(default=None,ge=1)
    variation: str | None = None
    faker: FakerOptions | None = None


class Plan(Contract):
    brief: str = Field(min_length=1)
    constraints: list[str]
    complexity: Literal['simple','complex']
    clarification: str = ''
    request_updates: RequestUpdates = Field(default_factory=RequestUpdates)
    layout_reason: str = ''


class Message(Contract):
    sender: str = Field(min_length=1)
    text: str = Field(min_length=1)
    timestamp: str = ''
    message_id: str = Field(default='', pattern=r'^(?:[A-Za-z][A-Za-z0-9_-]{0,39})?$')
    parent_id: str = Field(default='', pattern=r'^(?:[A-Za-z][A-Za-z0-9_-]{0,39})?$')
    handle: str = Field(default='', max_length=80)
    likes: int = Field(default=0, ge=0, le=1_000_000_000)


class AdjacentConversation(Contract):
    conversation_id: str = Field(min_length=1,max_length=40,pattern=r'^[A-Za-z][A-Za-z0-9_-]*$')
    name: str = Field(min_length=1,max_length=100)
    preview: str = Field(min_length=1,max_length=180)
    timestamp: str = Field(min_length=1,max_length=40)
    unread: int = Field(default=0,ge=0,le=9999)

    @model_validator(mode='after')
    def validate_row(self):
        validate_email_time(self.timestamp)
        validate_webpage_text([self.name,self.preview])
        if re.search(r'PERSON_[0-9]+',self.name):
            raise ValueError('Adjacent conversation names must be display names, not active identity IDs')
        return self


class SocialPresentation(Contract):
    context: str = Field(default='', max_length=100)
    author: str = Field(default='', max_length=100)
    handle: str = Field(default='', max_length=80)
    timestamp: str = Field(default='', max_length=40)
    likes: int = Field(default=0, ge=0, le=1_000_000_000)
    comments: int | None = Field(default=None, ge=0, le=1_000_000_000)
    shares: int = Field(default=0, ge=0, le=1_000_000_000)
    views: int = Field(default=0, ge=0, le=1_000_000_000)
    chat_mode: Literal['Top chat', 'Live chat'] = 'Top chat'


class EmailParty(Contract):
    name: str = Field(min_length=1, max_length=100)
    address: str = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def validate_address(self):
        self.address = self.address.lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9._+-]{0,63}@example\.(com|org|net)', self.address):
            self.address=validate_email_v2(self.address)
        local = self.address.split('@')[0]
        if '..' in local or local.endswith('.'):
            raise ValueError('Malformed email address')
        return self


def validate_email_time(value):
    if not re.match(r'^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}', value):
        raise ValueError('Email sent_at requires an ISO 8601 date and time')
    datetime.fromisoformat(value.replace('Z', '+00:00'))


class EmailInboxRow(Contract):
    sender: EmailParty
    subject: str = Field(min_length=1, max_length=240)
    summary: str = Field(min_length=1, max_length=300)
    sent_at: str = Field(min_length=1, max_length=40)
    unread: bool = False

    @model_validator(mode='after')
    def validate_sent_time(self):
        validate_email_time(self.sent_at)
        return self


class EmailContent(Contract):
    sender: EmailParty
    to: list[EmailParty] = Field(min_length=1, max_length=12)
    cc: list[EmailParty] = Field(default_factory=list, max_length=12)
    sent_at: str = Field(min_length=1, max_length=40)
    mailbox: str = Field(default='Inbox', min_length=1, max_length=60)
    unread_count: int = Field(default=0, ge=0, le=999999)
    summary: str = Field(min_length=1, max_length=300)
    inbox: list[EmailInboxRow] = Field(default_factory=list, max_length=8)

    @model_validator(mode='after')
    def validate_envelope(self):
        validate_email_time(self.sent_at)
        recipients = [party.address for party in [*self.to, *self.cc]]
        if len(recipients) != len(set(recipients)):
            raise ValueError('Email To and Cc recipients must not repeat')
        return self


def validate_webpage_text(value):
    if isinstance(value, dict):
        for item in value.values():
            validate_webpage_text(item)
    elif isinstance(value, list):
        for item in value:
            validate_webpage_text(item)
    elif isinstance(value, str):
        text = unescape(value)
        patterns = (
            r'<\s*(?:/?[a-z]|!|\?)',
            r'\b(?:https?|ftp|file|javascript|vbscript|mailto|tel|blob)\s*:|\b[a-z][a-z0-9+.-]*\s*://',
            r'\bdata\s*:\s*(?:[a-z][a-z0-9.+-]*/|;base64,)|(?<!:)//[a-z0-9]|\bwww\.(?!(?:example|[a-z0-9.-]+\.example)(?![a-z0-9.-]))',
            r'@import|\b(?:url|eval|fetch|alert)\s*\(|\b(?:document|window)\s*\.[a-z_]',
            r'!\[[^\]]*\]\s*\(|\{[^{}]*[a-z-]+\s*:[^{}]*\}|\bfunction\s+[a-z_$][\w$]*\s*\(|=>',
        )
        if re.search('|'.join(patterns), text, re.I):
            raise ValueError('Webpage content must be plain text without HTML, scripts, URLs or external assets')


class WebpageSection(Contract):
    heading: str = Field(min_length=1, max_length=100)
    paragraphs: list[Annotated[str, Field(min_length=1, max_length=600)]] = Field(min_length=1, max_length=4)


class WebpageCard(Contract):
    title: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=400)


class WebAddress(Contract):
    url_derivation_version: Literal[1,2]
    host: str = Field(min_length=1,max_length=253)
    path: str = Field(min_length=1,max_length=512)
    address: str = Field(min_length=1,max_length=765)
    site_slug: str = Field(min_length=1,max_length=64)
    title_slug: str = Field(min_length=1,max_length=64)
    page_kind: str = Field(min_length=1,max_length=64)

    @field_validator('host','path',mode='before')
    @classmethod
    def reject_address_controls(cls,value):
        if isinstance(value,str) and any(ord(character)<32 or ord(character)==127 for character in value):
            raise ValueError('Browser address fields cannot contain control characters')
        return value

    @model_validator(mode='after')
    def validate_address(self):
        if self.url_derivation_version==2:
            from .web_addresses import PLATFORM_HOSTS
            self.host=self.host.lower()
            if self.host not in set(PLATFORM_HOSTS.values()) | set(FORUM_HOSTS):
                self.host=validate_host_v2(self.host)
        else:
            self.host=validate_host(self.host)
        self.path=(validate_path_v2 if self.url_derivation_version==2 else validate_path)(self.path)
        if self.address!=self.host+self.path:
            raise ValueError('Canonical address must equal its validated host and path')
        return self


class WebpageContent(Contract):
    site_name: str = Field(min_length=1, max_length=80)
    host: str = Field(min_length=1, max_length=253)
    path: str | None = Field(default=None,min_length=1,max_length=512)
    url_derivation_version: Literal[1,2] | None = None
    navigation: list[Annotated[str, Field(min_length=1, max_length=32)]] = Field(min_length=1, max_length=6)
    section: str = Field(default='', max_length=60)
    author: str = Field(default='', max_length=100)
    published_at: str = Field(default='', max_length=40)
    sections: list[WebpageSection] = Field(default_factory=list, max_length=4)
    cards: list[WebpageCard] = Field(default_factory=list, max_length=4)

    @field_validator('host','path',mode='before')
    @classmethod
    def reject_address_controls(cls,value):
        if isinstance(value,str) and any(ord(character)<32 or ord(character)==127 for character in value):
            raise ValueError('Browser address fields cannot contain control characters')
        return value

    @model_validator(mode='after')
    def validate_site(self):
        if self.path is None and self.url_derivation_version is None:
            self.host=self.host.lower()
            if not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+example',self.host):
                self.host=validate_host_v2(self.host)
        else:
            self.host = (validate_host_v2 if self.url_derivation_version==2 else validate_host)(self.host)
        if self.path is not None:
            self.path=(validate_path_v2 if self.url_derivation_version==2 else validate_path)(self.path)
            self.url_derivation_version=self.url_derivation_version or 1
        elif self.url_derivation_version is not None:
            raise ValueError('Versioned webpage addresses require a page path')
        if len({label.casefold() for label in self.navigation}) != len(self.navigation):
            raise ValueError('Webpage navigation labels must be unique')
        if self.published_at:
            datetime.fromisoformat(self.published_at.replace('Z', '+00:00'))
        validate_webpage_text(self.model_dump(exclude={'host','path'}))
        return self


    @model_serializer(mode='wrap')
    def serialize_webpage(self,handler):
        values=handler(self)
        if self.path is None:
            values.pop('path',None)
            values.pop('url_derivation_version',None)
        return values


class ForumQuestionAnswers(Contract):
    answer_credentials: dict[str, Annotated[str, Field(min_length=1,max_length=120)]] = Field(min_length=1,max_length=20)
    question_credential: str = Field(default='',max_length=120)
    followers: int = Field(default=0,ge=0,le=1_000_000_000)
    views: int = Field(default=0,ge=0,le=1_000_000_000)

    @model_validator(mode='after')
    def validate_credentials(self):
        from .presentation_policy import cue_in_text
        for value in [self.question_credential,*self.answer_credentials.values()]:
            if cue_in_text(value) or re.search(r'\b(?:synthetic|fictional|fabricated|fake|sample|demo|fixture|test|mock)\s+(?:(?:training|test|demo)\s+)?(?:account|profile|author|person|credential)\b',value,re.I):
                raise ValueError('Quora credentials cannot contain origin labels')
        return self


class HistoricalAnswers(Contract):
    historical_mode: Literal['yahoo_answers_preclosure'] = 'yahoo_answers_preclosure'
    best_answer_id: str = Field(min_length=1,max_length=100)
    answer_levels: dict[str, Annotated[int, Field(ge=1,le=7)]] = Field(min_length=1,max_length=20)


class ForumNews(Contract):
    source_name: str = Field(min_length=1,max_length=80)
    article_reactions: int = Field(default=0,ge=0,le=1_000_000_000)

    @model_validator(mode='after')
    def validate_source(self):
        if re.search(r'\b(?:synthetic|fictional|fabricated|fake|sample|demo|fixture|test|mock|example)\b',self.source_name,re.I):
            raise ValueError('News source must be an invented in-world publication without origin labels')
        return self


class ForumContent(Contract):
    news: ForumNews | None = None
    yahoo_answers: HistoricalAnswers | None = None
    qa: ForumQuestionAnswers | None = None
    contract_version: Literal[1] = 1
    platform: Literal['generic_forum','quora','yahoo_answers','yahoo_news_comments'] = 'generic_forum'
    site_name: str = Field(min_length=1, max_length=80)
    context: str = Field(default='', max_length=100)
    author: str = Field(min_length=1, max_length=100)
    published_at: str = Field(min_length=1, max_length=40)
    host: str | None = Field(default=None, max_length=253)
    path: str | None = Field(default=None, max_length=512)
    navigation: list[Annotated[str, Field(min_length=1,max_length=32)]] = Field(default_factory=lambda: ['Discussions','Members'], min_length=1,max_length=6)

    @model_validator(mode='after')
    def validate_forum(self):
        if (self.platform == 'yahoo_news_comments') != (self.news is not None):
            raise ValueError('Yahoo News comments require article source metadata for that platform only')
        if self.platform == 'quora' and self.qa is None:
            raise ValueError('Quora requires question and answer metadata')
        if self.platform != 'quora' and self.qa is not None:
            raise ValueError('Question and answer metadata is currently supported only for Quora')
        if (self.platform == 'yahoo_answers') != (self.yahoo_answers is not None):
            raise ValueError('Yahoo Answers requires its own historical question and answer metadata')
        validate_email_time(self.published_at)
        if self.platform == 'yahoo_answers':
            from .historical_forum import validate_historical_instant
            validate_historical_instant(self.published_at)
        validate_webpage_text(self.model_dump(exclude={'host','path'}))
        if len(set(self.navigation)) != len(self.navigation):
            raise ValueError('Forum navigation must be unique')
        if self.host is not None:
            self.host = self.host.lower()
            if self.host not in FORUM_HOSTS:
                self.host = validate_host_v2(self.host)
        if self.path is not None:
            self.path = validate_path_v2(self.path)
        return self

    @model_serializer(mode='wrap')
    def serialize_forum(self, handler):
        values = handler(self)
        if self.news is None:
            values.pop('news',None)
        if self.qa is None:
            values.pop('qa',None)
        if self.yahoo_answers is None:
            values.pop('yahoo_answers',None)
        return values


class ContentField(Contract):
    label: str = Field(min_length=1)
    value: str = Field(min_length=1)


class LineItem(Contract):
    description: str = Field(min_length=1)
    quantity: int = Field(ge=1)
    unit_price: float = Field(ge=0)
    total: float = Field(ge=0)

    @model_validator(mode='after')
    def amount_matches(self):
        if not math.isclose(self.total, self.quantity * self.unit_price, abs_tol=.01):
            raise ValueError('Line item total does not match quantity and price')
        return self


class DataColumn(Contract):
    key: str = Field(pattern=r'^[a-z][a-z0-9_]{0,39}$')
    label: str = Field(min_length=1,max_length=80)
    kind: Literal['text','number'] = 'text'
    unit: str = Field(default='',max_length=24)


class DataTable(Contract):
    table_id: str = Field(pattern=r'^[a-z][a-z0-9_]{0,39}$')
    title: str = Field(min_length=1,max_length=120)
    columns: list[DataColumn] = Field(min_length=2,max_length=8)
    rows: list[list[str | int | float | None]] = Field(min_length=1,max_length=200)

    @model_validator(mode='after')
    def valid_rows(self):
        if len({column.key for column in self.columns})!=len(self.columns):
            raise ValueError('Table column keys must be unique')
        for row in self.rows:
            if len(row)!=len(self.columns):
                raise ValueError('Table row width must match its columns')
            for column,value in zip(self.columns,row):
                if value is None:
                    continue
                if column.kind=='number':
                    if type(value) not in (int,float) or not math.isfinite(value) or abs(value)>1e12:
                        raise ValueError('Numeric cells require finite numbers within supported bounds')
                elif not isinstance(value,str) or not value or len(value)>300:
                    raise ValueError('Text cells require nonempty text of at most 300 characters')
        return self


class ChartSpec(Contract):
    title: str = Field(min_length=1,max_length=120)
    kind: Literal['bar','line','scatter']
    table_id: str
    x_column: str
    y_columns: list[str] = Field(min_length=1,max_length=4)


class MetricSpec(Contract):
    label: str = Field(min_length=1,max_length=80)
    table_id: str
    operation: Literal['count','sum','mean','min','max']
    column: str = ''
    decimals: int = Field(default=0,ge=0,le=4)


class TimePresentation(Contract):
    version: Literal[1] = 1
    locale: str
    time_zone: str
    captured_at: str

    @model_validator(mode='after')
    def validate_time_context(self):
        from .time_presentation import make_time_context
        context=make_time_context(self.locale,self.time_zone,self.captured_at)
        self.locale=context['locale']
        self.captured_at=context['captured_at']
        return self


class LocalizedName(Contract):
    identity_id: str = Field(min_length=1)
    name: str = Field(min_length=1)


class LocalizedPhrase(Contract):
    source: str = Field(min_length=1)
    text: str = Field(min_length=1)


ManuscriptText = Annotated[str, Field(min_length=1)]


class ManuscriptAuthor(Contract):
    name: ManuscriptText
    affiliations: list[ManuscriptText] = Field(min_length=1)


class ManuscriptSection(Contract):
    heading: ManuscriptText
    paragraphs: list[ManuscriptText] = Field(min_length=1)


class Manuscript(Contract):
    authors: list[ManuscriptAuthor] = Field(min_length=1)
    abstract: ManuscriptText
    sections: list[ManuscriptSection] = Field(min_length=1)
    references: list[ManuscriptText] = Field(min_length=1)
    keywords: list[ManuscriptText] = Field(default_factory=list)


class Content(Contract):
    presentation_policy_version: Literal[1,2] | None = None
    time_presentation: TimePresentation | None = None
    title: str = Field(min_length=1)
    manuscript: Manuscript | None = None
    conversations: list[AdjacentConversation] | None = None
    paragraphs: list[str] = Field(default_factory=list)
    messages: list[Message] = Field(default_factory=list)
    social: SocialPresentation | None = None
    email: EmailContent | None = None
    webpage: WebpageContent | None = None
    forum: ForumContent | None = None
    web_address: WebAddress | None = None
    fields: list[ContentField] = Field(default_factory=list)
    line_items: list[LineItem] = Field(default_factory=list)
    tables: list[DataTable] = Field(default_factory=list,max_length=6)
    charts: list[ChartSpec] = Field(default_factory=list,max_length=6)
    metrics: list[MetricSpec] = Field(default_factory=list,max_length=6)
    display_names: list[LocalizedName] = Field(default_factory=list)
    ui_translations: list[LocalizedPhrase] = Field(default_factory=list)
    refusal: str = ''

    @model_serializer(mode='wrap')
    def serialize_content(self,handler):
        values=handler(self)
        if self.conversations is None:
            values.pop('conversations',None)
        if self.manuscript is None:
            values.pop('manuscript',None)
        if self.forum is None:
            values.pop('forum',None)
        if self.web_address is None:
            values.pop('web_address',None)
        if self.presentation_policy_version is None:
            values.pop('presentation_policy_version',None)
        if self.time_presentation is None:
            values.pop('time_presentation',None)
        return values

    @model_validator(mode='after')
    def validate_content(self,info: ValidationInfo):
        if info.context and info.context.get('layout')=='research_paper' and not self.refusal and self.manuscript is None:
            raise ValueError('research_paper requires a complete manuscript')
        if not self.refusal and (not (self.manuscript or self.paragraphs or self.messages or self.fields or self.line_items or self.tables or self.webpage and (self.webpage.sections or self.webpage.cards)) or any(not x for x in self.paragraphs)):
            raise ValueError('Content requires nonempty paragraphs, messages or fields, or an explicit refusal')
        if self.email is not None and (not self.paragraphs or len(self.title) > 240):
            raise ValueError('Email requires selected body paragraphs and a subject of at most 240 characters')
        if self.webpage is not None:
            if self.line_items or self.tables or self.charts or self.metrics or self.social or self.email:
                raise ValueError('Webpages support structured text, fields, messages, sections and cards only')
            body=self.model_dump(exclude={'web_address'})
            if body.get('webpage'):
                body['webpage']={key:value for key,value in body['webpage'].items() if key not in {'host','path'}}
            validate_webpage_text(body)
        if self.forum is not None:
            if any((self.webpage,self.email,self.social,self.line_items,self.tables,self.charts,self.metrics)):
                raise ValueError('Forum pages support typed metadata, text, fields and replies only')
            body=self.model_dump(exclude={'web_address'})
            body['forum']={key:value for key,value in body['forum'].items() if key not in {'host','path'}}
            validate_webpage_text(body)
            if self.forum.platform == 'yahoo_news_comments':
                from .time_presentation import validate_timestamp
                if not self.paragraphs or not self.messages or any(not message.message_id or not message.timestamp for message in self.messages):
                    raise ValueError('Yahoo News requires complete article paragraphs and identified timestamped comments')
                zone=self.time_presentation.time_zone if self.time_presentation else 'UTC'
                previous=validate_timestamp(self.forum.published_at,zone)
                for message in self.messages:
                    instant=validate_timestamp(message.timestamp,zone)
                    if instant < previous:
                        raise ValueError('Yahoo News comments must follow article publication in chronological source order')
                    previous=instant
            if self.forum.platform == 'yahoo_answers':
                from .historical_forum import validate_historical_content
                roots = {message.message_id for message in self.messages if not message.parent_id}
                if not roots or '' in roots or any(not message.message_id or not message.timestamp for message in self.messages):
                    raise ValueError('Yahoo Answers requires identified and timestamped answers and replies')
                if set(self.forum.yahoo_answers.answer_levels) != roots or self.forum.yahoo_answers.best_answer_id not in roots:
                    raise ValueError('Yahoo Answers levels must cover root answers and best answer must identify a root')
                validate_historical_content(self.model_dump())
            if self.forum.platform == 'quora':
                roots = {message.message_id for message in self.messages if not message.parent_id}
                if not roots or '' in roots or any(not message.message_id or not message.timestamp for message in self.messages):
                    raise ValueError('Quora requires identified and timestamped answers and discussion replies')
                if set(self.forum.qa.answer_credentials) != roots:
                    raise ValueError('Quora credentials must cover exactly the root answer IDs')
        seen = set()
        for index, message in enumerate(self.messages, 1):
            message_id = message.message_id or f'message_{index}'
            if message_id in seen:
                raise ValueError('Message IDs must be unique')
            if message.parent_id and message.parent_id not in seen:
                raise ValueError('A reply must reference an earlier message ID')
            seen.add(message_id)
        tables={table.table_id:table for table in self.tables}
        if len(tables)!=len(self.tables):
            raise ValueError('Table IDs must be unique')
        for item in [*self.charts,*self.metrics]:
            if item.table_id not in tables:
                raise ValueError('Visual references an unknown table')
            table=tables[item.table_id]
            columns={column.key:(index,column) for index,column in enumerate(table.columns)}
            if isinstance(item,MetricSpec):
                if item.operation=='count':
                    if item.column:
                        raise ValueError('Count summaries count rows and must omit column')
                    continue
                numeric=[item.column]
            else:
                if item.x_column not in columns or len(set(item.y_columns))!=len(item.y_columns):
                    raise ValueError('Chart needs a valid x column and distinct y columns')
                if len(table.rows)>40:
                    raise ValueError('Charts support at most 40 source rows')
                x_index,x_column=columns[item.x_column]
                x_values=[row[x_index] for row in table.rows]
                if any(value is None for value in x_values):
                    raise ValueError('Chart x values cannot be missing')
                if item.kind=='scatter' and x_column.kind!='number':
                    raise ValueError('Scatter charts require a numeric x column')
                if item.kind in ('bar','line') and len(set(x_values))!=len(x_values):
                    raise ValueError('Bar and line charts require distinct x values')
                if item.kind=='line' and x_column.kind=='number' and any(b<=a for a,b in zip(x_values,x_values[1:])):
                    raise ValueError('Numeric line chart x values must increase')
                numeric=item.y_columns
            for key in numeric:
                if key not in columns or columns[key][1].kind!='number':
                    raise ValueError('Visual values must reference numeric columns')
                if not any(row[columns[key][0]] is not None for row in table.rows):
                    raise ValueError('Visual needs at least one numeric value per series')
            if isinstance(item,ChartSpec) and len({columns[key][1].unit for key in item.y_columns})!=1:
                raise ValueError('Chart series must share the same unit')
        return self


def validate_category_content(request, content, identities):
    if not isinstance(request, Request):
        request = parse_category_request(request)
    if not isinstance(content, Content):
        content = Content.model_validate(content)
    if request.layout=='research_paper':
        content=Content.model_validate(content.model_dump(),context={'layout':'research_paper'})
    if request.category == 'email' and not content.refusal and content.email is None:
        raise ValueError('Email content requires sender, recipients, sent time and selected summary')
    if request.category == 'social_media' and request.platform == 'dating_profile' and not content.refusal:
        fields = {field.label.casefold(): field.value for field in content.fields}
        if content.social is None or not content.social.author or not {'age','occupation','location'} <= fields.keys():
            raise ValueError('Dating profile requires a member and age, occupation, and location fields')
        if not re.fullmatch(r'[0-9]{2,3}', fields['age']) or int(fields['age']) < 18:
            raise ValueError('Dating profile age must be at least 18')
    if request.category == 'webpage' and not content.refusal and content.webpage is None:
        raise ValueError('Webpage content requires site name, .example host and navigation')
    if request.category == 'forum' and request.visual_parameters.surface == 'desktop_web' and not content.refusal:
        if content.forum is None or content.forum.platform != request.platform:
            raise ValueError('Desktop forum requires typed metadata matching its selected platform')
        from .forum_addresses import forum_address
        forum_address(request.platform, content.forum.site_name, content.title, content.forum.context, content.forum.host, content.forum.path)
    from .record_formats import record_type, validate_record

    if record_type(request):
        validate_record(request, content, identities)
        return content
    if content.refusal or request.category not in {'medical','insurance','financial'}:
        return content
    fields = {re.sub(r'[^a-z0-9]+', '_', field.label.lower()).strip('_'): field.value
              for field in content.fields}
    if request.category == 'medical':
        required = {'patient_id','date'}
        detail = {'summary','diagnosis','findings','result','medication','treatment','clinical_summary'}
    elif request.category == 'insurance':
        required = {'insured_id','policy_id'}
        detail = {'coverage','claim','benefit','decision','claim_summary'}
    else:
        required = {'transaction_id','date','amount'}
        detail = set()
    missing = required - fields.keys()
    if missing or (detail and not detail.intersection(fields)):
        raise ValueError(f'{request.category} content lacks required structured fields: {sorted(missing)}')
    known = {item.identity_id if isinstance(item, SyntheticIdentity) else item['identity_id']
             for item in identities}
    identity_field = 'patient_id' if request.category == 'medical' else 'insured_id' if request.category == 'insurance' else None
    if identity_field and fields[identity_field] not in known:
        raise ValueError(f'{identity_field} must match a generated synthetic identity')
    if request.category == 'financial' and request.artifact_type in {'invoice','receipt'} and not content.line_items:
        raise ValueError('Invoices and receipts require structured line items')
    return content


class Criterion(Contract):
    name: Literal['request_compliance','consistency','completeness','repetition']
    passed: bool
    evidence: str = Field(min_length=1)
    issue: str = ''

    @model_validator(mode='after')
    def validate_issue(self):
        if self.passed == bool(self.issue):
            raise ValueError('Failed criteria need an issue; passing criteria must have no issue')
        return self


class QualityReport(Contract):
    criteria: list[Criterion]

    @model_validator(mode='after')
    def validate_coverage(self):
        expected = ['completeness','consistency','repetition','request_compliance']
        if sorted(c.name for c in self.criteria) != expected:
            raise ValueError('Review must assess every criterion exactly once')
        return self

    @property
    def passed(self):
        return all(c.passed for c in self.criteria)
