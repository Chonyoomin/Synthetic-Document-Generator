import re


def ai_chatbot_intent(text):
    text=re.sub(r'`[^`]*`|"[^"]*"|“[^”]*”|(?<!\w)\x27[^\x27]*\x27(?!\w)',' ',text.lower())
    text=text.replace("don’t",'do not').replace("don't",'do not')
    subject=r'(?:ai[ -]chatbot|ai[ -]assistant|artificial intelligence (?:chatbot|assistant))'
    conversation=r'(?:conversation|chat|exchange|dialogue|screenshot|thread)'
    for clause in re.split(r'[.;!?]',text):
        if re.search(r'\b(?:not|never|avoid)\b',clause):
            continue
        match=re.search(subject+r'(?:\s+[a-z-]+){0,3}\s+'+conversation,clause) or re.search(conversation+r'\s+(?:with|between)\s+(?:a |an |the )?'+subject,clause)
        if match and not re.search(r'\b(?:about|discussing|describing|mentions?|containing)\b',clause[:match.start()]):
            return True
    return False


def default_ai_chatbot_request(value):
    if not isinstance(value,dict) or value.get('category')!='messaging' or 'ai_chatbot' not in (value.get('platform'),value.get('artifact_type')):
        return value
    value=dict(value)
    visual=value.get('visual_parameters') or {}
    visual=visual.model_dump(exclude_unset=True) if not isinstance(visual,dict) else dict(visual)
    visual.setdefault('surface','desktop_app')
    value['visual_parameters']=visual
    value.setdefault('output_formats',['png'])
    return value


def ai_roles(request,identities):
    if len(identities)!=2 or len({person['identity_id'] for person in identities})!=2:
        raise ValueError('AI conversation requires exactly two distinct identity IDs')
    return [dict(identity_id=identities[0]['identity_id'],role='user',display_name='You'),
            dict(identity_id=identities[1]['identity_id'],role='assistant',
                 display_name=request.assistant_persona.display_name,voice_guidance=request.assistant_persona.voice_guidance)]


def ai_turn_plan(request,identities,target,story_index):
    roles=ai_roles(request,identities)
    return dict(bubble_count=target,story_index=story_index,required_bursts=[],conversation_roles=roles,
                turns=[dict(identity_id=roles[index%2]['identity_id'],role=roles[index%2]['role'],bubble_count=1,
                            bubble_word_targets=[max(1,request.target_words//target+(index<request.target_words%target))]) for index in range(target)])


def ai_conversation_findings(content,plan):
    findings=[]
    expected=[turn['identity_id'] for turn in plan['turns']]
    actual=[message.sender for message in content.messages]
    if len(actual)!=plan['bubble_count']:
        findings.append(dict(criterion='message_count',evidence='AI conversation count differs from the selected plan',fix=f"Return exactly {plan['bubble_count']} visible messages"))
    if actual!=expected:
        findings.append(dict(criterion='conversation_roles',evidence='AI conversation does not follow exact user-first alternating identity IDs',fix='Use the saved turn_plan identity_id for every message; never substitute names, labels or additional speakers'))
    labels={role['identity_id']:role['display_name'] for role in plan['conversation_roles']}
    if content.display_names and (len(content.display_names)!=2 or {item.identity_id:item.name for item in content.display_names}!=labels):
        findings.append(dict(criterion='conversation_labels',evidence='AI conversation display labels conflict with the saved roles',fix='Use You and the assistant persona display name for the two planned identity IDs, or omit display_names'))
    return findings


def ai_model_identities(request,identities):
    if request.category!='messaging' or request.platform!='ai_chatbot':
        return identities
    roles=ai_roles(request,identities)
    return [dict(person,conversation_role=role['role'],name=role['display_name'] if role['role']=='assistant' else person['name'])
            for person,role in zip(identities,roles)]
