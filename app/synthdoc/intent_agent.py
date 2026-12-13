from .output_format_intent import explicit_html_formats
from .activity import explicit_activity_inputs
from .template_selection import research_paper_intent
from .package_selection import connected_output_instruction
import json
import re
from typing import Literal

from pydantic import Field

from .config import public_data
from .ai_chatbot import ai_chatbot_intent
from .contracts import ActivityCounts, AssistantPersona, Bounds, Contract, DESKTOP_PLATFORMS, GENERATION_SCOPES, HtmlOptions, Request, SpeakerProfileOverride, VisualParameters, parse_category_request
from .phone_profiles import PHONE_CATEGORIES, ProfileName, materialize_request_version
from .web_addresses import validate_host_v2 as validate_host, validate_path_v2 as validate_path
from .presentation_policy import validate_requested_presentation
from .presentation_versions import explicit_email_addresses, record_policy_conflict
from .output_language import explicit_language, language_code
from .message_count_intent import explicit_message_count
from .forum_routing import materialize_forum_route, forum_prompt_route, FORUM_HOSTS


RECORD_INTENTS = (
    (r'\b(?:clinical|encounter) note\b', 'medical', 'clinical_note'),
    (r'\bprogress note\b', 'medical', 'progress_note'),
    (r'\b(?:laboratory|lab) report\b', 'medical', 'laboratory_report'),
    (r'\btest result\b', 'medical', 'test_result'),
    (r'\bpolice report\b', 'legal', 'police_report'),
    (r'\bincident report\b', 'legal', 'incident_report'),
    (r'\binterview record\b', 'investigation', 'interview_record'),
    (r'\bwitness statement\b', 'investigation', 'witness_statement'),
    (r'\bcase note\b', 'investigation', 'case_note'),
    (r'\b(?:evidence log|chain.of.custody log)\b', 'investigation', 'evidence_log'),
)


def explicit_record_intent(prompt):
    matches = {(category, kind) for pattern, category, kind in RECORD_INTENTS if re.search(pattern, prompt, re.I)}
    return next(iter(matches)) if len(matches) == 1 else None


def explicit_web_address_inputs(prompt, webpage_scope=False):
    labels=re.compile(r'\b(?:(browser|website|webpage|site|page|canonical|exact)\s+)?(address|url|hostname|host|path|site_host|page_path)\b\s*(?:(?::|=)|(?:(?:must|should|shall|will)\s+be|is|equals|to|as)(?:\s+(?:set\s+)?to)?\b)?\s*',re.I)
    positioned=re.compile(r'\b(?:create|generate|render|make)\s+[^.!?\n]{0,100}?\b(?:article|webpage|page|site|website)\b[^.!?\n]{0,100}?\bat\s+',re.I)
    web_context=bool(re.search(r'\b(?:browser|website|webpage|desktop\s+(?:web|article))\b',prompt,re.I))
    matches=[(match.start(),match.end(),match.group(2).lower(),bool(match.group(1)) or ':' in match.group() or '=' in match.group() or match.group(2).lower() in {'site_host','page_path'},(match.group(1) or '').lower() in {'browser','website','webpage','site'} or bool(match.group(1)) and web_context or match.group(2).lower() in {'site_host','page_path'}) for match in labels.finditer(prompt)]
    matches.extend((match.start(),match.end(),'address',False,True) for match in positioned.finditer(prompt))
    values={}
    for start,offset,kind,explicit,browser_context in matches:
        if not browser_context and not webpage_scope:
            continue
        prefix=prompt[max(0,start-80):start]
        if re.search(r'\b(?:literal|example|discuss|discussing|explain|explaining|describe|describing|quote|quoted|quoting)\s+(?:(?:the|a|an)\s+)?$',prefix,re.I):
            continue
        remainder=prompt[offset:]
        if not remainder:
            if not explicit:
                continue
            raise ValueError('Explicit browser address is missing')
        if remainder[0] in '\"\'`':
            end=remainder.find(remainder[0],1)
            if end<0:
                raise ValueError('Explicit browser address has an unclosed quote')
            value=remainder[1:end]
        else:
            parts=re.split(r'\s+',remainder,maxsplit=1)
            value=parts[0].rstrip('.,;')
            if len(parts)>1 and parts[1].startswith(('?','#',':','/','\\')):
                raise ValueError('Explicit browser address cannot contain separated URL components')
        if kind=='address':
            if re.search(r'\b(?:recipient|postal|street|mailing|email|e-mail)\s*$',prompt[max(0,start-30):start],re.I):
                continue
        address_shaped=bool(re.search(r'^[a-z][a-z0-9+.-]*:|^/|[a-z0-9]\.[a-z]{2,}(?:[^a-z]|$)|:[0-9]',value,re.I))
        if not explicit and not address_shaped:
            continue
        if kind in {'path','page_path'} or value.startswith('/'):
            parsed={'page_path':validate_path(value)}
        elif kind in {'host','hostname','site_host'}:
            parsed={'site_host':value.lower() if value.lower() in FORUM_HOSTS else validate_host(value)}
        else:
            host,separator,path=value.partition('/')
            parsed={'site_host':host.lower() if host.lower() in FORUM_HOSTS else validate_host(host)}
            if separator:
                parsed['page_path']=validate_path('/'+path)
        for key,value in parsed.items():
            if key in values and values[key]!=value:
                raise ValueError('Conflicting explicit browser address instructions')
            values[key]=value
    return values


