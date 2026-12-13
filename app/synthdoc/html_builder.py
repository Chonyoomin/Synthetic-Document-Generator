import json
import re
from typing import Annotated,Literal

from pydantic import Field,model_validator

from .contracts import Content,Contract,parse_category_request,validate_category_content
from .handles import validate_handle
from .presentation_policy import validate_visible_content


class HtmlRelatedStory(Contract):
    title: str = Field(min_length=1,max_length=180)
    section: str = Field(min_length=1,max_length=60)
    summary: str = Field(min_length=1,max_length=400)


class HtmlArticle(Contract):
    title: str = Field(min_length=1,max_length=240)
    deck: str = Field(min_length=1,max_length=600)
    section: str = Field(min_length=1,max_length=60)
    author: str = Field(min_length=1,max_length=120)
    author_role: str = Field(min_length=1,max_length=160)
    publisher: str = Field(min_length=1,max_length=120)
    published_at: str = Field(min_length=1,max_length=40)
    captured_at: str = Field(min_length=1,max_length=40)
    paragraphs: list[Annotated[str,Field(min_length=1,max_length=8000)]] = Field(min_length=2,max_length=30)
    subheading: str = Field(min_length=1,max_length=180)
    related: list[HtmlRelatedStory] = Field(min_length=1,max_length=8)


class HtmlPerson(Contract):
    identity_id: str = Field(pattern=r'^PERSON_[0-9]{6,}$')
    name: str = Field(min_length=1,max_length=120)
    handle: str = Field(min_length=1,max_length=40)

    @model_validator(mode='after')
    def canonical(self):
        self.handle=validate_handle(self.handle)
        return self


class HtmlDesign(Contract):
    profile: Literal['broadcast','network','world','journal','neutral']
    rationale: str = Field(min_length=1,max_length=1200)


class HtmlDraft(Contract):
    design: HtmlDesign
    article: HtmlArticle | None = None
    content: Content | None = None
    identities: list[HtmlPerson] = Field(default_factory=list,max_length=40)

    @model_validator(mode='after')
    def one_page(self):
        if (self.article is None)==(self.content is None):raise ValueError('HTML Builder requires exactly one structured article or platform content')
        return self


class HtmlDraftError(ValueError):
    pass


def validate_html_content(content):
    def strings(value):
        if isinstance(value,str):yield value
        elif isinstance(value,list):
            for child in value:yield from strings(child)
        elif isinstance(value,dict):
            for child in value.values():yield from strings(child)
    for value in strings(content):
        normalized=' '.join(value.split())
        if re.search(r'<\s*(?:/?[a-z][^>]*>|!|\?)|\b(?:https?://|javascript:|data:)|(?:@import|url)\s*\(',value,re.I):raise ValueError('HTML Builder accepts text, not markup or external resources')
        if re.search(r'\b(?:npr|fox news|bbc(?: news)?|(?:the )?washington post|alexandria ocasio.cortez)\b',normalized,re.I):raise ValueError('Reference publishers and known source people must remain internal')
    validate_visible_content(dict(content,presentation_policy_version=2))


def validate_draft(value,brief):
    draft=HtmlDraft.model_validate(value)
    if draft.design.profile!=brief['design_reference']:raise ValueError('HTML Builder changed the selected design reference')
    article_route=brief['category']=='webpage' and brief['platform']=='article'
    if article_route!=(draft.article is not None):raise ValueError('HTML Builder content must match the selected category and page type')
    visible=draft.article.model_dump() if draft.article else draft.content.model_dump()
    validate_html_content(dict(visible,identities=[person.model_dump() for person in draft.identities]))
    if draft.article:
        from .news_designs import news_design_html
        news_design_html(visible,draft.design.profile)
    else:
        request=parse_category_request(brief['request_snapshot'])
        if draft.content.refusal:raise ValueError('HTML Builder refused the requested content')
        people=[person.model_dump() for person in draft.identities]
        ids={person['identity_id'] for person in people}
        if not people:raise ValueError('Platform HTML requires invented display identities')
        for metadata in (draft.content.social,draft.content.forum):
            if metadata and metadata.author and metadata.author not in ids:raise ValueError('HTML author must resolve to an invented identity')
        if len(ids)!=len(people) or len({person['handle'] for person in people})!=len(people):raise ValueError('HTML identities must be unique')
        if any(message.sender not in ids for message in draft.content.messages):raise ValueError('HTML message sender must resolve to an invented identity')
        if request.category=='messaging' and not request.message_count.minimum<=len(draft.content.messages)<=request.message_count.maximum:raise ValueError('HTML conversation must preserve the requested message count')
        validate_category_content(request,draft.content,people)
    return draft


