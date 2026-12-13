import base64
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from PIL import Image, ImageDraw

from .avatar_images import normalize_avatar, normalize_generated_image
from .chat_presentation import chat_presentation
from .online_handles import identity_aliases
from .social_presentation import social_presentation


OWNER = 'synthdoc-avatar-v1'
MATRIX_VERSION = 1
CAPABILITY = object()
EMPTY_AVATARS = dict(enabled=False,matrix_version=MATRIX_VERSION,header=None,post=None,product=None,messages={})


class AvatarCleanupPending(RuntimeError):
    def __init__(self, lease_id, result=None):
        super().__init__('Temporary avatar cleanup is pending; this version cannot enter human review')
        self.lease_id = lease_id
        self.result = result


def reject_model_images(value):
    if isinstance(value, dict):
        for key,item in value.items():
            if key.lower() in {'src','srcset','avatar_url','image_url','avatar_data','image_bytes','avatar_bytes','raw_bytes','avatar','image'}:
                raise ValueError('Model image sources and image bytes are not allowed')
            reject_model_images(item)
    elif isinstance(value,list):
        for item in value:
            reject_model_images(item)
    elif isinstance(value,str) and re.search(r'<\s*[!/a-z][^>]*>|data\s*:\s*image|\b(?:src|srcset)\s*=|url\s*\(|@import',value,re.I):
        raise ValueError('Model-authored markup and image sources are not allowed')
    elif isinstance(value,(bytes,bytearray)):
        raise ValueError('Image bytes are not allowed in structured model data')


def avatar_plan(content,category,platform,style='auto',chat_id='',product_image=None,profile_pictures=True):
    category={'video_comments':'video_platform','forums':'forum'}.get(category,category)
    people=list(content.get('identities',[]))
    if content.get('identity') and content['identity'] not in people:
        people.insert(0,content['identity'])
    if profile_pictures and (not people or any(not re.fullmatch(r'PERSON_[0-9]+',person.get('identity_id','')) for person in people)):
        raise ValueError('Avatars require an invented identity pool with stable identity IDs')
    if len({person['identity_id'] for person in people}) != len(people):
        raise ValueError('Avatar identity IDs must be unique')
    aliases={key:person['identity_id'] for key,person in identity_aliases(people,platform).items()}
    ambiguous={str(person[key]) for person in people for key in ('name','username') if person.get(key) and sum(other.get(key)==person[key] for other in people)>1}
    defaults={'reddit':'abstract','forum':'abstract','discord':'illustration'}
    selected=defaults.get(platform or category,'portrait') if style in (None,'auto') else style
    if selected not in {'portrait','illustration','abstract'}:
        raise ValueError('Unknown avatar style')
    assets={}
    placements={}
    def add(place,value,members=None):
        if members is None and value in ambiguous:
            raise ValueError('Ambiguous avatar display name; use stable identity IDs')
        identity_id=aliases.get(value) if members is None else ''
        if members is None and not identity_id:
            raise ValueError('Visible avatar identity is not in the supplied invented identity pool')
        actual='abstract' if members is not None else selected
        subject='group:'+chat_id+':'+','.join(sorted(members)) if members is not None else identity_id
        recipe_id=hashlib.sha256(f'{OWNER}:{actual}:{subject}'.encode()).hexdigest()
        assets.setdefault(recipe_id,dict(recipe_id=recipe_id,identity_id=identity_id,kind='group' if members is not None else 'identity',style_id=f'{actual}-v1',placements=[]))['placements'].append(place)
        placements[place]=recipe_id
    if not profile_pictures:
        pass
    elif category in {'messaging','customer_service'}:
        chat=chat_presentation(content,platform or '')
        primary=content.get('identity',people[0])['identity_id']
        participants=[person['identity_id'] for person in people]
        others=[identity for identity in participants if identity!=primary]
        if platform!='linkedin':
            if len(participants)>2 or chat['is_channel']:
                add('header','',participants)
            else:
                add('header',others[0] if others else primary)
        previous=None
        for index,message in enumerate(content.get('messages',[]),1):
            if message['sender'] in ambiguous:
                raise ValueError('Ambiguous avatar sender; use stable identity IDs')
            identity=aliases.get(message['sender'])
            if not identity:
                raise ValueError('Message avatar identity is not in the supplied invented identity pool')
            visible=(platform in {'discord','linkedin'} or platform=='messenger' and identity!=primary or platform in {'whatsapp','telegram'} and len(participants)>2 and identity!=primary)
            if visible and identity!=previous:
                add('message:'+(message.get('message_id') or f'message_{index}'),identity)
            previous=identity
    else:
        add('post',(content.get('social') or {}).get('author') or content.get('identity',people[0])['identity_id'])
        if platform=='dating_profile':
            assets[placements['post']]['composition']='dating-profile-card'
        for index,item in enumerate(content.get('messages',[]),1):
            add('message:'+(item.get('message_id') or f'message_{index}'),item['sender'])
    if product_image:
        recipe_id=hashlib.sha256(f'{OWNER}:product:{product_image}'.encode()).hexdigest()
        assets[recipe_id]=dict(recipe_id=recipe_id,identity_id='',kind='product',style_id='product-v1',description=product_image,placements=['product'])
        placements['product']=recipe_id
    return dict(matrix_version=MATRIX_VERSION,style_id=f'{selected}-v1',assets=assets,placements=placements)


