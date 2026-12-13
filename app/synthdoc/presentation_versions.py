import copy
import hashlib
import json
import re
import uuid
from pathlib import Path

from .web_addresses import invented_email_v2, validate_email_v2, webpage_address_v2


def record_policy_conflict(data_dir, request, error, stage, source=None):
    root=Path(data_dir)/'policy_conflicts'
    if root.is_symlink():
        raise ValueError('Policy audit directory cannot be a symlink')
    root.mkdir(parents=True,exist_ok=True)
    values=request.model_dump() if hasattr(request,'model_dump') else request
    values=values if isinstance(values,dict) else {}
    record=dict(presentation_policy_version=2,stage=stage,error=str(error)[:1000],source=source,
                category=values.get('category'),job_id=values.get('job_id'),synthetic=True,external_io=False)
    path=root/(uuid.uuid4().hex+'.json')
    with path.open('x',encoding='utf-8') as stream:
        json.dump(record,stream,sort_keys=True)
    return path


def explicit_email_addresses(prompt):
    result={}
    pattern=r'\b(sender|from|to(?:_[1-9][0-9]*)?|recipient|cc(?:_[1-9][0-9]*)?)\s*(?:email|mailbox|address)?\s*(?::|=|is|must be|should be)?\s*(?:[A-Za-z][^@\n<>:;]{0,70}<)?["\']?([^\s<>"\']+@[^\s<>"\']+)'
    for match in re.finditer(pattern,prompt,re.I):
        role=match[1].lower()
        role={'from':'sender','recipient':'to_1','to':'to_1','cc':'cc_1'}.get(role,role)
        address=validate_email_v2(match[2].rstrip('.,;)'))
        if role in result and result[role]!=address:
            raise ValueError('Conflicting explicit mailbox instructions')
        result[role]=address
    return result


def materialize_email_addresses(content, requested):
    result=copy.deepcopy(content)
    if not requested:
        return result
    email=result.get('email')
    if not email:
        raise ValueError('Explicit mailboxes require generated email content')
    for role,address in requested.items():
        if role=='sender':
            party=email['sender']
        else:
            field,index=role.split('_')
            parties=email.get(field,[])
            if len(parties)<int(index):
                raise ValueError('Explicit mailbox role is missing from generated email: '+role)
            party=parties[int(index)-1]
        party['address']=address
    return result


def migrate_revision_request(original, title=None):
    values=copy.deepcopy(original['request'])
    content=original.get('content') or {}
    migration=dict(from_policy=values.get('presentation_policy_version',1),to_policy=2,source_artifact=original['artifact_id'],changes=[])
    if values.get('category')=='webpage' and (content.get('webpage') or {}).get('url_derivation_version',1)==1:
        webpage=content.get('webpage') or {}
        name=values.get('site_name') or webpage.get('site_name')
        if name:
            resolved=webpage_address_v2(name,title or content['title'],'landing' if values.get('platform')=='landing_page' else values.get('platform','article'))
            old_host=values.get('site_host') or webpage.get('host')
            old_path=values.get('page_path') or webpage.get('path')
            values.update(site_name=name,site_host=resolved['host'],page_path=resolved['path'])
            if old_host:
                values['prompt']=values.get('prompt','').replace(old_host,resolved['host'])
            if old_path:
                values['prompt']=values.get('prompt','').replace(old_path,resolved['path'])
            migration['changes'].append(dict(field='web_address',previous=dict(host=old_host,path=old_path),current=resolved))
    if values.get('category')=='email' and values.get('presentation_policy_version')!=2:
        email=content.get('email') or {}
        people=original.get('identities') or []
        aliases={person[key]:person for person in people for key in ('identity_id','name','username','email') if person.get(key)}
        seed=f"group:{values.get('identity_group')}" if values.get('reuse_identities') else original['job_id']
        roles=[('sender',email.get('sender'))]+[(f'{field}_{index}',party) for field in ('to','cc') for index,party in enumerate(email.get(field,[]),1)]
        explicit={}
        for role,party in roles:
            if not party:
                continue
            person=aliases.get(party['name']) or aliases.get(party['address'])
            address=invented_email_v2(person['identity_id'] if person else 'PERSON_'+str(int(hashlib.sha256(party['name'].encode()).hexdigest()[:12],16)),seed,display_name=person['name'] if person else party['name'])
            explicit[role]=address
            values['prompt']=values.get('prompt','').replace(party['address'],address)
            migration['changes'].append(dict(field='email.'+role,previous=party['address'],current=address))
        values['email_addresses']=explicit
    values['presentation_policy_version']=2
    return values,migration
