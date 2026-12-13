import re

from .chat_presentation import chat_presentation
from .output_language import display_name_map, translation_map

from .online_handles import explicit_handle, identity_aliases
from .time_presentation import validate_timestamp


def activity_guidance():
    return (' Meet every activity_plan.targets value exactly. inbox_rows counts adjacent email.inbox rows, excluding the selected email; adjacent_conversations counts Content.conversations rows, excluding the active conversation; thread_entries counts all Content.messages including the replies subset. Never add messages to a selected messaging conversation to fill its sidebar. '
            'For conversations return {conversation_id,name,preview,timestamp,unread}; use unique invented display names and previews, stable unique IDs, recent ISO timestamps in descending order, varied unread counts, and no selected conversation duplicate: match against the actual participant/channel header, and on AI chatbot routes also the active Content.title and assistant persona display name. An ordinary chat topic is not its selected sidebar name. Neighboring people are not active participants. '
            'Email adjacent sender/subject/summary combinations must be distinct, summaries and subjects must vary, and a mailbox address must always identify the same name. Do not repeat the selected email in inbox. Selected email is read; unread_count equals the number of unread adjacent rows. Keep inbox newest first with varied times before capture. Selected summary must accurately summarize its body. '
            'Threads use several supplied identities (up to three unless explicit participant bounds restrict them), canonical handles, distinct substantive wording, unique message_id values, varied chronological ISO timestamps at or after post publication and no later than capture. Each parent_id names an earlier entry; exactly the replies target has a parent. All others are roots. Live chat has no threaded replies. Keep engagement varied and nonnegative; social.comments equals the complete thread length. Never satisfy variety by changing only serial numbers or repeating filler. '
            'Keep Q&A root credentials/levels and best-answer IDs aligned with the full root set; historical Yahoo Answers dates remain in the permitted period. Preserve requested body, explicit counts, supplied identity facts and the same plan through repairs. Reviewer must check every target, sender/subject/body relevance, meaningful wording variety, hierarchy, dates, engagement and selected-item coherence; report failures rather than approving incomplete activity.')


def selected_conversation_labels(content,request,identities):
    translated=display_name_map(content)
    names={person['identity_id']:translated.get(person['identity_id'],person['name']) for person in identities}
    if request.platform=='ai_chatbot':
        names={person['identity_id']:('You' if index==0 else request.assistant_persona.display_name) for index,person in enumerate(identities)}
        content=dict(content,display_names=[dict(identity_id=key,name=value) for key,value in names.items()])
    people=[dict(person,name=names.get(person['identity_id'],person['name'])) for person in identities]
    aliases=identity_aliases(identities,request.platform,content.get('display_names'))
    replacements=[(person['identity_id'],display['name']) for person,display in zip(identities,people)]
    replacements.extend((person['name'],display['name']) for person,display in zip(identities,people) if person['name']!=display['name'])
    def display(value):
        for original,replacement in replacements:
            value=value.replace(original,replacement)
        return value
    messages=[dict(row,sender=aliases[row['sender']]['identity_id'] if row['sender'] in aliases else row['sender']) for row in content.get('messages',[])]
    fields=[dict(row,label=row['label'][:-3].replace('_',' ') if row['label'].lower().endswith('_id') and row['value'].strip() in names else row['label'],value=display(row['value'])) for row in content.get('fields',[])]
    contacts=[person['name'] for person in people[1:]]
    title=request.chat_title or (translation_map(content).get('Group chat','Group chat') if len(contacts)>1 else contacts[0] if contacts else '')
    payload=dict(content,messages=messages,fields=fields,identities=people,identity=people[0] if people else {},chat_title=title)
    labels={chat_presentation(payload,request.platform,language=request.language)['header']}
    if request.platform=='ai_chatbot':
        labels.update((display(content['title']),request.assistant_persona.display_name))
    return {' '.join(value.strip().lstrip('#').split()).casefold() for value in labels if value}