def draw_avatar(recipe):
    seed=bytes.fromhex(recipe['recipe_id'])
    background=(75+seed[0]%100,75+seed[1]%100,75+seed[2]%100)
    accent=(180+seed[3]%65,150+seed[4]%85,120+seed[5]%110)
    image=Image.new('RGB',(256,256),background)
    draw=ImageDraw.Draw(image)
    style=recipe['style_id'].split('-')[0]
    if style=='abstract':
        for index in range(7):
            x=seed[6+index]*.7
            y=seed[13+index]*.7
            radius=24+seed[20+index]%55
            color=tuple((background[channel]+seed[(index+channel)%32])%256 for channel in range(3))
            if index%2:
                draw.rounded_rectangle((x,y,x+radius,y+radius),radius=radius//4,fill=color)
            else:
                draw.ellipse((x,y,x+radius,y+radius),fill=color)
    else:
        draw.ellipse((34,151,222,322),fill=(30+seed[7]%100,35+seed[8]%100,50+seed[9]%100))
        face=(seed[10]%40+190,seed[11]%40+155,seed[12]%40+120) if style=='portrait' else accent
        draw.ellipse((68,42,188,188),fill=face)
        draw.pieslice((62,27,194,132),180,360,fill=(30+seed[13]%80,30+seed[14]%80,35+seed[15]%80))
        eye_y=109+seed[16]%12
        draw.ellipse((94,eye_y,101,eye_y+8),fill='#202631')
        draw.ellipse((155,eye_y,162,eye_y+8),fill='#202631')
        draw.arc((110,135,149,158),8,172,fill='#694a48',width=4)
        if style=='illustration':
            draw.ellipse((90,103,108,124),outline='#202631',width=3)
            draw.ellipse((150,103,168,124),outline='#202631',width=3)
    stream=io.BytesIO()
    image.save(stream,format='PNG')
    return stream.getvalue(),'image/png'


class TrustedAvatars:
    def __init__(self,token,plan,images):
        if token is not CAPABILITY:
            raise ValueError('Avatar assets must come from the trusted local stage')
        self.plan=plan
        self._images=images
        self._uris={key:'data:'+item['mime']+';base64,'+base64.b64encode(item['bytes']).decode('ascii') for key,item in images.items()}
    def __repr__(self):
        return f'<TrustedAvatars assets={len(self._images)}>'
    def context(self):
        result=dict(EMPTY_AVATARS,messages={},enabled=True,style_id=self.plan['style_id'])
        for placement,key in self.plan['placements'].items():
            entry=dict(key=key,identity_id=self.plan['assets'][key]['identity_id'],src=self._uris[key])
            if placement.startswith('message:'):
                result['messages'][placement[8:]]=entry
            else:
                result[placement]=entry
        return result
    def check_image(self,attributes):
        key=attributes.get('data-avatar-key')
        placement=attributes.get('data-avatar-placement')
        if key not in self._uris or attributes.get('src')!=self._uris[key] or self.plan['placements'].get(placement)!=key or attributes.get('data-avatar-identity')!=self.plan['assets'][key]['identity_id']:
            raise ValueError('Image source or identity placement is not trusted')
        return placement
    def metadata(self):
        return dict(enabled=True,matrix_version=MATRIX_VERSION,assets=[dict({name:value for name,value in recipe.items() if name!='description'},sha256=self._images[key]['sha256'],width=self._images[key]['width'],height=self._images[key]['height']) for key,recipe in sorted(self.plan['assets'].items())])
    def clear(self):
        self._images.clear()
        self._uris.clear()


def owned_root(root):
    root=Path(root).absolute()
    if any(path.is_symlink() for path in (root,*root.parents)):
        raise ValueError('Avatar storage cannot traverse symlinks')
    marker=root/'.owner.json'
    if root.exists():
        if marker.is_symlink() or not marker.is_file() or json.loads(marker.read_text())!={'owner':OWNER}:
            raise ValueError('Avatar storage is not app-owned')
    else:
        root.mkdir(parents=True,mode=0o700)
        try:
            descriptor=os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(descriptor,'w') as stream:
                stream.write(json.dumps({'owner':OWNER}))
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            if marker.is_file() and not marker.is_symlink():
                marker.unlink()
            root.rmdir()
            raise
    os.chmod(root,0o700)
    return root


def check_lease(root,lease_id):
    root=owned_root(root)
    if not re.fullmatch(r'av_[a-f0-9]{32}',lease_id):
        raise ValueError('Invalid avatar lease ID')
    path=root/lease_id
    if path.is_symlink() or not path.is_dir():
        raise ValueError('Avatar lease is missing or unsafe')
    marker=path/'lease.json'
    if marker.is_symlink():
        raise ValueError('Unsafe avatar lease marker')
    data=None
    for candidate in (marker,path/'active.lock'):
        if candidate.is_symlink():
            raise ValueError('Unsafe avatar lease marker')
        if not candidate.is_file():
            continue
        try:
            value=json.loads(candidate.read_text())
        except (ValueError,UnicodeError):
            continue
        if isinstance(value,dict) and value.get('owner')==OWNER and value.get('lease_id')==lease_id and isinstance(value.get('created_at'),(int,float)):
            data=value
            break
    if data is None:
        raise ValueError('Avatar lease is not app-owned')
    for child in path.iterdir():
        if child.is_symlink() or not child.is_file() or not (child.name in {'lease.json','active.lock'} or re.fullmatch(r'[a-f0-9]{64}\.png',child.name)):
            raise ValueError('Unsafe file in avatar lease')
    return path,data


def remove_lease(root,lease_id):
    path,_=check_lease(root,lease_id)
    shutil.rmtree(path)


class AvatarLease:
    def __init__(self,root,job_id,artifact_id):
        self.root=owned_root(root)
        self.lease_id='av_'+uuid.uuid4().hex
        self.path=self.root/self.lease_id
        self.bundle=None
        self.lock=None
        self.path.mkdir(mode=0o700)
        identity=self.path.stat()
        data=dict(owner=OWNER,lease_id=self.lease_id,job_id=job_id,artifact_id=artifact_id,created_at=time.time())
        try:
            self.lock=os.open(self.path/'active.lock',os.O_CREAT|os.O_EXCL|os.O_RDWR,0o600)
            fcntl.flock(self.lock,fcntl.LOCK_EX)
            with os.fdopen(os.dup(self.lock),'w') as stream:
                stream.write(json.dumps(data))
                stream.flush()
                os.fsync(stream.fileno())
            descriptor=os.open(self.path/'lease.json',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(descriptor,'w') as stream:
                json.dump(data,stream)
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            try:
                current=self.path.lstat()
                if self.path.is_symlink() or (current.st_dev,current.st_ino)!=(identity.st_dev,identity.st_ino):
                    raise ValueError('Avatar initialization path changed')
                for child in self.path.iterdir():
                    if child.is_symlink() or not child.is_file() or child.name not in {'active.lock','lease.json'}:
                        raise ValueError('Unsafe partial avatar lease')
                shutil.rmtree(self.path)
            except Exception:
                raise AvatarCleanupPending(self.lease_id) from None
            finally:
                if self.lock is not None:
                    os.close(self.lock)
                    self.lock=None
            raise
    def generate(self,plan,generator=None,generated=False):
        images={}
        generator=generator or draw_avatar
        for key,recipe in plan['assets'].items():
            raw,mime=generator(recipe)
            normalized=(normalize_generated_image if generated else normalize_avatar)(raw,mime)
            images[key]=normalized
            descriptor=os.open(self.path/(key+'.png'),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(descriptor,'wb') as stream:
                stream.write(normalized['bytes'])
        self.bundle=TrustedAvatars(CAPABILITY,plan,images)
        return self.bundle
    def close(self):
        try:
            if self.bundle:
                self.bundle.clear()
            remove_lease(self.root,self.lease_id)
        finally:
            fcntl.flock(self.lock,fcntl.LOCK_UN)
            os.close(self.lock)


def cleanup_lease(root,lease_id,stale=False,now=None):
    path,data=check_lease(root,lease_id)
    if stale and (time.time() if now is None else now)-data['created_at']<=1800:
        return False
    descriptor=os.open(path/'active.lock',os.O_RDWR|getattr(os,'O_NOFOLLOW',0))
    try:
        try:
            fcntl.flock(descriptor,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        remove_lease(root,lease_id)
        return True
    finally:
        os.close(descriptor)


def recover_stale_avatars(root,now=None):
    root=Path(root).absolute()
    if any(path.is_symlink() for path in (root,*root.parents)):
        raise ValueError('Avatar recovery refuses symlinks')
    if not root.exists():
        return []
    root=owned_root(root)
    recovered=[]
    for path in root.iterdir():
        if path.name=='.owner.json':
            continue
        if path.is_symlink():
            raise ValueError('Avatar recovery refuses symlinks')
        if re.fullmatch(r'av_[a-f0-9]{32}',path.name):
            try:
                check_lease(root,path.name)
            except ValueError:
                continue
            if cleanup_lease(root,path.name,stale=True,now=now):
                recovered.append(path.name)
    return recovered


def recover_avatar_record(workflow,result,explicit=False,recovered=()):
    if result.get('status')!='cleanup_pending':
        return result
    cleanup=result.get('avatar_cleanup',{})
    lease_id=cleanup.get('lease_id','')
    root=Path(workflow.settings.data_dir).absolute()/'.avatar-work'
    if not re.fullmatch(r'av_[a-f0-9]{32}',lease_id):
        raise ValueError('Cleanup-pending record lacks a valid avatar lease')
    complete=lease_id in recovered
    if explicit and not complete:
        if any(path.is_symlink() for path in (root/lease_id,root,*root.parents)):
            raise ValueError('Avatar recovery refuses symlinks')
        complete=cleanup_lease(root,lease_id) if (root/lease_id).exists() else True
    if not complete:
        return result
    from .phone_review import durable_json, validate_capture_set
    from .storage import Store
    result['avatar_cleanup']=dict(status='complete',recovered=True)
    result.setdefault('generation_audit',{})['avatar_cleanup']='complete'
    if result.get('capture_manifest'):
        validate_capture_set(result)
        result['status']='pending_human_review'
        result.pop('error',None)
    else:
        result['status']='quarantined'
        result['error']='Avatar cleanup completed after an unfinished render; create a new revision'
    path=workflow._output_root(result['job_id'])/f"{result['artifact_id']}.json"
    durable_json(path,result)
    if result.get('run_id'):
        store=Store(workflow._database_path())
        try:
            store.update_run(result['run_id'],status=result['status'],avatar_cleanup=result['avatar_cleanup'],generation_audit=result['generation_audit'])
        finally:
            store.close()
    return result


def recover_avatar_jobs(workflow):
    root=Path(workflow.settings.data_dir).absolute()/'.avatar-work'
    recovered=recover_stale_avatars(root)
    generated=Path(workflow.settings.data_dir).absolute()/'generated'
    if not generated.exists():
        return
    if any(path.is_symlink() for path in (generated,*generated.parents)):
        raise ValueError('Avatar recovery cannot traverse generated symlinks')
    from .phone_review import version_lock
    for job in generated.iterdir():
        if job.is_symlink() or not job.is_dir():
            continue
        for path in job.glob('ART_*.json'):
            if path.is_symlink():
                raise ValueError('Avatar recovery refuses a symlink record')
            result=json.loads(path.read_text())
            lease_id=result.get('avatar_cleanup',{}).get('lease_id','')
            missing=bool(re.fullmatch(r'av_[a-f0-9]{32}',lease_id)) and not (root/lease_id).exists() and not (root/lease_id).is_symlink()
            if result.get('status')=='cleanup_pending' and (lease_id in recovered or missing):
                with version_lock(job,result['artifact_id']):
                    recover_avatar_record(workflow,result,recovered=[*recovered,lease_id] if missing else recovered)