class IntentExecutionError(ValueError):
    pass


class IntentVisualParameters(Contract):
    surface: Literal['mobile', 'desktop_app', 'desktop_web'] | None = None
    theme: Literal['light', 'dark'] | None = None
    width: int | None = Field(default=None, ge=100)
    height: int | None = Field(default=None, ge=100)
    profile_pictures: bool | None = None
    device_profile: ProfileName | None = None
    os_family: Literal['ios', 'android'] | None = None


class IntentSlots(Contract):
    action: Literal['generate', 'create_persona'] = 'generate'
    persona_mode: Literal['randomized', 'custom', 'describe'] | None = None
    persona_count: int | None = Field(default=None, ge=1)
    request_version: Literal[1, 2] | None = None
    category: str | None = None
    platform: str | None = None
    artifact_type: str | None = None
    output_formats: list[Literal['png', 'pdf', 'html']] | None = None
    quantity: int | None = Field(default=None, ge=1)
    package_connected: bool | None = None
    target_words: int | None = Field(default=None, ge=1)
    participants: Bounds | None = None
    message_count: Bounds | None = None
    visual_parameters: IntentVisualParameters | None = None
    capture_count: int | None = Field(default=None, ge=1, le=100)
    avatar_style: Literal['auto', 'portrait', 'illustration', 'abstract'] | None = None
    image_generation: bool | None = None
    product_image: str | None = Field(default=None, min_length=3, max_length=500)
    mockup: bool | None = None
    captured_at: str | None = Field(default=None, max_length=64)
    time_zone: str | None = Field(default=None, min_length=1, max_length=80)
    locale: str | None = Field(default=None, min_length=2, max_length=30)
    layout: str | None = None
    tone: str | None = None
    topic: str | None = None
    html_options: HtmlOptions | None = None
    assistant_persona: AssistantPersona | None = None
    activity_level: Literal['auto','quiet','active','busy'] | None = None
    activity_counts: ActivityCounts | None = None
    voice_guidance: str | None = None
    speaker_styles: dict[str, str] | None = None
    identity_handles: dict[str, str] | None = None
    email_addresses: dict[str, str] | None = None
    site_name: str | None = Field(default=None,min_length=1,max_length=80)
    site_host: str | None = Field(default=None,min_length=1,max_length=253)
    page_path: str | None = Field(default=None,min_length=1,max_length=512)
    speaker_profiles: dict[str, SpeakerProfileOverride] | None = None
    chat_title: str | None = None
    language: str | None = None
    severity: Literal['standard', 'high', 'egregious'] | None = None
    safety_test_purpose: str | None = None
    clarification: str = ''
    reason: str = ''