def activity_findings(content,request,plan,identities):
    data=content.model_dump() if hasattr(content,'model_dump') else content
    if data.get('conversations') and (not plan or 'adjacent_conversations' not in plan['targets']):
        return [dict(criterion='activity_content',evidence='Adjacent conversations are supported only for messaging activity',fix='Remove unrelated conversation rows')]
    if not plan:
        return []
    targets=plan['targets']
    findings=[]
    zone=(data.get('time_presentation') or {}).get('time_zone') or request.time_zone or 'UTC'
    capture=(data.get('time_presentation') or {}).get('captured_at') or request.captured_at
    def fail(evidence):
        findings.append(dict(criterion='activity_content',evidence=evidence,fix='Meet the saved activity targets with complete, varied, coherent invented entries; preserve selected content and counts'))
    def unique(values,label,serial_filler=True):
        normalized=[' '.join(re.findall(r'[^\W\d_]+',value.casefold())) if serial_filler else ' '.join(value.casefold().split()) for value in values]
        if len(set(normalized))!=len(normalized):
            fail(label+' contains duplicate or serial-only filler')
    def times(values,label,descending=False,publication=None):
        try:
            parsed=[validate_timestamp(value,zone) for value in values]
            if parsed!=sorted(parsed,reverse=descending):fail(label+' is not chronological')
            if len(parsed)>1 and len(set(parsed))<2:fail(label+' needs varied timestamps')
            if publication and any(value<validate_timestamp(publication,zone) for value in parsed):fail(label+' precedes its parent publication')
            if capture and any(value>validate_timestamp(capture,zone) for value in parsed):fail(label+' occurs after capture')
        except (ValueError,TypeError):
            fail(label+' has missing or invalid timestamps')
    if 'inbox_rows' in targets:
        email=data.get('email')
        if not email:
            fail('Missing email envelope and inbox')
            return findings
        rows=email['inbox']
        if len(rows)!=targets['inbox_rows']:fail(f"Expected {targets['inbox_rows']} adjacent inbox rows; found {len(rows)}")
        unique(['|'.join((row['sender']['address'],row['subject'],row['summary'])) for row in rows],'Inbox combinations',serial_filler=False)
        if len(rows)>=3 and len({row['subject'].strip().casefold() for row in rows})<2:fail('Inbox subjects lack variation')
        unique([row['summary'] for row in rows],'Inbox summaries')
        selected=(email['sender']['address'].casefold(),data['title'].strip().casefold())
        if any((row['sender']['address'].casefold(),row['subject'].strip().casefold())==selected for row in rows):fail('Inbox duplicates the selected email')
        if email['unread_count']!=sum(row['unread'] for row in rows):fail('Unread count disagrees with the read selected email and adjacent inbox')
        names={}
        for party in [email['sender'],*email['to'],*email['cc'],*[row['sender'] for row in rows]]:
            key=party['address'].casefold()
            if key in names and names[key]!=party['name']:fail('Email address has conflicting sender or recipient names')
            names[key]=party['name']
        if len(rows)>=3 and len({row['sender']['address'] for row in rows})<3:fail('Inbox requires at least three distinct invented senders')
        times([row['sent_at'] for row in rows],'Inbox',descending=True)
    elif 'adjacent_conversations' in targets:
        rows=data.get('conversations') or []
        if len(rows)!=targets['adjacent_conversations']:fail(f"Expected {targets['adjacent_conversations']} adjacent conversations; found {len(rows)}")
        for key in ('conversation_id','name','preview'):unique([row[key] for row in rows],'Conversation '+key,serial_filler=key!='conversation_id')
        if len(rows)>=3 and len({row['unread'] for row in rows})<2:fail('Conversation unread counts lack variation')
        selected_names=selected_conversation_labels(data,request,identities)
        if any(' '.join(row['name'].strip().lstrip('#').split()).casefold() in selected_names for row in rows):fail('Adjacent conversation duplicates the selected conversation')
        times([row['timestamp'] for row in rows],'Adjacent conversations',descending=True)
    elif 'thread_entries' in targets:
        rows=data.get('messages',[])
        if len(rows)!=targets['thread_entries']:fail(f"Expected {targets['thread_entries']} thread entries; found {len(rows)}")
        replies=sum(bool(row.get('parent_id')) for row in rows)
        if replies!=targets.get('replies',0):fail(f"Expected {targets.get('replies',0)} replies; found {replies}")
        unique([row['text'] for row in rows],'Thread text')
        seen=set()
        for row in rows:
            key=row.get('message_id')
            if not key or key in seen:fail('Thread entry IDs must be nonempty and unique')
            if row.get('parent_id') and row['parent_id'] not in seen:fail('Reply must refer to an earlier thread entry')
            seen.add(key)
        aliases=identity_aliases(identities,request.platform,data.get('display_names'))
        authors=set()
        for row in rows:
            person=aliases.get(row['sender'])
            if not person:fail('Thread sender is not a supplied invented identity')
            else:
                authors.add(person['identity_id'])
                try:
                    if not row.get('handle') or explicit_handle(row['handle'],request.platform)!=person.get('handle'):fail('Thread handle differs from its saved identity')
                except ValueError:fail('Thread handle is invalid')
        required=min(3,len(rows),len(identities))
        if len(authors)<required:fail(f'Thread requires {required} distinct supplied authors')
        if len(rows)>=5 and len({row.get('likes',0) for row in rows})<2:fail('Thread engagement counts lack variation')
        meta=data.get('forum') or data.get('social') or data.get('webpage') or {}
        publication=meta.get('published_at') or meta.get('timestamp')
        times([row.get('timestamp','') for row in rows],'Thread',publication=publication)
        social=data.get('social')
        if social and social.get('comments')!=len(rows):fail('Visible comment total must equal the complete thread')
    return findings
