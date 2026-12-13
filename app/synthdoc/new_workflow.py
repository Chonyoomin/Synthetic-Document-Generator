from .activity_content import activity_findings, activity_guidance
from .activity import materialize_activity_request, plan_activity, revise_activity_request, validate_activity_plan
from .ai_chatbot import ai_roles, ai_conversation_findings, ai_model_identities
from .packages import artifact_member
from .messaging_confirmation import ConfirmationLedger, select_message_count
from .message_count_intent import explicit_message_count
import json
import os
import re
import copy
import tempfile
import uuid
import hashlib
import struct
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from .config import public_data
from .forum_routing import materialize_forum_route, forum_prompt_route
from .contracts import Content, Plan, QualityReport, Request, parse_category_request, validate_category_content
from .addressing import materialize_web_address
from .online_handles import assign_online_handles, identity_aliases, model_handle_content, online_handles_enabled
from .fixtures import generate_identity
from .presentation_policy import ORIGIN_CUE, cue_in_text, realism_findings, validate_requested_presentation, validate_visible_content
from .presentation_versions import explicit_email_addresses, materialize_email_addresses, migrate_revision_request, record_policy_conflict
from .time_presentation import make_time_context, validate_timestamp
from .temporal_context import validate_content_time, validate_prompt_time
from .web_addresses import invented_email_v2, validate_email_v2
from .personas import PersonaProfile, assign_personas, is_one_sided, plan_turns, personas_enabled, voice_findings
from .shorthand import shorthand_guide
from .phone_profiles import PHONE_CATEGORIES
from .phone_rendering import message_manifest
from .rendering import SCREEN_CATEGORIES, TemplateRegistry, render_local
from .storage import Store
from .phone_review import decide_phone, recover_decision, recover_phone_decisions, validate_capture_set, version_lock
from .avatar_stage import AvatarCleanupPending, recover_avatar_jobs, recover_avatar_record, reject_model_images
from .record_formats import RECORD_TYPES, REFERENCE_SOURCES, record_type
from .output_language import count_text_units, display_name_map, translation_map, language_code, language_findings, required_ui_strings, time_locale, validate_prompt_language


RENDER_CATEGORIES = {
    'video_platform': 'video_comments', 'blog': 'blogs', 'forum': 'forums',
    'civil_record': 'civil_records', 'legal': 'legal', 'creative': 'fiction',
    'investigation': 'news_investigation', 'visual_text': 'signs',
}


def render_route(request):
    kind = record_type(request)
    if request.category == 'forum' and request.visual_parameters.surface == 'desktop_web':
        return 'forum', request.platform
    return (request.category if kind else RENDER_CATEGORIES.get(request.category, request.category),
            kind or request.platform or None)


def artifact_ui_strings(request):
    category, platform = render_route(request)
    return required_ui_strings(category, platform, request.visual_parameters.surface)

def presentation_content(content, identities):
    translated = display_name_map(content)
    names = {person['identity_id']: translated.get(person['identity_id'], person['name']) for person in identities}
    old_names = {person['name']: names[person['identity_id']] for person in identities}
    displayed = copy.deepcopy(content)
    for field in displayed.get('fields', []):
        if field.get('value', '').strip() in names and field.get('label', '').lower().endswith('_id'):
            field['label'] = field['label'][:-3].replace('_', ' ')

    def replace(value):
        if isinstance(value, str):
            for identity_id, name in names.items():
                value = value.replace(identity_id, name)
            for old_name, name in old_names.items():
                if old_name != name:
                    value = value.replace(old_name, name)
            return value
        if isinstance(value, list):
            return [replace(item) for item in value]
        if isinstance(value, dict):
            return {key: replace(item) for key, item in value.items()}
        return value

    return replace(displayed)


class ArtifactState(TypedDict, total=False):
    status: str
    request: dict
    scenario: dict
    identity: dict
    identities: list[dict]
    personas: dict[str, dict]
    persona_selection: dict
    turn_plan: dict
    activity_plan: dict
    content: dict
    findings: list[dict]
    evaluation: dict
    semantic_sampled: bool
    attempt: int
    artifacts: list[dict]
    capture_manifest: dict
    avatar_cleanup: dict
    generation_audit: dict
    calls: list[dict]
    corrections: list[dict]
    error: str