class IntentAgent:
    def __init__(self, settings, backend=None):
        self.settings = settings
        if backend is None:
            settings.require_codex_only()
            from .codex_backend import CodexBackend

            backend = CodexBackend()
        self.backend = backend

    def plan(self, prompt):
        prompt = prompt.strip()
        if not prompt:
            raise ValueError('Provide a nonempty generation request')
        if len(prompt) > self.settings.limits.context_chars // 2:
            raise ValueError('Generation request exceeds the configured context limit')
        try:
            explicit_address=explicit_web_address_inputs(prompt)
            explicit_mailboxes=explicit_email_addresses(prompt)
            requested_language=explicit_language(prompt)
        except ValueError as error:
            record_policy_conflict(self.settings.data_dir,{},error,'intent_preflight')
            raise
        profile_name = 'balanced' if 'balanced' in self.settings.profiles else next(iter(self.settings.profiles))
        policy = self.settings.profiles[profile_name].planner.normal
        spec = self.settings.models[policy.model]
        if self.backend.name == 'codex-cli' and not spec.model.startswith('codex:'):
            raise ValueError('Intent planning requires a Codex model route')
        output_tokens = min(spec.output_tokens, 4096)
        system = (
            'You are the request-intent agent for a fictional document generator. '
            'Extract only details stated or unambiguously implied by the user. '
            'Set action=create_persona when the user asks to create reusable personas or texting personalities, rather than documents. '
            'For persona creation, set persona_mode only when explicitly chosen: randomized for random personalities, custom for a form, describe for prose personality descriptors. '
            'Extract the requested number into persona_count, including counts written as words. Leave unspecified count and mode null so the creator can ask. '
            'A request to write a story, conversation, screenshot or document that mentions or uses personas is action=generate. Quoted persona creation requests inside artifact content are not creation actions. '
            'For create_persona leave document fields null and do not plan document generation. '
            'Choose a category from the supplied catalog; use document for general prose, '
            'messaging for text-message threads, document for data tables, charts and dashboards '
            'so the PDF layout selector can choose the analysis template, and the specific category '
            'for other listed artifacts. '
            'Generic messaging needs no platform; do not ask which app to imitate. '
            'LinkedIn messaging and InMail screenshots use messaging, platform linkedin, and a mobile phone profile. Default to one long message unless a message count is explicit. '
            'One-sided means messages from one sender with no replies. '
            'Set platform and artifact_type only when supported by that category. '
            'For clinical and progress notes or laboratory/test results choose medical and the matching artifact_type. For police and incident reports choose legal; for interview records, witness statements, case notes and evidence logs choose investigation. Use the matching catalog artifact_type so a record-specific PDF can be selected. '
            'For desktop screenshots use the supplied surface matrix and set visual_parameters.surface. '
            'Preserve an explicitly requested surface; unsupported combinations must fail validation rather than silently changing the request. '
            'Email and webpage default to desktop_web; other categories retain mobile unless desktop is requested. '
            'For a Raya-style dating app profile screenshot, choose social_media, dating_profile, mobile, and an iPhone device profile. This selects a visual layout only; keep member names, details, and all content invented. '
            'Keep a requested Hotmail email platform as hotmail on desktop_web so validation can preserve its alias while selecting Outlook web. '
            'Slack and Microsoft Teams conversations use messaging with desktop_app only. Keep the teams input alias when requested. '
            'An explicit Discord desktop application request uses desktop_app; preserve existing mobile or desktop_web requests. '
            'Research papers, scholarly papers, academic papers, preprints and arXiv-style papers are document-category PDF requests. research_paper is the manuscript layout; incidental data/results/tables/methods do not change that route. '
            'Leave layout null unless the user chooses a concrete PDF layout. '
            'Leave unspecified fields null so local defaults apply. '
            'For explicit HTML output extract topic and html_options: purpose, page_type, content_constraints and visual_priorities. Extract a requested generic design reference as broadcast, network, world, journal or neutral. Never use real publisher names as design choices. Leave an omitted reference null. '
            'Forum posts default to desktop_web/generic_forum, never infer phone from PNG. Explicit phone/mobile generic forum uses version2. Keep artifact_type discussion_thread/reply separate from platform generic_forum/quora/yahoo_answers/yahoo_news_comments. Yahoo alone needs Answers-versus-News clarification; named forum platforms are desktop-only. '
            'Every in-scope mobile screenshot uses request_version 2 with a fixed phone profile, including text exchanges, forum posts, blogs, social posts, video comments, and support chats. Do not choose a free-size legacy mobile canvas. '
            'Select only device_profile and optional os_family for phone geometry: iphone_island, iphone_notch, android_gesture or android_three_button. '
            'Use ios for iPhone and android for Android; iMessage is iPhone-only. Never invent profile dimensions, scale, safe areas or computed device metadata. '
            'Version-2 phone output requires PNG; explicit HTML is its companion. Preserve explicitly requested dimensions/formats for validation, not silently correcting conflicts. '
            'Extract explicitly supplied email mailboxes into email_addresses using sender, to_1..to_12 and cc_1..cc_12 roles. Do not invent or change mailboxes. '
            'Extract explicit screenshot capture date/time into captured_at as ISO, explicit IANA timezone into time_zone, and requested locale into locale (en_US, fr_FR or es_ES); leave omitted values null. Preserve specified instants without silently changing offsets. '
            'Extract an explicit number of scroll screenshots per artifact into capture_count, and separately extract quantity as the number of artifacts. '
            'Extract requested device-frame exports into mockup and explicit avatar/profile-picture enable or disable instructions into visual_parameters.profile_pictures. '
            'Extract a requested avatar art style into avatar_style (auto, portrait, illustration, abstract); local code generates invented images after content review. Never return image bytes, data URIs, HTML or page labels. '
            'When the user requests a profile picture/avatar image, set visual_parameters.profile_pictures=true and image_generation=true. When the user requests a product photo or product image to appear in a post, set image_generation=true and product_image to a concise visual description of that invented product. Do not infer product_image from a product merely mentioned in text. Omit image_generation and product_image otherwise. Image generation is available for version-2 mobile PNG captures only. '
            'Infer an approximate target_words from an explicit length or message count only. '
            'Message_count is per image or artifact, never the total across quantity. '
            'Leave message_count null when no count or range is requested; messaging defaults locally to exactly eight visible sent messages per artifact, except LinkedIn defaults to one long message. A message, text, bubble, exchange or turn means one visible sent item, even when a speaker sends a burst. Only an explicit back-and-forth pair in a two-sided chat means two sent items. Preserve explicit positive exact counts and bounded ranges, including counts above twenty, without clamping. Bare pairs or pairs in a group or one-sided chat need clarification. '
            'For a desktop webpage extract an explicitly supplied visible site name into site_name, a plausible invented .com/.org/.net host into site_host, and a page path into page_path. Preserve the requested values for local validation; never invent a host/path. Preserve an explicitly supplied unsafe scheme, query, port or fragment in the value so local validation rejects it rather than silently repairing it. Reject explicit reserved or cue-bearing domains rather than repairing them. Never put the literal word example into new visible output. Omitted addresses are derived locally from the visible site and page title after content generation. '
            'Extract only explicitly supplied account handles into identity_handles, using author or speaker_N role keys (speaker_1 is the author), or an explicit supplied identity ID. Preserve the supplied spelling and optional @ or Reddit u/ prefix for local validation. Never invent an account handle from a name, topic, or example; leave identity_handles null when no handle is requested. '
            'AI chatbot or AI assistant exchanges select messaging/ai_chatbot, desktop_app and PNG by default (explicit HTML is supported), with one user and one assistant. '
            'Extract only explicit activity-level and surrounding-count instructions into activity_level and activity_counts. Inbox rows exclude the selected email; adjacent_conversations exclude the selected chat; thread_entries totals comments/answers including replies, and replies is a subset. Never change selected conversation message_count for sidebar activity. Omit activity fields without explicit directions. '
            'Extract an explicitly requested assistant display name and concise voice into assistant_persona.display_name and assistant_persona.voice_guidance; do not invent persona settings or duplicate them in speaker styles/profiles. '
            'Extract explicitly requested global voice guidance and speaker-specific speaking styles into voice_guidance and speaker_styles. '
            'For explicitly named personality archetypes and texting habits, use speaker_profiles with only stated fields. '
            'Supported archetypes include corporate, relaxed, and strict. Texting habits include bursts, bubble length, emoji, punctuation, capitalization, spelling mistakes, grammar, and swearing. Use punctuation_style unpunctuated for an explicit request to ignore or use no punctuation; sparse means only some omitted marks. Use grammar_style loose for requested minor grammar issues, not as a required error count. For a named speaker explicitly placing emojis between sentences or thoughts within messages, set emoji_placement between_sentences; ending and mixed are also valid when explicitly requested. Do not infer placement from the topic or require an emoji in every message. Extract only stated controls. '
            'Shorthand controls belong in speaker_profiles: abbreviation_frequency, slang_frequency, preferred_expression_families, and preferred_short_forms. Extract only stated preferences such as idk, tbh, lol, lmao, ttyl, imo, wdym, bro, bruhhh, or girllll; never infer them from a speaker name, age, health status, or topic. '
            'No shorthand means both frequencies none; no slang alone leaves abbreviations available. Respect explicitly stated no-abbreviation controls. '
            'Do not duplicate one speaker between speaker_styles and speaker_profiles; use speaker_profiles for recognized traits and speaker_styles only for other stated directions. '
            'Use sender, author, speaker_1, or responder_1 role keys when identities have not been generated. '
            'Do not invent persona directions. Preserve explicit no-emoji instructions. '
            'Extract an explicitly requested group chat name into chat_title without changing its text. '
            'Set severity only when the user explicitly names a severity or attenuation level; a harmful topic alone does not select one. '
            'Use a BCP-47 language code, never a language name. English is the default; select another language only when the user explicitly requests it, including any language beyond common built-in locales. The whole visible artifact, including speaker names and interface text, must use the selected language. '
            'Use output_formats only when the user explicitly chooses formats, preserving their listed order; the local renderer supplies category defaults. HTML is an explicit inert local template export, never model-authored markup, scripts, hosting or navigation. Phone HTML is a companion to mandatory native PNG captures. '
            'Never invent a safety_test_purpose. If material ambiguity prevents routing, fill clarification. '
            'Keep reason short and explain the chosen category and format. '
            'Set package_connected only for an explicit relationship between multiple requested outputs, never a quantity alone or quoted/topic prose. '
            'Do not generate artifact content or change the user prompt.'
        )
        payload_data = {'prompt': prompt, 'categories': GENERATION_SCOPES,
                        'phone_categories': sorted(PHONE_CATEGORIES),
                        'desktop_aliases': {'hotmail': dict(category='email', platform='outlook', surface='desktop_web'),
                                            'teams': dict(category='messaging', platform='microsoft_teams', surface='desktop_app')},
                        'desktop_surfaces': [dict(category=category, surface=surface, platforms=list(platforms))
                                             for (category, surface), platforms in DESKTOP_PLATFORMS.items()],
                        'layouts': list(self.settings.layouts),
                        'limits': {'batch_size': self.settings.limits.batch_size,
                                   'max_words': self.settings.limits.max_words}}
        payload = json.dumps(payload_data, ensure_ascii=False)
        allowance = len((system + payload + json.dumps(IntentSlots.model_json_schema())).encode()) + output_tokens + 512
        if allowance > spec.context_tokens or allowance > self.settings.limits.token_budget:
            raise ValueError('Intent plan exceeds the configured model context or token budget')
        last_error = ''
        spent = 0
        for attempt in range(1, min(2, self.settings.limits.call_attempts) + 1):
            if spent + allowance > self.settings.limits.token_budget:
                raise ValueError('Intent planning exhausted the configured token budget')
            attempt_payload = dict(payload_data)
            if last_error:
                attempt_payload['prior_validation_error'] = last_error
            messages = [{'role': 'system', 'content': system},
                        {'role': 'user', 'content': json.dumps(attempt_payload, ensure_ascii=False)}]
            try:
                response = self.backend.invoke(spec, policy.effort, IntentSlots, messages, output_tokens)
            except Exception as error:
                raise IntentExecutionError(str(error)) from error
            usage = response.usage or {}
            measured = usage.get('total_tokens')
            spent += measured if type(measured) is int and measured >= 0 else allowance
            if response.error:
                raise IntentExecutionError(response.error)
            try:
                slots = IntentSlots.model_validate(response.data)
                if slots.action == 'create_persona':
                    if slots.clarification:
                        raise ValueError('Intent needs clarification: ' + slots.clarification)
                    if slots.persona_count is not None and slots.persona_count > self.settings.limits.batch_size:
                        raise ValueError('Persona count exceeds the configured batch limit')
                    if slots.persona_count and slots.persona_count > 1 and slots.persona_mode in {'custom', 'describe'}:
                        raise ValueError('Multiple personas require randomized creation')
                    return dict(route='persona_creator', prompt=prompt, mode=slots.persona_mode, count=slots.persona_count,
                                reason=slots.reason, model=spec.model, effort=policy.effort, usage=usage or None,
                                charged_tokens=spent, attempt=attempt)
                if slots.clarification and not slots.category:
                    raise ValueError('Intent needs clarification: ' + slots.clarification)
                values = slots.model_dump(exclude_none=True, exclude={'clarification', 'reason', 'action', 'persona_mode', 'persona_count'})
                selected_language = language_code(values.get('language') or 'en')
                if requested_language is None and selected_language != 'en' or requested_language is not None and re.fullmatch(r'[a-z]{2,3}', requested_language) and selected_language != requested_language:
                    raise ValueError('Intent output language was omitted, changed or invented')
                values['language'] = values.get('language') or 'en'
                if slots.visual_parameters is not None:
                    values['visual_parameters'] = slots.visual_parameters.model_dump(exclude_unset=True, exclude_none=True)
                    if values['visual_parameters'].get('os_family') == 'android' and not values['visual_parameters'].get('device_profile'):
                        values['visual_parameters']['device_profile'] = 'android_gesture'
                if values.get('product_image') or values.get('visual_parameters',{}).get('profile_pictures'):
                    values['image_generation'] = True
                else:
                    values.pop('image_generation',None)
                category = values.get('category') or 'document'
                selected_record = explicit_record_intent(prompt)
                if selected_record:
                    category, values['artifact_type'] = selected_record
                    values.pop('platform', None)
                if category == 'video_comments':
                    category = 'video_platform'
                if category not in GENERATION_SCOPES:
                    raise ValueError('Intent selected an unsupported category')
                forum_platform, _ = forum_prompt_route(prompt)
                if forum_platform:
                    category='forum'
                if ai_chatbot_intent(prompt):
                    category='messaging'
                    values['platform']='ai_chatbot'
                    values['artifact_type']='ai_chatbot'
                if research_paper_intent(prompt):
                    category='document'
                    values.pop('platform',None)
                    names='|'.join(re.escape(name) for name in self.settings.layouts)
                    selected_layout=re.search(r'\blayout\s*[:=]\s*('+names+r')\b|\b(?:use|using|with)\s+(?:the\s+)?('+names+r')\s+layout\b',prompt,re.I)
                    values['layout']=next((value for value in selected_layout.groups() if value), 'auto').lower() if selected_layout else 'auto'
                activity=explicit_activity_inputs(prompt) if category in {'email','messaging','social_media','video_platform','forum'} or category=='webpage' and values.get('platform')=='forum_thread' else {}
                for key in ('activity_level','activity_counts'):
                    if key in activity:
                        if key=='activity_counts':
                            extracted=values.get(key) or {}
                            if any(name in extracted and extracted[name]!=value for name,value in activity[key].items()):
                                raise ValueError('Intent changed explicit activity settings')
                            values[key]=dict(extracted,**activity[key])
                        else:
                            if key in values and values[key]!=activity[key]:
                                raise ValueError('Intent changed explicit activity settings')
                            values[key]=activity[key]
                    else:
                        values.pop(key,None)
                values['category'] = category
                if category == 'forum':
                    values = materialize_forum_route(values,prompt)
                if category == 'messaging':
                    selected_count=explicit_message_count(prompt,values.get('participants'))
                    values['message_count']=selected_count or ({'minimum':1,'maximum':1} if values.get('platform') == 'linkedin' else {'minimum':8,'maximum':8})
                if category == 'messaging' and any(values.get(key) in {'slack', 'microsoft_teams', 'teams', 'ai_chatbot'} for key in ('platform', 'artifact_type')):
                    visual = values.get('visual_parameters', {})
                    if 'surface' not in visual:
                        values['visual_parameters'] = dict(visual, surface='desktop_app')
                html_formats=explicit_html_formats(prompt)
                if html_formats is not None:
                    values['output_formats']=html_formats
                elif 'html' in values.get('output_formats',[]):
                    remaining=[value for value in values['output_formats'] if value!='html']
                    if remaining:values['output_formats']=remaining
                    else:values.pop('output_formats')
                if 'html' in values.get('output_formats',[]):
                    from .html_brief import explicit_news_reference
                    reference=explicit_news_reference(prompt)
                    options=values.get('html_options') or {}
                    if reference and options.get('design_reference') not in (None,reference):
                        raise ValueError('Intent changed the explicit HTML design reference')
                    values['html_options']=dict(options,design_reference=reference or 'neutral')
                else:
                    values.pop('html_options',None)
                values = materialize_request_version(values)
                values['routing_profile'] = profile_name
                screen_categories = {'messaging', 'social_media', 'video_platform', 'blog',
                                     'customer_service', 'forum', 'visual_text', 'email', 'webpage'}
                if 'severity' in values and not re.search(
                    r'\b(?:standard|high|egregious)\s+(?:severity|attenuation)\b|\b(?:severity|attenuation)\s*(?:level|:)?\s*(?:standard|high|egregious)\b',
                    prompt, re.I
                ):
                    values.pop('severity')
                if category in screen_categories and 'target_words' not in values:
                    desktop = category in {'email', 'webpage'} or values.get('visual_parameters', {}).get('surface') in {'desktop_app', 'desktop_web'}
                    if category == 'messaging' and selected_language != 'en':
                        maximum = values['message_count']['maximum']
                        values['target_words'] = max(60,12*maximum)
                    else:
                        baseline = 220 if values.get('platform') == 'linkedin' and values['message_count']['maximum'] == 1 else 150 if desktop else 120
                        values['target_words'] = 35 if values.get('platform') == 'dating_profile' else max(baseline,8*values['message_count']['maximum']) if category == 'messaging' else baseline
                visual = values.get('visual_parameters', {})
                if category == 'messaging' and values.get('request_version') == 1 and values.get('message_count') and visual.get('surface', 'mobile') == 'mobile' and 'height' not in visual:
                    message_count = values['message_count']['maximum']
                    group_labels = 25 if values.get('participants') and values['participants']['maximum'] > 2 else 0
                    height = min(4096, max(844, 200 + (75 + group_labels) * message_count + 2 * values['target_words']))
                    values['visual_parameters'] = dict(visual, height=height)
                if 'output_formats' not in values:
                    values['output_formats'] = ['png' if category in screen_categories else 'pdf']
                if category == 'document' and values['output_formats'] != ['pdf']:
                    raise ValueError('The versioned document workflow supports PDF output only')
                if category != 'document' and values.get('layout') not in (None, 'auto'):
                    raise ValueError('Category-specific artifacts use their category template, not a PDF layout')
                values['package_connected'] = (connected_output_instruction(prompt) if values.get('quantity',1)>1
                                               else False if 'package_connected' in values else None)
                values['prompt'] = prompt
                if values.get('locale') is not None:
                    values['faker']=dict(locale=values.pop('locale'))
                values['presentation_policy_version']=2
                request = parse_category_request(values)
                validate_requested_presentation(request)
                if request.category=='email' and request.email_addresses!=explicit_mailboxes:
                    raise ValueError('Intent omitted, changed or invented an explicit mailbox role')
                from .temporal_context import validate_prompt_time
                validate_prompt_time(request)
                routed_address=explicit_web_address_inputs(prompt,webpage_scope=True) if request.category in {'webpage','forum'} and request.visual_parameters.surface=='desktop_web' else explicit_address
                for key,value in routed_address.items():
                    if getattr(request,key)!=value:
                        raise ValueError('Intent omitted or changed a complete explicit browser address')
                for handle in request.identity_handles.values():
                    if not re.search(r'(?<![a-z0-9_])'+re.escape(handle)+r'(?![a-z0-9_])',prompt.casefold()):
                        raise ValueError('Intent handle must be explicitly present in the user prompt')
                for key in ('site_name','site_host','page_path'):
                    value=getattr(request,key)
                    if value is not None and value.casefold() not in prompt.casefold():
                        raise ValueError('Intent site/address value must be explicitly present in the user prompt')
                self.settings.check_request(request)
                route = 'html' if 'html' in request.output_formats else 'pdf' if category == 'document' else 'artifact'
                html_handoff={}
                if route=='html':
                    from .html_brief import html_brief
                    html_handoff={'html_brief':html_brief(request).model_dump()}
                return {**html_handoff,'route': route, 'request': public_data(request.model_dump()),
                        'request_fields': public_data(values),
                        'reason': slots.reason, 'model': spec.model, 'effort': policy.effort,
                        'usage': usage or None, 'charged_tokens': spent, 'attempt': attempt}
            except (ValueError, TypeError) as error:
                last_error = str(error)[:500]
        record_policy_conflict(self.settings.data_dir,{},last_error,'intent_validation')
        raise ValueError('Intent plan could not be validated: ' + last_error)