class HtmlBuilder:
    def __init__(self,settings,backend=None):
        self.settings=settings
        self.backend=backend
        self.audit={}

    def __call__(self,brief):
        backend=self.backend
        if backend is None:
            from .codex_backend import CodexBackend
            self.settings.require_codex_only()
            backend=CodexBackend()
        request=parse_category_request(brief['request_snapshot'])
        policy=self.settings.profiles[request.routing_profile].generator.normal
        spec=self.settings.models[policy.model]
        system=('Build a complete structured HTML page draft. Return HtmlDraft, never HTML, CSS, scripts, image requests or external resources. '
                'The supplied brief and normalized request are authoritative, including category, selected reference, counts, language, purpose and constraints. '
                'For webpage/article use article and null content. For every other route use its existing typed Content and null article; preserve email/forum/chat semantics. '
                'Use only newly invented people, organizations, publishers, story details and data, except telephone numbers. For invented contacts use plausible numbers with real North American area codes and non-555 exchanges; never claim they are verified. For an explicit public-contact directory use only numbers verified against the owning organization and attribute them accurately. Never attach a verified organization number to an invented contact. Never copy real articles, quotations or statistics. '
                'Use the generic design profile only; never include real publisher names, text, logos or URLs. Do not use known source politicians. '
                'Do not label visible content fictional, sample, synthetic, generated or a demonstration. Use readable in-world prose. '
                'Avoid formulaic AI phrasing, generic filler and em dashes in visible text. Preserve exact user quotations when revising. '
                'Set design.profile exactly to brief.design_reference and keep rationale internal. Use canonical ISO source times with a consistent capture instant. '
                'Platform messages must use supplied invented identities by stable PERSON_000001 style IDs; create unique invented names and handles. '
                'For email, preserve selected sender/recipients/body and invented public-style mailbox domains. For forum preserve typed platform metadata and reply hierarchy. '
                'Use version-2 presentation fields and public-style invented hosts. Do not include raw markup in text. Renderers control all layout and typography.')
        repair=brief.get('_html_repair')
        authoritative={key:value for key,value in brief.items() if key not in {'_html_repair','_html_context'}}
        payload_data={'html_brief':authoritative}
        if brief.get('_html_context'):
            payload_data['continuity']=brief['_html_context']
            system+=' Preserve the prior invented identities and site/author for connected members and revisions. Apply explicit revision feedback and title while retaining canonical times unless the user requests a change. Continue the story rather than duplicating a prior page.'
        if repair:
            payload_data['repair']=repair
            system+=' Repair the prior structured draft using every supplied evidence-based finding. Preserve the authoritative request and selected profile. Return a complete replacement draft, not a patch; explain the applied changes in design.rationale.'
        payload=json.dumps(payload_data,ensure_ascii=False)
        output_tokens=spec.output_tokens
        estimate=(len(system)+len(payload)+len(json.dumps(HtmlDraft.model_json_schema())))//3+output_tokens
        if len(payload)>self.settings.limits.context_chars or estimate>min(spec.context_tokens,self.settings.limits.token_budget):raise ValueError('HTML Builder exceeds the configured context or token budget')
        response=backend.invoke(spec,policy.effort,HtmlDraft,[{'role':'system','content':system},{'role':'user','content':payload}],output_tokens)
        self.audit=dict(backend=backend.name,model=spec.model,effort=policy.effort,schema='HtmlDraft',usage=response.usage or {})
        if response.error:
            if 'validation error' in response.error.lower() or 'parsing error' in response.error.lower():raise HtmlDraftError(response.error)
            raise ValueError(response.error)
        try:return validate_draft(response.data,brief).model_dump()
        except ValueError as error:raise HtmlDraftError(str(error)) from error