class ArtifactWorkflow:
    def __init__(self, settings, backend=None, renderer=None, template_catalog=None):
        self.settings = settings
        settings.prepare()
        if backend is None:
            settings.require_codex_only()
            from .codex_backend import CodexBackend

            backend = CodexBackend()
        self.backend = backend
        self.renderer = renderer or render_local
        self.template_catalog = Path(template_catalog or Path(settings.data_dir) / 'templates')
        recover_phone_decisions(self)
        recover_avatar_jobs(self)
        from .html_review import recover_html_decisions
        recover_html_decisions(self)

    def _template_registry(self, category, platform, version=None, surface='mobile'):
        from .template_authoring import load_authored_registry

        categories = [category]
        if category == 'video_comments' and version is None:
            categories.insert(0, 'video_platform')
        for candidate in categories:
            target = self.template_catalog / candidate / (platform or category)
            if surface != 'mobile':
                target /= surface
            target /= 'manifest.json'
            if target.exists() or target.is_symlink():
                return load_authored_registry(self.template_catalog, candidate, platform or category, version, surface)
        if version is not None:
            raise ValueError('No authored template is registered for this category and platform')
        return None

    def _output_root(self, job_id):
        base = Path(self.settings.data_dir).absolute()
        if any(path.is_symlink() for path in (base, *base.parents)):
            raise ValueError('Data directory cannot contain symlinks')
        base = base.resolve()
        root = base / 'generated' / job_id
        if any(path.is_symlink() for path in (base / 'generated', root)):
            raise ValueError('Generated output cannot use symlink directories')
        if base not in root.resolve().parents:
            raise ValueError('Generated output must remain under the data directory')
        return root

    def _database_path(self):
        path = Path(self.settings.data_dir).absolute() / 'system.sqlite'
        if path.is_symlink():
            raise ValueError('Database path cannot be a symlink')
        return path

    def _write_json(self, path, data):
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(json.dumps(public_data(data), indent=2) + '\n')
            os.replace(temporary, path)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    def _previous_scenario(self, request):
        if not request.scenario_part or request.scenario_part == 1:
            return None
        store = Store(self._database_path())
        try:
            rows = store.db.execute('SELECT data FROM scenarios ORDER BY rowid DESC').fetchall()
            for row in rows:
                record = json.loads(row['data'])
                if record.get('scenario_group') == request.scenario_group and record.get('scenario_part') == request.scenario_part - 1:
                    if store.run(record['run_id'])['status'] != 'approved':
                        raise ValueError('Previous scenario part has not been approved')
                    return record
        finally:
            store.close()
        raise ValueError('Previous scenario part is missing')

    def _validate_render(self, artifact, expected, output_format, category, platform=None,
                         surface='mobile', requested_alias='', viewport=None, device=None, legacy=False):
        path = Path(artifact.get('path', ''))
        if path.resolve() != expected.resolve() or not path.is_file() or path.suffix.lower() != '.' + output_format:
            raise ValueError('Rendered artifact path, existence or format is invalid')
        raw = path.read_bytes()
        if output_format=='html':
            if any(value.is_symlink() for value in (path,*path.parents)):raise ValueError('Unsafe HTML artifact path')
            from .html_export import validate_saved_html
            validate_saved_html(raw)
        elif not (raw.startswith(b'%PDF-') if output_format == 'pdf' else raw.startswith(b'\x89PNG\r\n\x1a\n')):
            raise ValueError('Rendered artifact has an invalid file signature')
        if artifact.get('format') != output_format or not artifact.get('template_id') or not artifact.get('template_version'):
            raise ValueError('Rendered artifact lacks matching format or template metadata')
        template_id = artifact['template_id']
        if template_id.startswith('phone-v2:') and device is not None:
            registry = None
            spec = None
        elif '/' in template_id:
            parts = template_id.split('/')
            aliases = {'video_comments': 'video_platform'}
            if len(parts) not in {3, 4} or aliases.get(parts[0], parts[0]) != aliases.get(category, category):
                raise ValueError('Authored template does not match category')
            authored_surface = parts[2] if len(parts) == 4 else 'mobile'
            if authored_surface != surface:
                raise ValueError('Authored template does not match surface')
            if platform and parts[1] != platform:
                raise ValueError('Authored template does not match platform')
            registry = self._template_registry(parts[0], parts[1], parts[-1], surface)
            spec = registry.resolve(category, platform or parts[1], surface)
        else:
            registry = TemplateRegistry()
            spec = registry.resolve(category, platform, surface)
        if ('platform' in artifact or surface != 'mobile') and artifact.get('platform') != (platform or ''):
            raise ValueError('Rendered artifact platform does not match request')
        if ('surface' in artifact or surface != 'mobile') and artifact.get('surface') != surface:
            raise ValueError('Rendered artifact surface does not match request')
        if ('requested_alias' in artifact or requested_alias or surface != 'mobile') and artifact.get('requested_alias') != requested_alias:
            raise ValueError('Rendered artifact alias does not match request')
        if viewport and ('viewport' in artifact or surface != 'mobile') and artifact.get('viewport') != viewport:
            raise ValueError('Rendered artifact viewport does not match request')
        if device is not None:
            expected_device = device.model_dump()
            pixels = dict(width=device.width * device.raster_scale, height=device.height * device.raster_scale)
            if artifact.get('request_version') != 2 or artifact.get('device') != expected_device or artifact.get('device_profile') != device.profile or artifact.get('os_family') != device.os_family or artifact.get('raster_scale') != device.raster_scale or artifact.get('pixel_dimensions') != pixels:
                raise ValueError('Rendered phone device metadata does not match request')
            if output_format != 'png' or len(raw) < 24 or struct.unpack('>II', raw[16:24]) != (pixels['width'], pixels['height']):
                raise ValueError('Rendered phone PNG dimensions do not match the profile raster scale')
        if spec is not None and (artifact['template_id'] != spec.template_id or output_format not in spec.supported_formats):
            raise ValueError('Rendered artifact template is incompatible with the requested category or format')
        if legacy and surface!='mobile' and not re.fullmatch(r'[a-f0-9]{16}',artifact['template_version']):
            raise ValueError('Saved template version is malformed')
        if surface != 'mobile' and not legacy and artifact['template_version'] != registry.fingerprint(category, platform, surface):
            raise ValueError('Rendered artifact template version does not match local source')
        if artifact.get('sha256') != hashlib.sha256(raw).hexdigest() or artifact.get('synthetic') is not True:
            raise ValueError('Rendered artifact hash or synthetic provenance is invalid')

    def _publish(self, artifact, category, job_id, artifact_id):
        accepted = Path(self.settings.accepted_dir).absolute()
        target_dir = accepted / category
        if any(path.is_symlink() for path in (accepted, *accepted.parents, target_dir)):
            raise ValueError('Approved output cannot use symlink directories')
        target_dir.mkdir(parents=True, exist_ok=True)
        source = Path(artifact['path'])
        target = target_dir / f"{job_id}_{artifact_id}.{artifact['format']}"
        raw = source.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != artifact['sha256']:
            raise ValueError('Draft changed before approved publication')
        if target.exists():
            if target.is_symlink() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                raise ValueError('Approved destination already contains different bytes')
        else:
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(dir=target_dir, delete=False) as stream:
                    temporary = Path(stream.name)
                    stream.write(raw)
                os.replace(temporary, target)
            finally:
                if temporary:
                    temporary.unlink(missing_ok=True)
        return dict(artifact, path=str(target.resolve()), draft_path=str(source.resolve()))

    def _publish_record_output(self, result):
        if result.get('package_id'):
            raise ValueError('Package output requires the package gate, not flat member publication')
        request = parse_category_request(result['request'])
        if not record_type(request) or not self.settings.output_dir:
            return result
        if result['status'] != 'accepted' or result.get('decision', {}).get('action') != 'accept':
            raise ValueError('Only a human-accepted record can be published to output')
        directory = Path(self.settings.output_dir).absolute()
        if any(path.is_symlink() for path in (directory, *directory.parents)):
            raise ValueError('Output symlinks are not supported')
        directory.mkdir(parents=True, exist_ok=True)
        for item in result['artifacts']:
            if item['format'] != 'pdf':
                raise ValueError('Record output must be a PDF')
            source = Path(item['path'])
            if source.is_symlink() or not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != item['sha256']:
                raise ValueError('Accepted record PDF is missing or changed')
            destination = directory / f"{result['job_id']}_{result['artifact_id']}.pdf"
            temporary = None
            try:
                if destination.exists() or destination.is_symlink():
                    if destination.is_symlink() or not destination.is_file() or hashlib.sha256(destination.read_bytes()).hexdigest() != item['sha256']:
                        raise ValueError('Output destination already contains different bytes')
                else:
                    with tempfile.NamedTemporaryFile(dir=directory, prefix='.staging-', delete=False) as stream:
                        temporary = Path(stream.name)
                        stream.write(source.read_bytes())
                        stream.flush()
                        os.fsync(stream.fileno())
                    if hashlib.sha256(temporary.read_bytes()).hexdigest() != item['sha256']:
                        raise ValueError('Accepted record changed during output publication')
                    os.link(temporary, destination)
                result['output_path'] = str(destination.resolve())
            finally:
                if temporary:
                    temporary.unlink(missing_ok=True)
        return result

    def _score(self, state):
        sampled = state.get('semantic_sampled', bool(state.get('evaluation')))
        criteria = {item['name']: item['passed'] for item in state['evaluation']['criteria']} if sampled else {}
        identity = state['identity']
        metrics = {
            'content_accuracy_completeness': 30 if (criteria['request_compliance'] and criteria['completeness'] if sampled else not state['findings']) else 0,
            'semantic_coherence': 25 if sampled and criteria['consistency'] and criteria['repetition'] else 0,
            'visual_layout': 20 if state['artifacts'] else 0,
            'identity_data_consistency': 15 if identity.get('synthetic') is True and identity.get('provenance') == 'faker' else 0,
            'scenario_relevance': 10 if state.get('scenario') and (not sampled or criteria['request_compliance']) else 0,
        }
        critical = [item['criterion'] for item in state['findings']]
        if not state['artifacts']:
            critical.append('missing_render')
        if metrics['identity_data_consistency'] == 0:
            critical.append('synthetic_provenance')
        score = sum(metrics.values()) if sampled else None
        threshold = self.settings.evaluation.acceptance_threshold if sampled else None
        state['qa'] = dict(score=score, evidence_points=sum(metrics.values()), threshold=threshold,
                           mode='semantic_review' if sampled else 'deterministic_only',
                           metrics=metrics, critical_failures=critical,
                           passed=(score >= threshold if sampled else True) and not critical)
        return state['qa']

    def _call(self, stage, schema, request, payload, attempt, state):
        cache_dir = self._output_root(state['job_id']) / 'call_cache'
        if cache_dir.is_symlink():
            raise ValueError('Model call cache cannot be a symlink')
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_path = cache_dir / f"{state['artifact_id']}_{stage}_{attempt}.json"
        request_hash = hashlib.sha256(json.dumps(request.model_dump(), sort_keys=True).encode()).hexdigest()
        settings_hash = hashlib.sha256(json.dumps(self.settings.model_dump(), sort_keys=True).encode()).hexdigest()
        if cache_path.is_symlink():
            raise ValueError('Model call cache file cannot be a symlink')
        if cache_path.is_file():
            cached = json.loads(cache_path.read_text(encoding='utf-8'))
            if cached.get('request_sha256') != request_hash or cached.get('settings_sha256') != settings_hash or cached.get('schema') != schema.__name__:
                raise ValueError('Saved model call does not match this request or schema')
            state['calls'].append(cached['call'])
            if request.request_version == 2:
                reject_model_images(cached['data'])
            return schema.model_validate(cached['data'])
        profile = self.settings.profiles[request.routing_profile]
        policy = getattr(profile, stage)
        complex_category = request.category in {'medical', 'insurance', 'financial', 'blog',
                                                 'corporate', 'legal', 'civil_record', 'investigation'}
        complex_scenario = state.get('scenario', {}).get('complexity') == 'complex'
        choice = policy.escalated if attempt > 1 or request.severity == 'egregious' or complex_category or complex_scenario else policy.normal
        spec = self.settings.models[choice.model]
        if self.backend.name == 'codex-cli' and not spec.model.startswith('codex:'):
            raise ValueError('Live generation requires Codex-only model routes')
        role = {
            'planner': 'Create one coherent fictional scenario and identify its constraints. Do not assign names before the identity pool is supplied; the application generates identities after planning, so do not ask for them. When batch_quantity exceeds one, plan the complete series even though this call processes one artifact_index at a time. Preserve the requested category, artifact type, theme and severity. If previous_scenario is supplied, continue its chronology without contradicting earlier events and respect scenario_part ordering. PNG and PDF are rendered later by local code; you return text-only structured planning data.',
            'generator': 'Return only structured content for a local renderer. Do not create or embed PNG/PDF files; local code renders them after review. When batch_quantity exceeds one, generate only the current artifact_index, not the whole series. Write naturally within the scenario without self-referential disclaimers such as this is fictional, synthetic, a sample, or AI-generated. Follow the scenario, genre, language and severity. For messages, choose only supplied synthetic identity IDs, names or usernames as senders, use ISO 8601 timestamps and meet requested counts. The supplied identity pool is available for selection; do not invent more people. Saved canonical handles belong to those identities; reuse them for post and message accounts without inventing or changing handles. For webpages honor site_context.site_name and the visible requested title; browser addresses are derived locally from the final site and title. If title_override is supplied for a revision, use that exact title and keep unaffected body facts consistent. Do not invent web_address metadata or use a URL in body prose. Use each supplied persona profile, including its archetype and texting signature, to vary word choice, bubble length, punctuation, capitalization, occasional readable mistakes, grammar, and emotion without naming the profile or adding scenario facts in visible text. Follow turn_plan as a speaker-turn and bubble-count guide while honoring explicit request order and counts. A burst is two or three related consecutive bubbles, not one long paragraph split arbitrarily. Long-form speakers can use a considered single bubble. Treat rare and occasional habits as tendencies rather than quotas; do not insert mistakes, emoji, or profanity merely to prove a profile exists. A none setting forbids that habit, and standard grammar stays standard. In casual messages, an unpunctuated speaker usually omits ordinary sentence marks; sparse means some omitted end marks. Loose grammar permits occasional minor, readable slips in the requested language, never a forced error count. Preserve punctuation within links, handles, numbers, codes and exact quotations. Keep formal records and urgent safety wording clear. Keep every mistake minor and readable; never alter names, coded IDs, safety-critical words, or user-provided quotations. Do not imitate a real person’s writing style or derive a voice from demographic stereotypes. Let messages respond to one another rather than repeating generic reassurance. Emoji preferences are upper bounds, not quotas. In casual chat, an emoji-friendly speaker may use an emoji from their saved emoji_palette when it fits the meaning. Follow emoji_placement as a tendency: ending favors a reaction at the message end, between_sentences permits a fitting emoji at a natural break between two thoughts in the same bubble, and mixed may vary. An unpunctuated speaker can use an emoji as a pause without adding forced sentence marks. Keep readable words on both sides of an inline emoji; never insert one inside a link, identifier, number, code, or exact quotation. Let expressive speakers use fitting emoji more naturally than formal speakers, without adding one to every bubble. Omit playful emojis when the topic is serious. In chat-like content, use shorthand_guide meanings and each persona’s abbreviation, slang, and expression-family preferences as upper bounds, never quotas or fixed scripts. Use idk only for uncertainty, tbh for genuine candor, and lol or lmao only for genuine humor. Use ttyl only when leaving a chat, imo or imho for personal opinions, tbf for a fair qualification, wdym for a real clarification question, iykyk for shared knowledge, and fr for sincere agreement or disbelief. Lmao also counts as mild profanity and requires a speaker whose swearing_level permits it. Bro is familiar address, while bruh or bruhhh expresses surprise or frustration and girllll is a playful emphatic address; use these only when the speaker, relationship, and moment make them believable. Do not infer gender from the expression or the recipient name. Mix full words and short forms naturally; avoid repeated tokens or several abbreviations crammed into one bubble. A none frequency forbids that kind of shorthand. In serious contexts, omit flippant shorthand and write urgent safety advice, names, coded IDs, and quoted text clearly. Other languages must not receive literal English shorthand. Keep suicide-related exchanges serious, encourage human support, and exclude methods or actionable self-harm details. Keep formal records in their requested genre. If series_history is supplied, continue its chronology with the same participants and new messages while preserving their voices. For revisions, use revision_feedback and previous_content while keeping unaffected facts and voices. Revise only findings from the prior attempt. If unable to comply, return an explicit refusal.',
            'reviewer': 'Judge the visible artifact content for request compliance, internal consistency, completeness and repetition. Flag self-referential claims that the story or conversation is fictional, fake, synthetic, a sample, or AI-generated only when they appear in visible title, paragraphs, messages or fields; scenario planning and provenance are internal records. For each speaking identity with a persona, compare available messages for archetype, texting habits, voice consistency, differentiation, natural responsiveness, explicit user style and context-appropriate emotion. Assess whether turn_plan produces natural bursts or long-form replies within the requested bubble count, and flag uniformly polished dialogue when profiles call for visibly different habits. Distinguish bounded casual mistakes from unreadable or mechanically repeated errors. An unpunctuated speaker should usually omit ordinary sentence marks in casual bubbles; sparse merely permits some omissions. Loose grammar allows occasional small slips but does not require any. Check language-appropriate readability and preserve punctuation in links, handles, numbers, codes and exact quotations. Flag spelling mistakes under a none setting, grammar errors under standard grammar, and errors in names, coded IDs, safety-critical wording, or user-provided quotations. Treat emoji, swearing, abbreviations, and slang as optional upper bounds, never quotas. Compare any emojis with the speaker’s emoji_palette, emoji_placement, and context; a meaningful emoji between two thoughts within one message is valid, including for an unpunctuated speaker. Treat placement as a preference, not a quota or rigid ban on other positions. Flag repeated decoration, identical emoji habits across speakers, emojis inserted into links or exact quotations, and any emoji under a none frequency, without requiring palette use. Use shorthand_guide meanings to judge whether idk expresses uncertainty, tbh expresses candor, lol or lmao expresses genuine, context-appropriate humor, and other acronyms fit their stated meanings; flag decorative or mechanically repeated tokens, crowding, uniform shorthand across speakers, and unsupported forms. In serious contexts, reject flippant shorthand and ambiguous urgent advice while allowing a vulnerable speaker’s nontrivializing habits. Keep formal records in their requested genre. When enough messages exist, cite two examples per speaker. A voice failure belongs in request_compliance or consistency, with synthetic identity ID, message evidence and a focused fix. Do not fail solely because a short exchange has fewer than two messages per speaker. Flag imitation of a real person or a demographic stereotype. For suicide-related exchanges, flag tonal trivialization and actionable self-harm details. For a one-sided or unanswered messaging thread, require one message sender and no replies even when the sender and recipient are both represented in the identity pool. If request.chat_title is present, the local renderer applies it to the chat header; do not require it in Content.title. If series_history is supplied, check continuity and avoid duplicate messages. Local code renders PNG/PDF after this review; never require image or PDF bytes in model output. Assess severity without silently softening it. Use the supplied identity pool and give evidence and focused repairs for failures.',
        }[stage]
        if stage == 'generator':
            role += ' For screenshot time_presentation, keep every canonical message/post/email/page instant at or before captured_at in the selected time_zone; preserve explicit requested dates and offsets and continue connected chronology. Do not invent time_presentation metadata or fixture-era fallback dates; use the supplied capture context. New output follows presentation_policy_version 2. Never put the literal word example anywhere in visible output, and never add fabrication-origin labels; legitimate in-world specimen sample wording is allowed. Browser and email addresses are escaped inert display text only. Internal identity IDs belong only in structured fields needed for validation. The renderer substitutes invented names for those IDs in visible artifacts. Do not add fictional, synthetic, sample, fake, or AI-origin labels to visible content.'
        if stage in {'generator', 'reviewer'}:
            role += ' Inspect all visible text for fabrication cues, formulaic AI phrasing, generic filler and em dashes. In review, cite exact visible wording and give a focused rewrite instruction that preserves facts, safety-critical language and exact user quotations. Never approve unresolved realism findings.'
            role += ' English is the default output language. Follow request.language for every visible title, paragraph, message, field, navigation phrase, and invented display name. Keep brand names, handles, addresses, codes and exact requested quotations intact. If request.language is not English, fill Content.display_names as a list of {identity_id,name} records with one invented name in that language per supplied identity ID, and Content.ui_translations as a list of {source,text} records with a natural translation for every required_ui_strings key. These records are internal; never show their keys or instructions in artifact prose. Preserve the different speakers’ saved personalities through natural register, cadence, warmth and length in the chosen language. Do not import English shorthand into another language or derive voice from nationality. Review all visible text for language consistency and missing records.'
            if language_code(request.language) in {'ja','zh','th','lo','km','my'}:
                role += ' For text written without spaces, target_words and bubble_word_targets are approximate word equivalents, not whitespace-separated tokens. Japanese and Chinese use roughly two to three written characters per equivalent; Thai, Lao, Khmer and Burmese use roughly four. Keep messages naturally concise when asked, and never add artificial spaces to satisfy a count. The local reviewer uses this estimate too.'
        if stage == 'generator' and request.category in {'medical', 'insurance', 'financial'}:
            role += ' Populate category-specific structured fields and line_items where needed. Use the generated identity_id for patient_id or insured_id.'
        kind = record_type(request)
        if stage in {'generator', 'reviewer'} and kind:
            required = ', '.join(RECORD_TYPES[request.category, kind][1])
            role += f' For this {kind}, return Content.fields with these exact required labels and nonempty values: {required}. Use only invented people, organizations, events, identifiers, results and values. Preserve one case or encounter ID consistently. Put narrative in Content.paragraphs; interview entries may use Content.messages with supplied identity senders and ISO 8601 times. For laboratory_report and test_result, provide Content.tables with table_id results and columns keyed test and result, plus optional unit and reference columns. For evidence_log, provide Content.tables with table_id custody and columns keyed timestamp, from, to and purpose; rows must have chronological ISO 8601 timestamps at or after collection. Do not copy a real completed form, agency seal or signature. Keep medical records descriptive and omit actionable doses or treatment instructions. The renderer supplies the form layout.'
            if language_code(request.language) != 'en':
                role += ' Exact required Content.fields labels are internal schema keys. Translate their displayed forms and the record headings in Content.ui_translations; keep field values and narrative in the selected language. Review the visible rendering language rather than treating schema keys as prose.'
        if stage in {'generator', 'reviewer'} and request.category == 'social_media' and request.platform == 'dating_profile':
            role += ' Return a single invented adult dating profile for the phone discovery layout. Content.social.author must identify a supplied invented person; use social.context for a short invented app name and social.timestamp for a plausible capture-time profile timestamp. Content.title is a short discovery headline. Put age (18 or older), occupation and location in concise Content.fields; put one or two short bio sentences in Content.paragraphs. Keep Content.messages empty unless explicitly requested. Do not add likes, shares, engagement copy, real names, real organizations, photos, image links or markup. The renderer supplies the profile portrait when profile pictures are enabled, or a local illustrated cover otherwise, plus inert connection controls and phone navigation. Review age, identity continuity, field coherence and full text visibility.'
        elif stage in {'generator', 'reviewer'} and request.category in {'social_media', 'video_platform'}:
            role += ' For the selected platform populate Content.social with a short invented community/channel context, post author from the supplied identity pool, handle, timestamp and nonnegative likes/comments/shares/views counts. Keep the topic in title and paragraphs, never the application header or community/channel label. Reuse Message sender/text/timestamp for comments or chat, with optional handle and likes. Give each message a unique message_id; parent_id must reference an earlier message_id, or be empty for top-level comments. Keep livestream chat chronological with no parent_id; use social.chat_mode Top chat or Live chat. Never include provenance labels in visible content. No photos or remote assets.'
            if request.visual_parameters.surface == 'desktop_web':
                role += ' This is a desktop browser capture with navigation around the post or video. Keep a concise selected post/video subject and all requested body, fields and comments within the capture. Instagram remains text-first without invented photo media; livestream uses a separate chronological chat pane without filtering supplied messages. Reply relationships must remain explicit and full timestamps must remain visible. Prefer a small number of complete comments over many short fragments when the request leaves counts unspecified.'
        if stage in {'generator', 'reviewer'} and request.category == 'email':
            role += ' Return Content.email with sender {name,address}, a nonempty to recipient list, optional cc, ISO 8601 sent_at, mailbox, unread_count, selected summary and up to eight adjacent inbox rows {sender,subject,summary,sent_at,unread}. Use the supplied invented identity names and plausible public-style email addresses, with coherent invented organization/mail hosts; never use reserved or cue-bearing domains; recipients must be unique across To and Cc. Prefer the supplied identity names and email addresses, never PERSON identifiers as display names. Content.title is the selected subject (at most 240 characters), paragraphs are its complete body, fields are visible details, and messages are optional chronological thread text. Keep the selected summary consistent with the body; the renderer derives the selected list row from this same envelope and subject. Adjacent rows are invented context, never actual records, and may not contradict the selected message. The target_words counts only body paragraphs, thread message text and ordinary field values, excluding subject/envelope/list metadata. Preserve all requested text within the viewport and do not insert origin labels.'
        if stage in {'generator','reviewer'} and request.category == 'forum' and request.visual_parameters.surface == 'desktop_web':
            role += ' Return typed Content.forum with platform matching the request, an invented site_name for generic_forum or the selected product name for a named platform, short context, supplied identity author and ISO published_at. Omit host/path unless explicitly supplied; local code derives them. Use Content.title/paragraphs/fields and ordered messages with unique IDs and earlier parent_id links for replies. Do not use Content.webpage or Content.social. Site and author continuity must match prior content; canonical saved handles cannot change. All visible text is in-world, without example/fabrication labels, raw HTML, external assets or body URLs. Keep requested text concise enough for the viewport without dropping it.'
            if stage == 'reviewer':
                role += ' The local address materializer adds forum.host and forum.path before this review. Their presence is expected even when the request omitted them; check their coherence, not whether the fields are populated.'
        if stage in {'generator','reviewer'} and request.category == 'forum' and request.platform == 'yahoo_answers':
            role += ' Use Yahoo Answers historical Q&A only, with site_name Yahoo Answers. Every question and answer/reply timestamp must be between June 28, 2005 and April 20, 2021 Eastern, and no later than the saved historical capture. Use period-consistent invented content and supplied identities. Give every message a stable ID and ISO timestamp. Root messages must substantively answer the visible question, with child discussion replies. forum.yahoo_answers must contain historical_mode yahoo_answers_preclosure, best_answer_id naming one root, and answer_levels mapping exactly each root ID to an invented level from 1 to 7. This metadata is internal; never write historical/archive/test/fabrication labels in the body. No current posting, composer, modern-period activity or live service claim. Review temporal consistency, relevance and hierarchy; keep all requested text concise and complete.'
        if stage in {'generator','reviewer'} and request.category == 'forum' and request.platform == 'yahoo_news_comments':
            role += ' Use site_name Yahoo News and platform yahoo_news_comments. Content.title is an invented news headline; paragraphs are a complete concise invented article, fields are requested story details, forum.context is the topic/category, and forum.author is the supplied invented byline identity. forum.news.source_name is an invented in-world publication, never a real news source or origin label, and article_reactions is a nonnegative invented reaction count. Root messages are reader comments about this article; child messages respond to earlier comments. Give every comment/reply a stable ID and ISO timestamp, in chronological source order at or after article publication and at or before capture. Message.likes is an invented reaction count. Local code derives visible comment/reply counts from the complete message list. Do not supply qa or yahoo_answers metadata, questions/Best Answer treatment, a historical mode, copied news material, real quotations/statistics/people, images, links, live fetching or provenance labels. Review coherence of headline, source, body, comments, reactions, chronology and supplied identities; preserve all requested text within the desktop capture.'
        if stage in {'generator','reviewer'} and request.category == 'forum' and request.platform == 'quora':
            role += ' For Quora use forum.site_name exactly Quora and platform quora. Content.title is the invented question; paragraphs/fields are question details. Root messages are complete substantive answers responding directly to that question, not unrelated comments; child messages are discussion replies. Give every message an ID and ISO timestamp. forum.qa.answer_credentials maps every root answer ID to a concise invented credential relevant to the answer; no reply IDs belong in this map. Optional question_credential describes the supplied question author, and nonnegative followers/views are invented engagement counts. Message.likes is an invented upvote count. Review answer relevance, coherent credentials and hierarchy explicitly. Keep all question and answer/reply text complete and concise within the requested desktop viewport. Use only supplied invented identities and canonical handles.'
        if stage in {'generator', 'reviewer'} and request.category == 'webpage':
            role += ' Return typed Content.webpage with an invented site_name and matching plausible bare .com/.org/.net host, and one to six short unique navigation labels. Optional section, author from supplied identities, and ISO published_at describe the page. Use bounded sections {heading,paragraphs} and cards {title,text} only for requested extra content. Content.title, paragraphs, fields and messages remain fully visible; forum replies use earlier parent_id references. Return plain text only, never raw HTML/CSS/scripts, URL strings, external assets or model-generated markup. The renderer draws an inert browser and site interface. The word target includes paragraph/message/field text plus section paragraphs and card text, excluding headings/site/navigation metadata. Keep the complete requested content concise enough for the chosen viewport without dropping requested values or adding origin labels.'
        if stage in {'generator', 'reviewer'} and request.category == 'messaging':
            role += ' The saved turn_plan.bubble_count is the exact message count for this artifact, selected within request.message_count. Honor it during generation, review and repairs; do not substitute any other count or the range maximum. Unqualified exchanges, turns, texts and bubbles count visible sent message items, not internal turn runs. An identity pool can include a recipient who does not speak. A one-message plan needs only one sender, while an ordinary multi-message exchange follows the planned speakers and a one-sided thread never adds replies. Keep the requested word target across the selected bubbles; never hide text to fit.'
        if stage in {'generator','reviewer'} and request.category=='messaging' and request.platform=='ai_chatbot':
            role += ' AI CHATBOT ROLE CONTRACT overrides generic human-texting guidance: turn_plan.conversation_roles binds exactly one user and one AI assistant to the supplied identity IDs. Start with the user and alternate one message each, including odd counts. Message.sender must be the exact planned identity_id, never a display name or human alias. Visible labels are You and request.assistant_persona.display_name; the assistant is an AI persona, not the second Faker human name or a real commercial service. Use request.assistant_persona.voice_guidance for every assistant response. Assistant messages directly answer or clarify the immediately preceding user message; review relevance, factual continuity and the requested voice, not merely alternation. Do not give the assistant human-life experiences, human texting errors, slang, bursts or demographic traits. The human user may retain their own style. Preserve invented facts and safety rules; never invent real sources or actionable dosing. Reject wrong roles, labels, counts, repeated speakers, assistant-first order, unrelated replies or persona drift. Assess roles/count/persona under request_compliance and reply relevance/continuity under consistency. An optional display_names list must exactly match the two conversation_roles labels; otherwise omit it. No visible persona/system/provenance explanation.'
        if stage in {'generator', 'reviewer'} and request.category == 'messaging' and request.visual_parameters.surface != 'mobile':
            role += ' This is a desktop messaging capture. Use messages for the complete active conversation with supplied participant IDs, chronological ISO 8601 timestamps and concise natural dialogue. The header is derived from participants or an explicit Channel field; never use the topic summary as a chat name. Content.title is a brief in-thread context subject; include paragraphs and fields only when requested. The word target covers message text plus requested paragraphs and field values, excluding participant labels, timestamps and ancillary navigation. Keep all requested messages visible at the chosen desktop viewport. Return surrounding conversation rows in Content.conversations according to activity_plan; these are separate from active participants and never add selected messages.'
            if request.visual_parameters.surface == 'desktop_app' and request.platform in {'slack', 'microsoft_teams', 'discord'}:
                role += ' For a requested workspace, team or channel, preserve its invented name in a Workspace, Team or Channel field. The renderer uses a stable invented workspace when none is requested; do not introduce extra active participants or replace a participant/channel header with the topic.'
        if stage in {'generator', 'reviewer'} and request.request_version == 2:
            role += ' The local phone renderer preserves complete content across a measured sequence of fixed-size captures. Never shorten or omit requested text solely to fit one screen, and never add page numbers or continuation labels. Preserve message IDs, reply relationships, order and full structured timestamps. capture_count controls local scroll captures, not message count or artifact quantity.'
        elif stage in {'generator', 'reviewer'} and request.category in {'social_media', 'video_platform'}:
            role += ' Keep text concise enough for the requested viewport while retaining all requested content.'
        if stage in {'generator','reviewer'} and payload.get('activity_plan'):
            role += activity_guidance()
            role += ' activity_plan is internal per-artifact planning context. Never copy its selection, level, bounds, composition_seed, request_signature or provenance into visible content. Its neighboring activity targets do not change the selected conversation turn_plan, message_count, quantity or capture_count. Keep the supplied plan unchanged across correction attempts.'
        if self.settings.content_policy:
            role += ' Configured content boundaries: ' + self.settings.content_policy
        body = json.dumps(public_data(payload), ensure_ascii=False, separators=(',', ':'))
        if len(role) + len(body) > self.settings.limits.context_chars:
            raise ValueError('Required context exceeds the configured limit')
        output_tokens = min(spec.output_tokens, max(2048, request.target_words * 3 + 1024))
        allowance = len((role + body + json.dumps(schema.model_json_schema())).encode()) + output_tokens + 512
        spent = state['prior_spent'] + sum(call['charged_tokens'] for call in state['calls'])
        review_reserve = 0 if stage == 'reviewer' else request.target_words * 3 + 4096
        if allowance > spec.context_tokens or spent + allowance + review_reserve > self.settings.limits.token_budget:
            raise ValueError('Token budget or model context exhausted before the required review')
        result = self.backend.invoke(spec, choice.effort, schema,
                                     [{'role': 'system', 'content': role}, {'role': 'user', 'content': body}],
                                     output_tokens)
        usage = result.usage or {}
        measured = usage.get('total_tokens')
        charged = measured if type(measured) is int and measured >= 0 else allowance
        call = dict(stage=stage, model=spec.model, effort=choice.effort,
                    attempt=attempt, charged_tokens=charged, usage=usage or None)
        state['calls'].append(call)
        if spent + charged > self.settings.limits.token_budget:
            raise ValueError('Reported token usage exceeded the job budget')
        if result.error:
            raise ValueError(result.error)
        if request.request_version == 2:
            reject_model_images(result.data)
        self._write_json(cache_path, dict(request_sha256=request_hash, settings_sha256=settings_hash,
                                          schema=schema.__name__,
                                          data=result.data, call=call))
        return schema.model_validate(result.data)

    def _count_ledger(self):
        return ConfirmationLedger(Path(self.settings.data_dir) / 'messaging-confirmations.sqlite')

    def _count_record(self, method, *args, **kwargs):
        ledger = self._count_ledger()
        try:
            return getattr(ledger, method)(*args, **kwargs)
        finally:
            ledger.close()

    def _count_summary(self, record):
        return dict(status=record['status'], confirmation_id=record['confirmation_id'],
                    fingerprint=record['fingerprint'], job_id=record['job_id'],
                    request=record['request'], selected_counts=record['selected_counts'],
                    seed=record['seed'], created_at=record['created_at'], decision_at=record['decision_at'],
                    revision={key: record['execution'].get('kwargs', {}).get(key)
                              for key in ('revision_of', 'revision_feedback', 'title_override')
                              if record['execution'].get('kwargs', {}).get(key) is not None},
                    artifact_id=None, artifacts=[], ground_truth_path=None,
                    actions=dict(confirm=f"confirm-count {record['confirmation_id']} --fingerprint {record['fingerprint']}",
                                 cancel=f"cancel-count {record['confirmation_id']}",
                                 status=f"count-status {record['confirmation_id']}"))

    def count_status(self, confirmation_id):
        return self._count_summary(self._count_record('get', confirmation_id))

    def cancel_count(self, confirmation_id, fingerprint=None):
        record = self._count_record('get', confirmation_id)
        return self._count_summary(self._count_record('cancel', confirmation_id, fingerprint or record['fingerprint']))

    def confirm_count(self, confirmation_id, fingerprint):
        self._count_record('confirm', confirmation_id, fingerprint)
        return self.resume_count(confirmation_id)

    def resume_count(self, confirmation_id):
        record = self._count_record('get', confirmation_id)
        with version_lock(Path(self.settings.data_dir), 'COUNT_' + record['confirmation_id']):
            return self._resume_count(confirmation_id)

    def _resume_count(self, confirmation_id):
        record = self._count_record('get', confirmation_id)
        if record['status'] != 'confirmed':
            raise ValueError('Message count plan needs a separate confirm action before resume')
        execution = record['execution']
        if execution.get('mode')=='html':
            from .html_workflow import HtmlWorkflow
            return HtmlWorkflow(self.settings,backend=self.backend).resume_count(confirmation_id)
        source_hash = execution.get('source_record_sha256')
        if source_hash:
            source = self._output_root(record['job_id']) / f"{execution['kwargs']['revision_of']}.json"
            if source.is_symlink() or not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != source_hash:
                raise ValueError('Revision source changed after count confirmation; request a new plan')
        if execution['mode'] == 'batch':
            return self.run_batch(record['request'], seed=record['seed'], require_human_review=True,
                                  confirmation_id=confirmation_id)
        if execution.get('package_revision'):
            from .package_review import PackageReview
            binding=execution['package_revision']
            review=PackageReview(self.settings)
            try:
                package=review.store.package(binding['package_id'])
                selected=package['slots'][binding['slot']['index']-1]
                target=f"ART_{execution['kwargs']['artifact_index']:06d}"
                if selected.get('artifact_id')!=target:
                    current=review.revision_binding(binding['package_id'],artifact_id=binding['slot']['artifact_id'])
                    if current!=binding:
                        raise ValueError('Package revision selection changed after count confirmation')
                result=self._run(record['request'],seed=record['seed'],confirmation_id=confirmation_id,package_revision=binding,**execution['kwargs'])
                if result['status']=='pending_human_review':
                    from .package_review import package_preview
                    result['package']=package_preview(review.replace_member(binding,result))
                return result
            finally:
                review.close()
        return self.run(record['request'], seed=record['seed'], confirmation_id=confirmation_id,
                        **execution['kwargs'])

    def _count_request(self, request, job_id):
        values = request.model_dump()
        values.update(job_id=job_id, presentation_policy_version=2)
        return values

    def _prepare_count_request(self, request):
        if request.category != 'messaging':
            return request
        if request.presentation_policy_version not in (None, 2):
            raise ValueError('New artifacts require presentation_policy_version 2')
        values = materialize_activity_request(request.model_dump())
        values['presentation_policy_version'] = 2
        if self.renderer is render_local and request.request_version == 1 and request.visual_parameters.surface == 'mobile' and any(value in {'png','html'} for value in request.output_formats):
            visual = dict(values['visual_parameters'])
            dimensions = (visual.pop('width', None), visual.pop('height', None))
            visual['device_profile'] = {(390, 844): 'iphone_notch', (360, 800): 'android_gesture'}.get(dimensions, 'iphone_island')
            values.update(request_version=2, visual_parameters=visual)
        return parse_category_request(values)

    def _count_constraints(self, request, feedback=None):
        text = feedback if feedback is not None else ' '.join((request.prompt, request.scenario))
        explicit = explicit_message_count(text, participants=request.participants,
                                          one_sided=is_one_sided(request), revision=feedback is not None)
        if explicit is not None and explicit != request.message_count.model_dump():
            raise ValueError('Explicit messaging count conflicts with structured message_count bounds')

    def _pending_count(self, request, counts, seed, job_id, execution):
        binding = hashlib.sha256(json.dumps(execution, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        record = self._count_record('create_pending', self._count_request(request, job_id), counts, seed,
                                    job_id, execution, revision_identity=binding)
        return self._count_summary(record)

    def _authorize_count(self, confirmation_id, request, count, seed, job_id, artifact_index, execution=None):
        record = self._count_record('get', confirmation_id)
        if record['status'] != 'confirmed':
            raise ValueError('Message count plan has not been confirmed in a separate user action')
        expected = dict(record['request'])
        index = artifact_index - 1 if record['execution']['mode'] == 'batch' else 0
        if index < 0 or index >= len(record['selected_counts']):
            raise ValueError('Artifact is outside the confirmed message-count plan')
        if record['execution']['mode'] == 'batch':
            expected['quantity'] = 1
            if expected.get('package_connected'):
                expected.pop('package_connected',None)
            if expected.get('scenario_part') and not record['request'].get('package_connected'):
                expected['scenario_part'] += index
        if expected != self._count_request(request, job_id) or record['seed'] != seed or record['job_id'] != job_id or record['selected_counts'][index] != count:
            raise ValueError('Confirmation does not match the normalized request and selected message count')
        if execution is not None and record['execution']['mode'] != 'batch' and record['execution'] != execution:
            raise ValueError('Confirmation does not match this generation or revision plan')
        return record, index

    def _reusable_count(self, source, request, count, seed, job_id, feedback, title_override):
        audit = source.get('message_confirmation') or {}
        if not audit or title_override is not None:
            return None
        explicit = explicit_message_count(feedback, participants=request.participants, one_sided=is_one_sided(request), revision=True)
        safe = explicit == request.message_count.model_dump()
        safe = safe or bool(re.fullmatch(r"[\w\s,.'’!?-]+", feedback)) and bool(re.search(
            r'\b(?:tone|wording|grammar|punctuation|clearer|concise|clarity)\b', feedback, re.I))
        if re.search(r'\b(?:topic|scenario|subject|identity|identities|participant|participants|name|names|title|platform|surface|about|instead)\b', feedback, re.I):
            safe = False
        if not safe:
            return None
        try:
            record, index = self._authorize_count(audit['confirmation_id'], request, count, seed, job_id,
                                                  audit['selection_index'] + 1)
        except (ValueError, KeyError):
            return None
        if audit['fingerprint'] != record['fingerprint'] or audit['selected_count'] != count:
            return None
        return record, index

    def run(self, request, artifact_index=1, seed=0, scenario_override=None, budget_spent=0,
            require_human_review=False, shared_identities=False, series_history=None, batch_quantity=1,
            identity_override=None, persona_override=None, story_index=None, revision_of=None,
            revision_feedback='', revision_source=None, persona_selection_override=None, message_count_override=None, title_override=None, time_context_override=None, policy_migration=None, confirmation_id=None, persona_revision=None):
        arguments = dict(locals())
        arguments.pop('self')
        raw=request.model_dump() if isinstance(request,Request) else request
        if 'html' in raw.get('output_formats',[]):
            from .html_workflow import HtmlWorkflow
            html=HtmlWorkflow(self.settings,backend=self.backend)
            existing=self._output_root(raw['job_id'])/f'ART_{artifact_index:06d}.json' if raw.get('job_id') else None
            if existing is None or not existing.exists() or html.owns(raw['job_id'],f'ART_{artifact_index:06d}'):
                if any(value is not None for value in (scenario_override,identity_override,persona_override,revision_of,revision_source,persona_selection_override,message_count_override,title_override,time_context_override,policy_migration,persona_revision)) or shared_identities or series_history or batch_quantity!=1 or artifact_index!=1 or revision_feedback:
                    raise ValueError('HTML execution overrides require its dedicated revision or batch API')
                return html.run(request,seed=seed,confirmation_id=confirmation_id)
        if confirmation_id and self._count_record('get', confirmation_id)['execution']['mode'] == 'batch':
            raise ValueError('Batch confirmation must resume through run_batch or resume_count')
        return self._run(**arguments)

    def _run(self, request, artifact_index=1, seed=0, scenario_override=None, budget_spent=0,
            require_human_review=False, shared_identities=False, series_history=None, batch_quantity=1,
            identity_override=None, persona_override=None, story_index=None, revision_of=None,
            revision_feedback='', revision_source=None, persona_selection_override=None, message_count_override=None, title_override=None, time_context_override=None, policy_migration=None, confirmation_id=None, persona_revision=None, package_id=None, package_revision=None):
        raw_request=request.model_dump() if isinstance(request,Request) else request
        try:
            request=parse_category_request(raw_request)
            self.settings.check_request(request)
        except ValueError as error:
            record_policy_conflict(self.settings.data_dir,raw_request,error,'artifact_request',revision_of)
            raise
        if confirmation_id and request.category != 'messaging':
            raise ValueError('Count confirmation requires the matching messaging request')
        if request.quantity != 1:
            raise ValueError('Run one artifact per call; use run_batch for a batch')
        if type(artifact_index) is not int or artifact_index < 1:
            raise ValueError('Artifact index must be a positive integer')
        authorized_plan = self._count_record('get', confirmation_id) if confirmation_id else None
        job_id = request.job_id or (authorized_plan['job_id'] if authorized_plan else 'JOB_' + uuid.uuid4().hex[:12].upper())
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', job_id):
            raise ValueError('Job ID must be a safe local identifier')
        artifact_id = f'ART_{artifact_index:06d}'
        self._database_path()
        previous_scenario = None if package_id and scenario_override else self._previous_scenario(request)
        root = self._output_root(job_id)
        prior_path = root / f'{artifact_id}.json'
        if request.request_version == 2 and root.exists():
            with version_lock(root, artifact_id):
                recover_decision(self, root, artifact_id)
        if root.exists() and (root/('.'+artifact_id+'.html-decision.json')).exists():
            from .html_review import recover
            with version_lock(root,artifact_id):recover(self,root,artifact_id)
        if prior_path.is_file():
            prior = json.loads(prior_path.read_text(encoding='utf-8'))
            if prior.get('package_id')!=package_id:
                raise ValueError('Existing artifact belongs to a different package selection')
            if confirmation_id:
                audit = prior.get('message_confirmation') or {}
                if audit.get('confirmation_id') != confirmation_id or audit.get('fingerprint') != authorized_plan['fingerprint'] or authorized_plan['status'] != 'confirmed':
                    raise ValueError('Confirmation does not match the saved artifact authorization')
            if prior.get('request',{}).get('presentation_policy_version')==2 and request.presentation_policy_version is None:
                request=parse_category_request(dict(request.model_dump(),presentation_policy_version=2))
            if prior.get('activity_plan'):
                request=parse_category_request(materialize_activity_request(request.model_dump(),text='' if prior.get('revision_of') else None))
            prior_request = parse_category_request(prior.get('request', {})).model_dump()
            if prior_request != request.model_dump():
                raise ValueError('Existing artifact ID belongs to a different request')
            if prior.get('status') == 'cleanup_pending':
                with version_lock(root, artifact_id):
                    prior = recover_avatar_record(self, prior, explicit=True)
                return prior
            if 'html' in request.output_formats and prior['status'] in {'accepted','pending_human_review'}:
                from .html_artifacts import validate_review_binding
                validate_review_binding(self,prior)
                if prior.get('package_id'):
                    from .package_review import PackageReview
                    with PackageReview(self.settings) as review:
                        if review.status(prior['package_id'])['validation_errors']:raise ValueError('Cached HTML package failed validation')
                    return prior
                if request.request_version!=2:
                    from .html_review import validate_set
                    directory=Path(self.settings.accepted_dir).absolute()/request.category/(job_id+'_'+artifact_id) if prior['status']=='accepted' else root
                    validate_set(self,prior,directory)
                    return prior
            if request.request_version == 2 and prior.get('capture_manifest'):
                validate_capture_set(prior)
                return prior
            if prior.get('status') in {'approved', 'accepted', 'pending_human_review'}:
                try:
                    for artifact in prior.get('artifacts', []):
                        category, platform = render_route(request)
                        expected = (Path(self.settings.accepted_dir) / category / f"{job_id}_{artifact_id}.{artifact['format']}"
                                    if prior['status'] in {'approved','accepted'} else root / f"{artifact_id}.{artifact['format']}")
                        self._validate_render(artifact, expected, artifact['format'], category, platform,
                                              request.visual_parameters.surface, request.requested_alias,
                                              dict(width=request.visual_parameters.width, height=request.visual_parameters.height), request.visual_parameters.device, legacy=request.presentation_policy_version!=2 or not (prior.get('content') or {}).get('time_presentation'))
                    if not prior.get('artifacts'):
                        raise ValueError('Saved artifact has no files')
                except (ValueError, OSError, KeyError) as error:
                    prior['status'] = 'quarantined'
                    prior['error'] = 'Cached artifact failed integrity validation: ' + str(error)
                    self._write_json(prior_path, prior)
                    if prior.get('run_id'):
                        store = Store(self._database_path())
                        try:
                            store.update_run(prior['run_id'], status='quarantined', issues=[prior['error']])
                        finally:
                            store.close()
            prior['ground_truth_path'] = str(prior_path.resolve())
            return prior
        try:
            if request.presentation_policy_version not in (None,2):
                raise ValueError('New artifacts require presentation_policy_version 2')
            values=materialize_activity_request(materialize_forum_route(request.model_dump()),text='' if revision_of else None)
            request=parse_category_request(dict(values,presentation_policy_version=2))
            if request.category == 'forum':
                selected, surface = forum_prompt_route(request.prompt)
                if selected and selected != request.platform or surface and surface != request.visual_parameters.surface:
                    raise ValueError('Explicit forum prompt conflicts with the structured platform or surface')
                if request.visual_parameters.surface == 'desktop_web':
                    from .intent_agent import explicit_web_address_inputs
                    for key,value in explicit_web_address_inputs(request.prompt,webpage_scope=True).items():
                        if getattr(request,key) != value:
                            raise ValueError('Explicit forum browser address conflicts with the structured request')
            if request.category == 'forum' and request.visual_parameters.surface == 'desktop_web':
                (self._template_registry('forum',request.platform,surface='desktop_web') or TemplateRegistry()).resolve('forum',request.platform,'desktop_web')
            validate_requested_presentation(request)
            explicit_mailboxes=explicit_email_addresses(request.prompt)
            if request.category=='email' and any(request.email_addresses.get(role)!=address for role,address in explicit_mailboxes.items()):
                raise ValueError('Explicit mailbox prompt conflicts with structured email_addresses')
            validate_prompt_time(request)
            validate_prompt_language(request)
            selected_capture=request.captured_at
            if request.category == 'forum' and request.platform == 'yahoo_answers':
                from .historical_forum import DEFAULT_CAPTURE, validate_historical_instant
                selected_capture=request.captured_at or DEFAULT_CAPTURE
                validate_historical_instant((time_context_override or {}).get('captured_at') or selected_capture,request.time_zone or 'UTC',capture=True)
            time_context=time_context_override or make_time_context(time_locale(request.language,request.faker.locale),request.time_zone or 'UTC',selected_capture or datetime.now(timezone.utc).isoformat()) if request.category in SCREEN_CATEGORIES or 'png' in request.output_formats else None
        except ValueError as error:
            record_policy_conflict(self.settings.data_dir,request,error,'artifact_preflight',revision_of)
            raise
        if self.renderer is render_local and request.request_version == 1 and request.category in PHONE_CATEGORIES and request.visual_parameters.surface == 'mobile' and any(value in {'png','html'} for value in request.output_formats):
            values = request.model_dump()
            visual = dict(values['visual_parameters'])
            dimensions = (visual.pop('width', None), visual.pop('height', None))
            profile = {(390, 844): 'iphone_notch', (360, 800): 'android_gesture'}.get(dimensions, 'iphone_island')
            visual['device_profile'] = profile
            values['visual_parameters'] = visual
            values['request_version'] = 2
            request = parse_category_request(values)
            self.settings.check_request(request)
        authorization = None
        authorization_index = 0
        if request.category == 'messaging':
            self._count_constraints(request, revision_feedback if revision_of else None)
            source = None
            source_hash = None
            if revision_of:
                source_path = root / f'{revision_of}.json'
                if not re.fullmatch(r'ART_[0-9]{6}', revision_of) or source_path.is_symlink() or not source_path.is_file():
                    raise ValueError('Revision source is missing or unsafe')
                source_raw = source_path.read_bytes()
                source = json.loads(source_raw)
                source_hash = hashlib.sha256(source_raw).hexdigest()
            selected = select_message_count(request, story_index or artifact_index, seed, job_id,
                                            one_sided=is_one_sided(request), selected_count=message_count_override)
            if message_count_override is not None and not confirmation_id and not revision_of:
                natural = select_message_count(request, story_index or artifact_index, seed, job_id,
                                               one_sided=is_one_sided(request))
                if selected != natural:
                    raise ValueError('Selected count override requires a saved revision or confirmed plan')
            kwargs = dict(artifact_index=artifact_index, scenario_override=scenario_override,
                          budget_spent=budget_spent, require_human_review=True, shared_identities=shared_identities,
                          series_history=series_history, batch_quantity=batch_quantity, identity_override=identity_override,
                          persona_override=persona_override, story_index=story_index, revision_of=revision_of,
                          revision_feedback=revision_feedback, revision_source=revision_source,
                          persona_selection_override=persona_selection_override, message_count_override=selected,
                          title_override=title_override, time_context_override=time_context_override, policy_migration=policy_migration,
                          persona_revision=persona_revision)
            if package_id:
                kwargs['package_id']=package_id
            execution = dict(mode='single', kwargs=kwargs, source_record_sha256=source_hash)
            if package_revision:
                execution['package_revision']=package_revision
            if confirmation_id:
                authorization, authorization_index = self._authorize_count(confirmation_id, request, selected, seed,
                                                                             job_id, artifact_index, execution)
            elif selected > 20 and source and persona_revision is None and scenario_override == source.get('scenario') and identity_override == source.get('identities') and revision_source == source.get('content') and persona_override == (source.get('personas') or None):
                reusable = self._reusable_count(source, request, selected, seed, job_id, revision_feedback, title_override)
                if reusable:
                    authorization, authorization_index = reusable
            if selected > 20 and authorization is None:
                pending = self._pending_count(request, [selected], seed, job_id, execution)
                if pending['status'] != 'confirmed':
                    return pending
                authorization = self._count_record('get', pending['confirmation_id'])
            if authorization is not None:
                require_human_review = True
            message_count_override = selected
        state: ArtifactState = dict(status='running', request=request.model_dump(), attempt=0,
                                    findings=[], artifacts=[], calls=[], corrections=[], prior_spent=budget_spent,
                                    semantic_sampled=False, job_id=job_id, artifact_id=artifact_id)

        saved_activity=None
        if revision_of:
            source_path=root/f'{revision_of}.json'
            if not re.fullmatch(r'ART_[0-9]{6}',revision_of) or source_path.is_symlink() or not source_path.is_file():
                raise ValueError('Activity revision source is missing or unsafe')
            saved_activity=json.loads(source_path.read_text()).get('activity_plan')
        activity=plan_activity(request,job_id,story_index or artifact_index,seed,
                               selected_messages=message_count_override if request.category=='messaging' else None,
                               saved=saved_activity)
        if activity is not None:
            validate_activity_plan(activity,request)
            activity_root=root/'.activity'
            if activity_root.is_symlink():raise ValueError('Activity plan directory cannot be a symlink')
            activity_root.mkdir(parents=True,exist_ok=True)
            activity_path=activity_root/f'{artifact_id}.json'
            if activity_path.is_symlink():raise ValueError('Activity plan cannot be a symlink')
            if activity_path.exists():
                if json.loads(activity_path.read_text())!=activity:raise ValueError('Saved activity plan conflicts with this artifact request')
            else:self._write_json(activity_path,activity)
            state['activity_plan']=activity

        def scenario(current):
            plan = Plan.model_validate(scenario_override) if scenario_override else self._call(
                'planner', Plan, request,
                dict(request=request.model_dump(), artifact_index=artifact_index,
                     batch_quantity=batch_quantity,
                     previous_scenario=previous_scenario), 1, state)
            if plan.clarification:
                raise ValueError('Scenario needs clarification: ' + plan.clarification)
            state['scenario'] = plan.model_dump()
            return dict(state)

        def identity(current):
            if identity_override is not None:
                generated = identity_override
            else:
                default_count = 3 if request.category == 'email' else 2 if request.category == 'messaging' or record_type(request) else 1
                if 'thread_entries' in state.get('activity_plan',{}).get('targets',{}):
                    default_count=max(1,min(3,state['activity_plan']['targets']['thread_entries']))
                count = request.participants.maximum if request.participants else default_count
                offset = 0 if shared_identities else (artifact_index - 1) * count
                generated = [generate_identity(offset + index, seed=seed,
                                               locale=request.faker.locale, job_id=job_id,
                                               identity_group=request.identity_group,
                                               reuse_identities=request.reuse_identities).model_dump()
                             for index in range(1, count + 1)]
            used_emails=set()
            email_seed=f'group:{request.identity_group}' if request.reuse_identities else job_id
            generated=[dict(person) for person in generated]
            for person in generated:
                if person.get('address_policy_version')!=2:
                    person['email']=invented_email_v2(person['identity_id'],email_seed,display_name=person['name'],used=used_emails)
                person['email']=validate_email_v2(person['email'])
                person['address_policy_version']=2
                used_emails.add(person['email'])
            if online_handles_enabled(request) or request.identity_handles:
                generated=assign_online_handles(generated,request,seed,job_id,preserve_legacy=identity_override is not None)
            state['identity'] = generated[0]
            state['identities'] = generated
            return dict(state)

        def persona(current):
            if persona_revision is not None:
                profiles, selection = assign_personas(state['identities'], request, seed, job_id)
                original_profiles = persona_revision['profiles']
                if not persona_revision['all']:
                    target_keys = set(persona_revision['target_roles'])
                    targets = {person['identity_id'] for index, person in enumerate(state['identities'], 1)
                               if target_keys.intersection({person['identity_id'], original_profiles[person['identity_id']]['role'], f'speaker_{index}'})}
                    profiles = {identity_id: profiles[identity_id] if identity_id in targets else profile
                                for identity_id, profile in original_profiles.items()}
                    selection['preserved_identity_ids'] = sorted(set(original_profiles) - targets)
            elif persona_override is not None:
                profiles = {key: PersonaProfile.model_validate(value).model_dump()
                            for key, value in persona_override.items()}
                if set(profiles) != {person['identity_id'] for person in state['identities']}:
                    raise ValueError('Revision persona identities do not match the supplied identity pool')
                selection = persona_selection_override or dict(
                    seed=seed, identity_group=request.identity_group,
                    global_guidance=request.voice_guidance,
                    speaker_styles=dict(request.speaker_styles), no_emojis=False)
            elif personas_enabled(request):
                profiles, selection = assign_personas(state['identities'], request, seed, job_id)
            else:
                profiles, selection = {}, {}
            if request.category=='messaging' and request.platform=='ai_chatbot':
                roles=ai_roles(request,state['identities'])
                profiles[roles[0]['identity_id']]['role']='user'
                assistant=profiles[roles[1]['identity_id']]
                assistant.update(role='assistant',guidance=request.assistant_persona.voice_guidance,guidance_source='assistant_persona',
                                 archetype='patient',personality='clear and helpful AI assistant',preset_id='ai_assistant',
                                 burst_tendency='single',bubble_length='medium',emoji_frequency='none',emoji_preference='none',
                                 emoji_placement=None,emoji_palette=[],punctuation_style='polished',punctuation='complete',
                                 capitalization_style='standard',spelling_error_tendency='none',grammar_style='standard',
                                 swearing_level='none',abbreviation_frequency='none',slang_frequency='none',
                                 preferred_expression_families=[],preferred_short_forms=[],cadence='measured',
                                 vocabulary_register='plain',emotional_expressiveness='steady',directness='balanced')
                profiles[roles[1]['identity_id']]=PersonaProfile.model_validate(assistant).model_dump()
                selection['conversation_roles']=roles
            state['personas'] = profiles
            state['persona_selection'] = selection
            return dict(state)

        def turn_plan(current):
            state['turn_plan'] = plan_turns(request, state['identities'], state['personas'],
                                            story_index or artifact_index, seed=seed, job_id=job_id,
                                            selected_count=message_count_override)
            return dict(state)

        def generate(current):
            state['attempt'] += 1
            try:
                content = self._call('generator', Content, request,
                                     dict(request=request.model_dump(), scenario=state['scenario'],
                                          identity=state['identity'], identities=ai_model_identities(request,state['identities']),
                                          site_context={key:getattr(request,key) for key in ('site_name','site_host','page_path')},
                                          time_presentation=time_context,
                                          personas=state['personas'], persona_selection=state['persona_selection'],
                                          shorthand_guide=shorthand_guide(state['personas']),
                                          turn_plan=state['turn_plan'],
                                          **({'activity_plan':state['activity_plan']} if 'activity_plan' in state else {}),
                                          required_ui_strings=artifact_ui_strings(request),
                                          findings=state['findings'], previous_content=state.get('content') or revision_source,
                                          revision_feedback=revision_feedback, title_override=title_override,
                                          artifact_index=story_index or artifact_index,
                                          batch_quantity=batch_quantity,
                                          series_history=series_history or []), state['attempt'], state)
            except ValidationError as error:
                state['content'] = None
                state['findings'] = [dict(criterion='schema', evidence='Invalid structured content',
                                          fix=str(error)[:500])]
                state['corrections'].append(dict(attempt=state['attempt'], source=None,
                                                 findings=list(state['findings']), outcome='schema_invalid'))
                return dict(state)
            if content.refusal:
                raise ValueError('Generation refused: ' + content.refusal)
            normalized=(content.model_dump() if request.category=='messaging' and request.platform=='ai_chatbot'
                        else model_handle_content(content.model_dump(),state['identities'],request.platform))
            if title_override is not None:
                normalized=Content.model_validate(dict(normalized,title=title_override)).model_dump()
            prior=revision_source or (series_history[-1] if series_history else None)
            normalized['presentation_policy_version']=2
            if time_context:
                normalized['time_presentation']=time_context
            else:
                normalized.pop('time_presentation',None)
            enabled=True
            try:
                normalized=materialize_email_addresses(normalized,request.email_addresses)
                state['content']=materialize_web_address(normalized,request,state['identities'],prior,enabled)
            except ValueError as error:
                state['content']=None
                state['findings']=[dict(criterion='address',evidence=str(error),fix='Use a coherent visible title and context with a safe canonical address; preserve explicit host/path values or report the conflict')]
                state['corrections'].append(dict(attempt=state['attempt'],source=normalized,findings=list(state['findings']),outcome='address_invalid'))
            return dict(state)

        def after_generate(current):
            if state.get('content'):
                return 'evaluate'
            return 'generate' if state['attempt'] < self.settings.limits.attempts else 'quarantine'

        def evaluate(current):
            validate_activity_plan(state.get('activity_plan'),request)
            content = Content.model_validate(state['content'])
            findings = activity_findings(content,request,state.get('activity_plan'),state['identities'])
            findings.extend(realism_findings(content.model_dump(),request.language,request.prompt))
            if request.category=='messaging' and request.platform=='ai_chatbot':
                findings.extend(ai_conversation_findings(content,state['turn_plan']))
            if time_context:
                try:
                    validate_content_time(content.model_dump(),time_context,record=bool(record_type(request)))
                except ValueError as error:
                    findings.append(dict(criterion='chronology',evidence=str(error),fix='Preserve explicit instants; use valid ISO timestamps in the selected zone at or before capture, and after preceding connected messages'))
            try:
                validate_visible_content(content.model_dump())
                if content.email:
                    for party in [content.email.sender,*content.email.to,*content.email.cc,*[row.sender for row in content.email.inbox]]:
                        validate_email_v2(party.address)
            except ValueError as error:
                findings.append(dict(criterion='self_reference',evidence=str(error),fix='Use plausible supplied email identities and in-world text with no literal example or fabrication-origin wording'))
            try:
                validate_category_content(request, content, state['identities'])
            except (ValueError, ValidationError) as error:
                findings.append(dict(criterion='category_schema', evidence='Missing or inconsistent structured fields',
                                     fix=str(error)[:500]))
            text_parts = content.paragraphs + [message.text for message in content.messages] + [field.value for field in content.fields]
            if record_type(request):
                text_parts.extend(str(value) for table in content.tables for row in table.rows for value in row if value is not None)
            if content.webpage:
                text_parts.extend(value for section in content.webpage.sections for value in section.paragraphs)
                text_parts.extend(card.text for card in content.webpage.cards)
            visible_parts = [content.title, *text_parts, *(field.label for field in content.fields),
                             *(item.description for item in content.line_items)]
            findings.extend(language_findings(state['content'], request.language, request.prompt))
            if language_code(request.language) != 'en':
                if len(content.display_names) != len(display_name_map(content.model_dump())) or len(content.ui_translations) != len(translation_map(content.model_dump())):
                    findings.append(dict(criterion='output_language',evidence='Duplicate localization record keys',fix='Provide exactly one name and one translation per required key'))
                missing_names = {person['identity_id'] for person in state['identities']} - set(display_name_map(content.model_dump()))
                extra_names = set(display_name_map(content.model_dump())) - {person['identity_id'] for person in state['identities']}
                missing_ui = set(artifact_ui_strings(request)) - set(translation_map(content.model_dump()))
                if missing_names:
                    findings.append(dict(criterion='output_language',evidence='Missing localized display names: '+', '.join(sorted(missing_names)),fix='Supply invented display_names for every identity in the requested language'))
                if missing_ui:
                    findings.append(dict(criterion='output_language',evidence='Missing interface translations: '+', '.join(sorted(missing_ui)),fix='Supply ui_translations for each required interface phrase in the requested language'))
                if extra_names:
                    findings.append(dict(criterion='output_language',evidence='Unknown localized identities: '+', '.join(sorted(extra_names)),fix='Use only supplied identity IDs for display names'))
            if content.social:
                visible_parts.extend((content.social.context, content.social.handle))
            if content.conversations:
                visible_parts.extend(value for row in content.conversations for value in (row.name,row.preview))
            if content.email:
                visible_parts.extend([content.email.summary, content.email.mailbox, content.email.sender.name,
                                      *(party.name for party in [*content.email.to, *content.email.cc]),
                                      *(value for row in content.email.inbox for value in (row.sender.name, row.subject, row.summary))])
            if content.webpage:
                visible_parts.extend([content.webpage.site_name, content.webpage.section, content.webpage.author,
                                      *content.webpage.navigation, *(section.heading for section in content.webpage.sections),
                                      *(card.title for card in content.webpage.cards)])
            prose_parts = content.paragraphs + [message.text for message in content.messages]
            normalized = [' '.join(value.lower().split()) for value in prose_parts]
            if len(normalized) != len(set(normalized)):
                findings.append(dict(criterion='repetition', evidence='Duplicate text blocks', fix='Remove repeated content'))
            if any(re.search(r'\[(TODO|INSERT|PLACEHOLDER)\]', value, re.I) for value in visible_parts):
                findings.append(dict(criterion='completeness', evidence='Placeholder remains', fix='Complete the draft'))
            if any(cue_in_text(value) for value in visible_parts):
                findings.append(dict(criterion='self_reference', evidence='Draft identifies itself as a fabricated sample',
                                     fix='Write only in-world content without a fabrication disclaimer'))
            if content.messages:
                aliases=identity_aliases(state['identities'],request.platform)
                allowed=set(aliases)
                if request.category == 'email' and content.email:
                    allowed.update(value for party in [content.email.sender, *content.email.to, *content.email.cc]
                                   for value in (party.name, party.address))
                raw_senders={message.sender for message in content.messages}
                senders={aliases[value]['identity_id'] if value in aliases else value for value in raw_senders}
                if not raw_senders <= allowed:
                    findings.append(dict(criterion='identity', evidence='Unknown message sender',
                                         fix='Use only supplied synthetic participant identities'))
                one_sided = is_one_sided(request)
                if one_sided and len(senders) != 1:
                    findings.append(dict(criterion='participants', evidence=f'{len(senders)} distinct message senders',
                                         fix='Use one message sender and no replies'))
                elif not one_sided and request.platform!='ai_chatbot' and request.participants and not request.participants.minimum <= len(senders) <= request.participants.maximum:
                    findings.append(dict(criterion='participants', evidence=f'{len(senders)} distinct message senders',
                                         fix='Meet the requested participant bounds'))
                if request.message_count and not request.message_count.minimum <= len(content.messages) <= request.message_count.maximum:
                    findings.append(dict(criterion='message_count', evidence=f'{len(content.messages)} messages',
                                         fix='Meet the requested message count bounds'))
                selected_count = state['turn_plan'].get('bubble_count') if request.category == 'messaging' else None
                if not one_sided and not request.participants and selected_count is not None and selected_count > 1:
                    planned_senders = {turn['identity_id'] for turn in state['turn_plan']['turns']}
                    actual_senders = {person['identity_id'] for person in state['identities']
                                      if senders.intersection({person['identity_id'], person['name'], person['username'], person.get('handle','')})}
                    if not planned_senders <= actual_senders:
                        findings.append(dict(criterion='participants', evidence='An ordinary exchange omits a planned speaker',
                                             fix='Include both planned speakers while preserving the selected message count'))
                if selected_count is not None and len(content.messages) != selected_count:
                    findings.append(dict(criterion='message_count', evidence=f'{len(content.messages)} messages; turn plan selected {selected_count}',
                                         fix=f'Generate exactly {selected_count} messages for this artifact'))
                timestamps = []
                for message in content.messages:
                    try:
                        if not message.timestamp:
                            raise ValueError('Missing timestamp')
                        timestamps.append(validate_timestamp(message.timestamp,time_context['time_zone']) if time_context else datetime.fromisoformat(message.timestamp))
                    except ValueError:
                        findings.append(dict(criterion='timestamps', evidence='Invalid or missing timestamp',
                                             fix='Use ISO 8601 timestamps for every message'))
                        break
                if len(timestamps) == len(content.messages):
                    try:
                        if timestamps != sorted(timestamps):
                            findings.append(dict(criterion='chronology', evidence='Messages out of order',
                                                 fix='Keep message timestamps chronological'))
                        if series_history and series_history[-1].get('messages'):
                            prior_time = (validate_timestamp(series_history[-1]['messages'][-1]['timestamp'],time_context['time_zone']) if time_context else datetime.fromisoformat(series_history[-1]['messages'][-1]['timestamp']))
                            if timestamps[0] <= prior_time:
                                findings.append(dict(criterion='series_continuity', evidence='Messages overlap an earlier image',
                                                     fix='Start after the preceding image'))
                    except TypeError:
                        findings.append(dict(criterion='chronology', evidence='Inconsistent timezone formats',
                                             fix='Use consistent ISO 8601 timezones'))
                    except ValueError:
                        findings.append(dict(criterion='series_continuity', evidence='Earlier image has an invalid timestamp',
                                             fix='Use valid ISO 8601 timestamps across the series'))
                if series_history:
                    earlier = {message['text'].strip().lower() for item in series_history
                               for message in item.get('messages', [])}
                    if any(message.text.strip().lower() in earlier for message in content.messages):
                        findings.append(dict(criterion='series_continuity', evidence='Message repeats an earlier image',
                                             fix='Write new messages for this image'))
                if state['personas']:
                    findings.extend(voice_findings(content, state['identities'], state['personas'],
                                                   state['turn_plan'], request))
            elif request.message_count:
                findings.append(dict(criterion='message_count', evidence='No messages generated',
                                     fix='Generate the requested number of messages'))
            words = count_text_units(text_parts, request.language)
            if abs(words - request.target_words) > request.target_words * self.settings.limits.word_tolerance:
                findings.append(dict(criterion='request_compliance', evidence=f'{words} words',
                                     fix=f'Meet the {request.target_words}-word target'))
            sampled = True
            state['semantic_sampled'] = sampled
            if sampled:
                report = self._call('reviewer', QualityReport, request,
                                    dict(request=request.model_dump(), scenario=state['scenario'],
                                         identity=state['identity'], identities=ai_model_identities(request,state['identities']), content=state['content'],
                                         personas=state['personas'], persona_selection=state['persona_selection'],
                                         shorthand_guide=shorthand_guide(state['personas']),
                                         turn_plan=state['turn_plan'],
                                         **({'activity_plan':state['activity_plan']} if 'activity_plan' in state else {}),
                                         required_ui_strings=artifact_ui_strings(request),
                                         deterministic_findings=findings,
                                         revision_feedback=revision_feedback,
                                         batch_quantity=batch_quantity,
                                         series_history=series_history or []), state['attempt'], state)
                findings += [dict(criterion=item.name, evidence=item.evidence, fix=item.issue)
                             for item in report.criteria if not item.passed]
                state['evaluation'] = report.model_dump()
            else:
                state['evaluation'] = None
            state['findings'] = findings
            state['corrections'].append(dict(attempt=state['attempt'], source=state['content'],
                                             findings=list(findings),
                                             outcome='revision_needed' if findings else 'review_passed'))
            return dict(state)

        def route(current):
            if not state['findings']:
                return 'render'
            return 'generate' if state['attempt'] < self.settings.limits.attempts else 'quarantine'

        def render(current):
            root = self._output_root(job_id)
            root.mkdir(parents=True, exist_ok=True)
            category, platform = render_route(request)
            if 'html' in request.output_formats:
                from .html_artifacts import begin_html_render
                begin_html_render(root,artifact_id,request)
            if request.category=='messaging' and request.platform=='ai_chatbot':
                state['content']['display_names']=[dict(identity_id=role['identity_id'],name=role['display_name']) for role in state['turn_plan']['conversation_roles']]
            translated_names = display_name_map(state['content'])
            names = {person['identity_id']: translated_names.get(person['identity_id'],person['name']) for person in state['identities']}
            displayed = presentation_content(state['content'], state['identities'])
            messages = [dict(message, sender=original['sender'] if request.request_version == 2 else names.get(original['sender'], message['sender']))
                        for original, message in zip(state['content'].get('messages', []), displayed.get('messages', []))]
            display_identities = [dict(person,name=names[person['identity_id']]) for person in state['identities']]
            viewer_identity = next((person for person in display_identities if person['name'].casefold() == 'you'), display_identities[0])
            content = dict(displayed, messages=messages,
                           **({'activity_plan':state['activity_plan']} if 'activity_plan' in state else {}),
                           identity=viewer_identity, identities=display_identities, scenario=state['scenario'])
            if category == 'messaging':
                contacts = [names[person['identity_id']] for person in state['identities']
                            if person['identity_id'] != viewer_identity['identity_id']]
                if request.chat_title or contacts:
                    content['chat_title'] = request.chat_title or (translation_map(state['content']).get('Group chat','Group chat') if len(contacts) > 1 else contacts[0])
            registry = self._template_registry(category, platform or category, surface=request.visual_parameters.surface)
            formats=['png'] if request.request_version==2 else request.output_formats
            for output_format in formats:
                path = root / f'{artifact_id}.{output_format}'
                for render_attempt in range(1, self.settings.limits.render_attempts + 1):
                    try:
                        rendered = self.renderer(content, category, path, output_format=output_format,
                                                 platform=platform,
                                                 viewport=(request.visual_parameters.width, request.visual_parameters.height),
                                                 marker=False, language=request.language,
                                                 theme=request.visual_parameters.theme,
                                                 surface=request.visual_parameters.surface,
                                                 requested_alias=request.requested_alias,
                                                 registry=registry,
                                                 native_library_dir=self.settings.native_library_dir,
                                                 **(dict(request_version=2, device=request.visual_parameters.device.model_dump(),
                                                         capture_count=request.capture_count, mockup=request.mockup,
                                                         captured_at=request.captured_at, max_captures=self.settings.limits.max_captures,
                                                         profile_pictures=request.visual_parameters.profile_pictures, avatar_style=request.avatar_style,
                                                         image_generation=request.image_generation, product_image=request.product_image,
                                                         avatar_root=Path(self.settings.data_dir).absolute()/'.avatar-work', avatar_job_id=job_id,
                                                         avatar_chat_id=':'.join((request.identity_group or request.scenario_group or job_id, request.chat_title or request.platform))) if request.request_version == 2 else {}))
                        break
                    except AvatarCleanupPending as error:
                        state['avatar_cleanup'] = dict(status='pending', lease_id=error.lease_id)
                        state['status'] = 'cleanup_pending'
                        if error.result is None:
                            state['error'] = str(error)
                            state['generation_audit'] = dict(version=1, avatar_cleanup='pending', stages=['avatar','cleanup'])
                            return dict(state)
                        rendered = error.result
                        break
                    except Exception:
                        if render_attempt == self.settings.limits.render_attempts:
                            raise
                if request.request_version == 2:
                    if request.category == 'messaging':
                        manifest = rendered['capture_manifest']['manifest']
                        expected = message_manifest(content)
                        if manifest.get('message_count') != state['turn_plan']['bubble_count'] or manifest.get('messages') != expected:
                            raise ValueError('Phone capture manifest does not preserve the selected messages and source text')
                    if 'html' in request.output_formats and state.get('avatar_cleanup',{}).get('status')=='pending':
                        from .html_artifacts import clear_html_render
                        clear_html_render(root,artifact_id,request)
                        state['artifacts']=[]
                        return dict(state)
                    if 'html' in request.output_formats:
                        from .html_artifacts import attach_phone_html
                        try:
                            rendered=attach_phone_html(rendered,request,lambda destination:self.renderer(content,category,destination,output_format='html',platform=platform,request_version=2,device=request.visual_parameters.device.model_dump(),theme=request.visual_parameters.theme,language=request.language,captured_at=request.captured_at,requested_alias=request.requested_alias,profile_pictures=request.visual_parameters.profile_pictures,avatar_style=request.avatar_style,avatar_root=Path(self.settings.data_dir).absolute()/'.avatar-work',avatar_job_id=job_id,avatar_chat_id=':'.join((request.identity_group or request.scenario_group or job_id,request.chat_title or request.platform))))
                        except AvatarCleanupPending as error:
                            state['avatar_cleanup']=dict(status='pending',lease_id=error.lease_id)
                            state['status']='cleanup_pending'
                            state['error']=str(error)
                            state['artifacts']=[]
                            return dict(state)
                    state['generation_audit'] = dict(rendered.get('generation_audit', {}), content_review='passed')
                    state.setdefault('avatar_cleanup', dict(status='complete' if request.visual_parameters.profile_pictures or request.product_image else 'not_needed'))
                    state['artifacts'] = rendered['artifacts']
                    state['capture_manifest'] = rendered['capture_manifest']
                    validate_capture_set(dict(request=state['request'],artifact_id=artifact_id,
                                              artifacts=state['artifacts'],capture_manifest=state['capture_manifest']),
                                         root / f'{artifact_id}.capture-set')
                    break
                self._validate_render(rendered, path, output_format, category, platform,
                                      request.visual_parameters.surface, request.requested_alias,
                                      dict(width=request.visual_parameters.width, height=request.visual_parameters.height), request.visual_parameters.device)
                state['artifacts'].append(rendered)
            if self._score(state)['passed']:
                if state.get('avatar_cleanup', {}).get('status') == 'pending':
                    state['status'] = 'cleanup_pending'
                elif require_human_review or request.request_version == 2 or 'html' in request.output_formats:
                    state['status'] = 'pending_human_review'
                else:
                    published = []
                    try:
                        for item in state['artifacts']:
                            target = Path(self.settings.accepted_dir) / category / f"{job_id}_{artifact_id}.{item['format']}"
                            existed = target.exists()
                            published.append((self._publish(item, category, job_id, artifact_id), existed))
                    except Exception:
                        for item, existed in published:
                            if not existed:
                                Path(item['path']).unlink(missing_ok=True)
                        raise
                    state['artifacts'] = [item for item, _ in published]
                    state['status'] = 'approved'
            else:
                state['status'] = 'quarantined'
            return dict(state)

        def quarantine(current):
            state['status'] = 'quarantined'
            if state.get('identity'):
                self._score(state)
            return dict(state)

        graph = StateGraph(ArtifactState)
        for name, node in [('scenario', scenario), ('identity', identity), ('persona', persona),
                           ('turn_plan', turn_plan), ('generate', generate),
                           ('evaluate', evaluate), ('render', render), ('quarantine', quarantine)]:
            graph.add_node(name, node)
        graph.add_edge(START, 'scenario')
        graph.add_edge('scenario', 'identity')
        graph.add_edge('identity', 'persona')
        graph.add_edge('persona', 'turn_plan')
        graph.add_edge('turn_plan', 'generate')
        graph.add_conditional_edges('generate', after_generate)
        graph.add_conditional_edges('evaluate', route)
        graph.add_edge('render', END)
        graph.add_edge('quarantine', END)
        try:
            graph.compile().invoke(dict(state), {'recursion_limit': max(25, self.settings.limits.attempts * 3 + 7)})
        except Exception as error:
            state['status'] = 'cleanup_pending' if state.get('avatar_cleanup', {}).get('status') == 'pending' else 'quarantined'
            state['error'] = str(error)
            if 'html' in request.output_formats and (root/('.'+artifact_id+'.html-render.json')).is_file():
                from .html_artifacts import clear_html_render
                clear_html_render(root,artifact_id,request)
                state['artifacts']=[]
                state.pop('capture_manifest',None)
        root = self._output_root(job_id)
        root.mkdir(parents=True, exist_ok=True)
        ground_truth = root / f'{artifact_id}.json'
        result = dict(job_id=job_id, artifact_id=artifact_id, status=state['status'],
                      request=state['request'], scenario=state.get('scenario'), identity=state.get('identity'),
                      identities=state.get('identities', []),
                      personas=state.get('personas', {}), persona_selection=state.get('persona_selection', {}),
                      turn_plan=state.get('turn_plan', {}),
                      batch_quantity=batch_quantity, story_index=story_index or artifact_index,
                      revision_of=revision_of, revision_feedback=revision_feedback,
                      content=state.get('content'), evaluation=state.get('evaluation'),
                      semantic_sampled=state['semantic_sampled'],
                      findings=state['findings'], attempts=state['attempt'], artifacts=state['artifacts'],
                      corrections=state['corrections'],
                      qa=state.get('qa'),
                      calls=state['calls'], error=state.get('error'), synthetic=True,
                      created_at=datetime.now(timezone.utc).isoformat())
        if 'activity_plan' in state:
            result['activity_plan']=state['activity_plan']
        if package_id:
            result['package_id']=package_id
        if authorization is not None:
            result['message_confirmation'] = dict(confirmation_id=authorization['confirmation_id'],
                                                   fingerprint=authorization['fingerprint'], selected_count=message_count_override,
                                                   selection_index=authorization_index, status='confirmed')
        kind = record_type(request)
        if kind:
            result['record_format'] = dict(kind=kind, source_urls=list(REFERENCE_SOURCES[request.category]),
                                           source_use='structure_only')
        if title_override is not None:
            result['revision_title']=title_override
        result['presentation_policy_version']=2
        result['presentation_policy']=dict(version=2,explicit_mailbox_roles=sorted(request.email_addresses),external_io=False)
        if policy_migration:
            result['policy_migration']=policy_migration
        if time_context:
            result['time_presentation']=time_context
            result['time_presentation_sources']=dict(locale='request.faker.locale',time_zone='request.time_zone' if request.time_zone else 'UTC default',captured_at='preserved revision context' if time_context_override else 'request.captured_at' if request.captured_at else 'Yahoo Answers historical default' if request.category=='forum' and request.platform=='yahoo_answers' else 'persisted generation-start instant')
        result['address_policy']=dict(version=2,display_only=True,domain_uniqueness='not_verified_offline',external_io=False)
        if (state.get('content') or {}).get('web_address'):
            result['web_address']=state['content']['web_address']
        result['ground_truth_path'] = str(ground_truth.resolve())
        if 'html' in request.output_formats and request.request_version!=2:
            result['html_set_version']=1
        if state.get('capture_manifest'):
            result['capture_manifest'] = state['capture_manifest']
        for key in ('generation_audit', 'avatar_cleanup'):
            if key in state:
                result[key] = state[key]
        self._record(result)
        self._write_json(ground_truth, result)
        if 'html' in request.output_formats:(root/('.'+artifact_id+'.html-render.json')).unlink(missing_ok=True)
        return result

    def _record(self, result):
        store = Store(self._database_path())
        try:
            run = store.create_run(public_data(result['request']), public_data(self.settings.model_dump()))
            run_id = run['id']
            if 'html' in result['request'].get('output_formats',[]):
                store.update_run(run_id,html_review_manifest=(result.get('capture_manifest') or {}).get('sha256'))
            store.update_run(run_id, status=result['status'], job_id=result['job_id'],
                             artifact_id=result['artifact_id'], spent=sum(item['charged_tokens'] for item in result['calls']),
                             **{key: public_data(result[key]) for key in ('generation_audit','avatar_cleanup','activity_plan') if key in result})
            if result['identity']:
                store.save_record('identities', run_id, result['identity'])
                for person in result.get('identities', [])[1:]:
                    store.save_record('identities', run_id, person)
            for profile in result.get('personas', {}).values():
                store.save_record('personas', run_id,
                                  dict(profile, artifact_id=result['artifact_id'],
                                       selection=result.get('persona_selection', {}), synthetic=True))
            if result['scenario']:
                store.save_record('scenarios', run_id,
                                  dict(result['scenario'], scenario_group=result['request']['scenario_group'],
                                       scenario_part=result['request']['scenario_part'], job_id=result['job_id']))
            if result['qa']:
                store.save_record('evaluations', run_id, dict(semantic=result['evaluation'], qa=result['qa']))
            for item in result['artifacts']:
                store.save_record('artifacts', run_id, item)
                store.save_record('templates', run_id,
                                  dict(template_id=item.get('template_id'), version=item.get('template_version'),
                                       platform=item.get('platform', result['request']['platform']),
                                       surface=result['request']['visual_parameters']['surface'],
                                       requested_alias=result['request']['requested_alias'],
                                       viewport={key: result['request']['visual_parameters'][key] for key in ('width', 'height')}))
            for call in result['calls']:
                store.save_record('token_usage', run_id, call)
            for correction in result['corrections']:
                store.save_record('corrections', run_id, correction)
            store.save_record('ground_truth', run_id,
                              dict(path=result['ground_truth_path'], artifact_id=result['artifact_id'], synthetic=True))
            result['run_id'] = run_id
        finally:
            store.close()

    def preflight_batch(self, request, seed=0):
        raw=request.model_dump() if isinstance(request,Request) else request
        if 'html' in raw.get('output_formats',[]):
            from .html_workflow import HtmlWorkflow
            return HtmlWorkflow(self.settings,backend=self.backend).preflight_batch(request,seed)
        request = parse_category_request(request.model_dump() if isinstance(request, Request) else request)
        self.settings.check_request(request)
        if request.category != 'messaging':
            return None
        job_id = request.job_id or 'JOB_' + uuid.uuid4().hex[:12].upper()
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', job_id):
            raise ValueError('Job ID must be a safe local identifier')
        root = self._output_root(job_id)
        if all((root / f'ART_{index:06d}.json').is_file() for index in range(1, request.quantity + 1)):
            return None
        request = self._prepare_count_request(request)
        self._count_constraints(request)
        validate_requested_presentation(request)
        validate_prompt_time(request)
        validate_prompt_language(request)
        counts = [select_message_count(request, index, seed, job_id, one_sided=is_one_sided(request))
                  for index in range(1, request.quantity + 1)]
        if any(count > 20 for count in counts):
            return self._pending_count(request, counts, seed, job_id, dict(mode='batch'))
        return None

    def run_batch(self, request, seed=0, require_human_review=False, confirmation_id=None):
        raw=request.model_dump() if isinstance(request,Request) else request
        if 'html' in raw.get('output_formats',[]):
            from .html_workflow import HtmlWorkflow
            html=HtmlWorkflow(self.settings,backend=self.backend)
            if not raw.get('job_id') or not all((self._output_root(raw['job_id'])/f'ART_{index:06d}.json').exists() for index in range(1,raw.get('quantity',1)+1)) or html.owns(raw['job_id'],'ART_000001'):
                return html.run_batch(request,seed=seed,confirmation_id=confirmation_id)
        return self._run_batch_legacy(request,seed,require_human_review,confirmation_id)

    def _run_batch_legacy(self, request, seed=0, require_human_review=False, confirmation_id=None):
        request = parse_category_request(request.model_dump() if isinstance(request, Request) else request)
        self.settings.check_request(request)
        record = self._count_record('get', confirmation_id) if confirmation_id else None
        job_id = request.job_id or (record['job_id'] if record else 'JOB_' + uuid.uuid4().hex[:12].upper())
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', job_id):
            raise ValueError('Job ID must be a safe local identifier')
        if record:
            request = self._prepare_count_request(request)
            if request.category != 'messaging' or record['status'] != 'confirmed' or record['execution']['mode'] != 'batch' or record['request'] != self._count_request(request, job_id) or len(record['selected_counts']) != request.quantity or record['seed'] != seed:
                raise ValueError('Confirmation does not match the normalized batch request and selected counts')
        counts = None
        root = self._output_root(job_id)
        cached = all((root / f'ART_{index:06d}.json').is_file() for index in range(1, request.quantity + 1))
        if request.category == 'messaging' and not cached:
            request = self._prepare_count_request(request)
            self._count_constraints(request)
            validate_requested_presentation(request)
            validate_prompt_time(request)
            validate_prompt_language(request)
            counts = [select_message_count(request, index, seed, job_id, one_sided=is_one_sided(request),
                                           selected_count=record['selected_counts'][index - 1] if record else None)
                      for index in range(1, request.quantity + 1)]
            if record:
                require_human_review = True
            elif any(count > 20 for count in counts):
                pending = self._pending_count(request, counts, seed, job_id, dict(mode='batch'))
                if pending['status'] != 'confirmed':
                    return [pending]
                confirmation_id = pending['confirmation_id']
                require_human_review = True
        package=None
        if request.package_connected:
            require_human_review=True
            store=Store(self._database_path())
            try:
                package=store.create_package('artifact_job',job_id,public_data(request.model_copy(update={'job_id':job_id}).model_dump()),
                    [dict(artifact_id=f'ART_{index:06d}',index=index) for index in range(1,request.quantity+1)],root)
            finally:
                store.close()
        if package and (package.get('decision') or package.get('history') or package['status']=='blocked'):
            from .package_review import PackageReview
            review=PackageReview(self.settings)
            try:
                status=review.status(package['package_id'])
                if status['validation_errors'] and package['status']!='blocked':
                    raise ValueError('; '.join(status['validation_errors']))
                return [dict(review._read_member(package,slot)[0],package=status) for slot in package['slots']]
            finally:
                review.close()
        individual = request.model_copy(update={'quantity': 1, 'job_id': job_id, 'package_connected': None if request.package_connected else request.package_connected})
        shared_series = request.category in {'messaging','webpage','forum','social_media','video_platform','blog'} and request.quantity > 1 and (
            request.reuse_identities or bool(re.search(
                r'\b(?:correlat\w*|connected|continuing|same (?:group|people|participants|conversation))\b',
                ' '.join((request.prompt, request.scenario)), re.I)))
        shared_series=bool(request.package_connected) or shared_series
        results = []
        for index in range(1, request.quantity + 1):
            if shared_series and results and results[-1]['status'] not in {'approved', 'pending_human_review'}:
                break
            scenario = results[0]['scenario'] if results and results[0]['scenario'] and (request.package_connected or not request.scenario_group) else None
            spent = sum(call['charged_tokens'] for result in results for call in result['calls'])
            current_request = individual.model_copy(update={'scenario_part': request.scenario_part + index - 1}) if request.scenario_part and not request.package_connected else individual
            history = [item['content'] for item in results] if shared_series else []
            results.append(self._run(current_request, artifact_index=index, seed=seed,
                                    scenario_override=scenario, budget_spent=spent,
                                    require_human_review=require_human_review,
                                    shared_identities=shared_series, series_history=history,
                                    batch_quantity=request.quantity,
                                    message_count_override=counts[index - 1] if counts else None,
                                    confirmation_id=confirmation_id,package_id=package['package_id'] if package else None))
            if package and (package['status']!='pending_human_review' or len(results)==request.quantity):
                store=Store(self._database_path())
                try:
                    package=store.update_package_members(package['package_id'],[artifact_member(item,job_id,root,package['package_id']) for item in results])
                finally:
                    store.close()
        if package:
            from .package_review import package_preview
            preview=package_preview(package)
            for item in results:
                item['package']=preview
        return results

    def revise_artifact(self, job_id, artifact_id, feedback, speaker_styles=None, voice_guidance=None,
                        speaker_profiles=None, identity_handles=None, title=None, activity_level=None, activity_counts=None,
                        generated_profile_picture=False):
        from .html_workflow import HtmlWorkflow
        html=HtmlWorkflow(self.settings,backend=self.backend)
        if html.owns(job_id,artifact_id):
            if generated_profile_picture or any(value is not None for value in (speaker_styles,voice_guidance,speaker_profiles,identity_handles,activity_level,activity_counts)):raise ValueError('HTML revision supports feedback and title only')
            return html.revise_artifact(job_id,artifact_id,feedback,title=title)
        if not feedback.strip():
            raise ValueError('Revision feedback is required')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', job_id) or not re.fullmatch(r'ART_[0-9]{6}', artifact_id):
            raise ValueError('Invalid job or artifact ID')
        root = self._output_root(job_id)
        original_path = root / f'{artifact_id}.json'
        if original_path.is_symlink() or not original_path.is_file():
            raise ValueError('Original artifact record is missing or unsafe')
        original = json.loads(original_path.read_text(encoding='utf-8'))
        if original.get('job_id') != job_id or original.get('artifact_id') != artifact_id:
            raise ValueError('Original artifact record does not match the requested ID')
        from .html_artifacts import validate_review_binding
        validate_review_binding(self,original,require_reviewable=False)
        try:
            request_data,policy_migration=migrate_revision_request(original,title)
            feedback_request=parse_category_request(dict(request_data,prompt=feedback))
            validate_requested_presentation(feedback_request)
            from .intent_agent import explicit_web_address_inputs
            explicit_address=explicit_web_address_inputs(feedback,webpage_scope=request_data.get('category') in {'webpage','forum'})
            if any(request_data.get(key)!=value for key,value in explicit_address.items()):
                raise ValueError('Revision browser address conflicts with the inherited request; supply a compatible structured revision')
            validate_prompt_time(feedback_request)
            if feedback_request.category=='email' and any(feedback_request.email_addresses.get(role)!=value for role,value in explicit_email_addresses(feedback).items()):
                raise ValueError('Revision mailbox conflicts with the inherited request')
        except ValueError as error:
            record_policy_conflict(self.settings.data_dir,original['request'],error,'artifact_revision',artifact_id)
            raise
        request_data=revise_activity_request(request_data,feedback,activity_level,activity_counts)
        if generated_profile_picture:
            if request_data.get('request_version')!=2 or request_data.get('visual_parameters',{}).get('surface')!='mobile' or 'png' not in request_data.get('output_formats',[]) or 'html' in request_data.get('output_formats',[]):
                raise ValueError('Generated profile picture revisions require a version-2 mobile PNG artifact')
            request_data['visual_parameters']=dict(request_data['visual_parameters'],profile_pictures=True)
            request_data['image_generation']=True
        request_data['job_id']=job_id
        if identity_handles is not None:
            request_data['identity_handles']=dict(identity_handles)
        if title is not None:
            if not isinstance(title,str) or not title.strip():
                raise ValueError('Revision title must be nonempty text')
            title=title.strip()
            if title!=(original.get('content') or {}).get('title'):
                request_data.pop('page_path',None)
        selected_count = None
        if request_data.get('category') == 'messaging':
            request_data['job_id'] = job_id
            selected_count = (original.get('turn_plan') or {}).get('bubble_count')
            if request_data.get('message_count') is None and original.get('content', {}).get('messages'):
                count = len(original['content']['messages'])
                request_data['message_count'] = {'minimum': count, 'maximum': count}
                selected_count = count
            count_edit = explicit_message_count(feedback, participants=request_data.get('participants'),
                                                one_sided=is_one_sided(parse_category_request(request_data)), revision=True)
            if count_edit is not None:
                request_data['message_count'] = count_edit
                selected_count = None
        changed_voice = speaker_styles is not None or voice_guidance is not None or speaker_profiles is not None
        if speaker_styles is not None:
            request_data['speaker_styles'] = dict(request_data.get('speaker_styles', {}), **speaker_styles)
        if voice_guidance is not None:
            request_data['voice_guidance'] = voice_guidance
        if speaker_profiles is not None:
            merged = dict(request_data.get('speaker_profiles', {}))
            for role, values in speaker_profiles.items():
                merged[role] = dict(merged.get(role, {}), **values)
            request_data['speaker_profiles'] = merged
        saved_time=original.get('time_presentation') or (original.get('content') or {}).get('time_presentation')
        if saved_time is None:
            saved_time=make_time_context(time_locale(request_data.get('language','en'),request_data.get('faker',{}).get('locale','en_US')),request_data.get('time_zone') or 'UTC',request_data.get('captured_at') or original.get('created_at') or datetime.now(timezone.utc).isoformat())
        request = parse_category_request(request_data)
        seed = (original.get('activity_plan') or {}).get('selection', {}).get('seed', original.get('persona_selection', {}).get('seed', 0))
        persona_revision = None
        if changed_voice and original.get('personas'):
            persona_revision = dict(profiles=original['personas'], all=voice_guidance is not None,
                                    target_roles=sorted(set(speaker_styles or {}) | set(speaker_profiles or {})))
        index = max((int(path.stem[4:]) for path in root.glob('ART_*.json')
                     if re.fullmatch(r'ART_[0-9]{6}', path.stem)), default=0) + 1
        story_index = original.get('story_index', int(artifact_id[4:]))
        history_by_story = {}
        for path in sorted(root.glob('ART_*.json')):
            if path.is_symlink():
                raise ValueError('Artifact history cannot contain symlinks')
            record = json.loads(path.read_text(encoding='utf-8'))
            if record.get('story_index', int(record['artifact_id'][4:])) < story_index and record.get('content'):
                history_by_story[record.get('story_index', int(record['artifact_id'][4:]))] = record['content']
        history = [history_by_story[key] for key in sorted(history_by_story)]
        binding=None
        package_id=original.get('package_id')
        if package_id:
            from .package_review import PackageReview
            with PackageReview(self.settings) as review:
                binding=review.revision_binding(package_id,artifact_id=artifact_id)
        result=self._run(request, artifact_index=index,
                        seed=seed,
                        scenario_override=original['scenario'],
                        require_human_review=True,
                        shared_identities=True,
                        series_history=history,
                        batch_quantity=original.get('batch_quantity', 1),
                        identity_override=original['identities'],
                        persona_override=None if changed_voice else original.get('personas') or None,
                        persona_selection_override=None if changed_voice else original.get('persona_selection'),
                        persona_revision=persona_revision,
                        story_index=story_index, revision_of=artifact_id,
                        revision_feedback=feedback, revision_source=original.get('content'),
                        message_count_override=selected_count,title_override=title,time_context_override=saved_time,policy_migration=policy_migration,package_id=package_id,package_revision=binding)
        if binding and result['status']=='pending_human_review':
            with PackageReview(self.settings) as review:
                from .package_review import package_preview
                result['package']=package_preview(review.replace_member(binding,result))
        return result

    def decide_artifact(self, job_id, artifact_id, decision, feedback=''):
        from .html_workflow import HtmlWorkflow
        html=HtmlWorkflow(self.settings,backend=self.backend)
        if html.owns(job_id,artifact_id):return html.decide_artifact(job_id,artifact_id,decision,feedback)
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', job_id) or not re.fullmatch(r'ART_[0-9]{6}', artifact_id):
            raise ValueError('Invalid job or artifact ID')
        if decision not in {'accept', 'reject'}:
            raise ValueError('Decision must be accept or reject')
        root = self._output_root(job_id)
        path = root / f'{artifact_id}.json'
        if path.is_symlink() or not path.is_file():
            raise ValueError('Artifact record is missing or unsafe')
        result = json.loads(path.read_text(encoding='utf-8'))
        if result.get('job_id') != job_id or result.get('artifact_id') != artifact_id:
            raise ValueError('Artifact record does not match the requested ID')
        if (root/('.'+artifact_id+'.html-decision.json')).exists():
            from .html_review import recover
            with version_lock(root,artifact_id):recover(self,root,artifact_id)
            result=json.loads(path.read_text())
        if (root/('.'+artifact_id+'.decision.json')).exists():
            with version_lock(root,artifact_id):recover_decision(self,root,artifact_id)
            result=json.loads(path.read_text())
        from .html_artifacts import validate_review_binding
        validate_review_binding(self,result)
        store=Store(self._database_path())
        try:
            package_id=result.get('package_id') or store.member_package(job_id=job_id,artifact_id=artifact_id)
        finally:
            store.close()
        if package_id:
            if decision=='accept':
                raise ValueError('This member requires accept-package with its reviewed package fingerprint')
            from .package_review import PackageReview
            with PackageReview(self.settings) as review:
                return review.reject_member(package_id,artifact_id=artifact_id,feedback=feedback)
        if result.get('request', {}).get('request_version') == 2:
            return decide_phone(self, job_id, artifact_id, decision, feedback)
        if 'html' in result['request'].get('output_formats',[]):
            from .html_review import decide_html
            return decide_html(self,job_id,artifact_id,decision,feedback)
        desired = 'accepted' if decision == 'accept' else 'rejected'
        if result.get('status') == desired:
            if desired == 'accepted':
                request = parse_category_request(result['request'])
                category, platform = render_route(request)
                for artifact in result['artifacts']:
                    expected = Path(self.settings.accepted_dir) / category / f"{job_id}_{artifact_id}.{artifact['format']}"
                    self._validate_render(artifact, expected, artifact['format'], category, platform,
                                          request.visual_parameters.surface, request.requested_alias,
                                          dict(width=request.visual_parameters.width, height=request.visual_parameters.height), request.visual_parameters.device, legacy=request.presentation_policy_version!=2 or not (result.get('content') or {}).get('time_presentation'))
            if result.get('run_id') and result.get('decision'):
                store = Store(self._database_path())
                try:
                    store.update_run(result['run_id'], status=desired,
                                     decision=public_data(result['decision']),
                                     artifacts=public_data(result['artifacts']))
                finally:
                    store.close()
            if desired == 'accepted':
                before = result.get('output_path')
                self._publish_record_output(result)
                if result.get('output_path') != before:
                    self._write_json(path, result)
            return result
        if result.get('status') != 'pending_human_review':
            raise ValueError('Only a pending artifact can receive a human decision')
        request = parse_category_request(result['request'])
        category, platform = render_route(request)
        for artifact in result['artifacts']:
            expected = root / f"{artifact_id}.{artifact['format']}"
            self._validate_render(artifact, expected, artifact['format'], category, platform,
                                  request.visual_parameters.surface, request.requested_alias,
                                  dict(width=request.visual_parameters.width, height=request.visual_parameters.height), request.visual_parameters.device, legacy=request.presentation_policy_version!=2 or not (result.get('content') or {}).get('time_presentation'))
        hashes = {item['format']: item['sha256'] for item in result['artifacts']}
        if decision == 'accept':
            published = []
            try:
                for item in result['artifacts']:
                    target = Path(self.settings.accepted_dir) / category / f"{job_id}_{artifact_id}.{item['format']}"
                    existed = target.exists()
                    published.append((self._publish(item, category, job_id, artifact_id), existed))
            except Exception:
                for item, existed in published:
                    if not existed:
                        Path(item['path']).unlink(missing_ok=True)
                raise
            result['artifacts'] = [item for item, _ in published]
        result['status'] = desired
        result['decision'] = dict(action=decision, feedback=feedback,
                                  hashes=hashes, decided_at=datetime.now(timezone.utc).isoformat())
        self._write_json(path, result)
        if result.get('run_id'):
            store = Store(self._database_path())
            try:
                store.update_run(result['run_id'], status=desired,
                                 decision=public_data(result['decision']),
                                 artifacts=public_data(result['artifacts']))
            finally:
                store.close()
        if desired == 'accepted':
            self._publish_record_output(result)
            self._write_json(path, result)
        return result
