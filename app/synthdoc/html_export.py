import hashlib
import html as html_module
import io
import os
import re
import tempfile
from html.parser import HTMLParser
from pathlib import Path

import tinycss2

from .presentation_policy import cue_in_text,validate_presentation_html,validate_visible_content
from .temporal_context import validate_time_html


VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
BANNED={'script','iframe','object','embed','form','input','textarea','select','button','link','base','audio','video','source','track','portal','animate','set','animatetransform','animatemotion','foreignobject'}
PHONE_SCROLL='#phone-pane{overflow-y:auto!important;overflow-x:hidden!important;scrollbar-width:none}#phone-pane::-webkit-scrollbar{display:none}'


def validate_css(source,inline=False):
    def visit(tokens):
        for token in tokens:
            if token.type=='error' or token.type=='url' or getattr(token,'lower_name','') in {'url','image-set','-webkit-image-set','src'} or getattr(token,'lower_at_keyword','') in {'import','font-face','namespace'}:
                raise ValueError('Standalone HTML cannot depend on stylesheet resources')
            for key in ('content','arguments','prelude'):
                if getattr(token,key,None):visit(getattr(token,key))
    visit(tinycss2.parse_component_value_list(source) if inline else tinycss2.parse_stylesheet(source,skip_comments=True,skip_whitespace=True))


class ExportMarkup(HTMLParser):
    def __init__(self,trusted_images=None):
        super().__init__(convert_charrefs=True)
        self.parts=[]
        self.stack=[]
        self.required=[]
        self.style=False
        self.heads=0
        self.images=set()
        self.trusted_images=trusted_images

    def handle_decl(self,decl):
        if decl.lower()!='doctype html':raise ValueError('Unsupported HTML declaration')
        self.parts.append('<!doctype html>')

    def handle_starttag(self,tag,attrs):
        if tag in BANNED:raise ValueError('Standalone HTML contains an active or dependent element')
        values=dict(attrs)
        if len(values)!=len(attrs):raise ValueError('Standalone HTML has duplicate attributes')
        if tag=='meta':
            if values.get('charset','').lower()!='utf-8':raise ValueError('Standalone HTML cannot carry embedded metadata')
            return
        if tag=='head':self.heads+=1
        if tag=='style':self.style=True
        if tag=='img':
            if self.trusted_images is None:raise ValueError('Standalone images require the trusted avatar stage')
            self.trusted_images.check_image(values)
            self.images.add(values['src'])
        clean=[]
        for key,value in attrs:
            if key.startswith('on') or key in {'href','action','formaction','poster','srcset','srcdoc','ping','download','contenteditable','autofocus'} or key.endswith(':href') or key=='src' and tag!='img':
                raise ValueError('Standalone HTML cannot navigate or load external resources')
            if key=='style':validate_css(value or '',inline=True)
            if key.startswith('data-'):continue
            clean.append((key,value))
        if 'data-activity-kind' in values:
            clean=[item for item in clean if item[0]!='class']+ [('class',(values.get('class','')+' activity-entry').strip())]
        self.parts.append('<'+tag+''.join(' '+key+('="'+html_module.escape(value,quote=True)+'"' if value is not None else '') for key,value in clean)+'>')
        if tag=='head':self.parts.append('__EXPORT_POLICY__')
        if tag not in VOID:self.stack.append(dict(tag=tag,required='data-required' in values,text=[]))

    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID:self.handle_endtag(tag)

    def handle_endtag(self,tag):
        if tag in VOID:return
        if tag=='style':self.style=False
        if not self.stack or self.stack[-1]['tag']!=tag:raise ValueError('Standalone HTML structure is unbalanced')
        node=self.stack.pop()
        if node['required'] and ''.join(node['text']).strip():self.required.append(''.join(node['text']))
        self.parts.append('</'+tag+'>')

    def handle_data(self,data):
        if self.style:
            data=data.replace('[data-activity-kind]','.activity-entry')
            validate_css(data)
            self.parts.append(data)
        else:
            self.parts.append(html_module.escape(data,quote=False))
            for node in self.stack:
                if node['required']:node['text'].append(data)


def source_text(content):
    values=[content['title'],*content.get('paragraphs',[])]
    values.extend(str(item.get('value','')) for item in content.get('fields',[]))
    values.extend(item.get('text','') for item in content.get('messages',[]))
    page=content.get('webpage') or {}
    for item in page.get('sections',[]):values.extend([item.get('heading',''),*item.get('paragraphs',[])])
    for item in page.get('cards',[]):values.extend([item.get('title',''),item.get('text','')])
    for item in content.get('line_items',[]):values.append(item.get('description',''))
    for table in content.get('tables',[]):
        values.extend([table.get('title',''),*[column.get('label','') for column in table.get('columns',[])]])
        values.extend(str(value) for row in table.get('rows',[]) for value in row if value is not None)
    return [value for value in values if value]


def prepare_export(source,content,trusted_images=None,phone=False):
    from .rendering import _safe_html
    _safe_html(source,trusted_images)
    validate_visible_content(content)
    validate_presentation_html(source)
    validate_time_html(source)
    parser=ExportMarkup(trusted_images)
    parser.feed(source);parser.close()
    if parser.stack or parser.heads!=1:raise ValueError('Standalone HTML requires one balanced document head')
    policy="default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src "+('data:' if parser.images else "'none'")+"; font-src 'none'; connect-src 'none'; media-src 'none'; object-src 'none'; frame-src 'none'; worker-src 'none'; manifest-src 'none'; base-uri 'none'; form-action 'none'"
    header='<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="'+html_module.escape(policy,quote=True)+'">'
    if phone:header+='<style>'+PHONE_SCROLL+'</style>'
    result=''.join(parser.parts).replace('__EXPORT_POLICY__',header,1)
    validate_presentation_html(result)
    validate_time_html(result)
    return result,source_text(content)+parser.required,parser.images


READABLE=r'''() => {
const texts=[],paintChecks=[];
const paint=document.createElement('canvas').getContext('2d',{willReadFrequently:true});
const rgba=value=>{
 paint.clearRect(0,0,1,1);paint.fillStyle=value;paint.fillRect(0,0,1,1);
 return [...paint.getImageData(0,0,1,1).data];
};
const over=(front,back)=>front.slice(0,3).map((v,i)=>v*front[3]/255+back[i]*(1-front[3]/255)).concat(255);
const visiblePaint=element=>{
 const style=getComputedStyle(element),foreground=rgba(style.webkitTextFillColor||style.color);
 if(!foreground[3]) throw new Error('Exported text has transparent glyph paint');
 const ancestors=[];for(let parent=element;parent;parent=parent.parentElement)ancestors.unshift(parent);
 let background=[255,255,255,255],raster=false;
 for(const parent of ancestors){
  const current=getComputedStyle(parent),color=rgba(current.backgroundColor);
  if(current.filter!=='none'||current.mixBlendMode!=='normal')throw new Error('Unsupported exported text paint');
  background=over(color,background);
  if(color[3]===255)raster=false;
  if(current.backgroundImage!=='none'){
   if(!/^(?:repeating-)?(?:linear|radial|conic)-gradient\(/.test(current.backgroundImage))throw new Error('Unsupported exported text background');
   raster=true;
  }
 }
 if(!raster&&over(foreground,background).slice(0,3).every((v,i)=>Math.round(v)===Math.round(background[i])))throw new Error('Exported text is indistinguishable from its background');
 return raster;
};
const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
let node,index=-1;
while(node=walker.nextNode()) {
 index++;
 if(!node.textContent.trim() || node.parentElement.closest('style,script')) continue;
 const element=node.parentElement;
 const raster=visiblePaint(element);
 for(let parent=element;parent;parent=parent.parentElement) {
  const style=getComputedStyle(parent);
  if(style.display==='none'||style.visibility!=='visible'||Number(style.opacity)<1) throw new Error('Hidden exported text');
 }
 const range=document.createRange();range.selectNodeContents(node);
 let rects=[...range.getClientRects()];
 if(!rects.length) throw new Error('Exported text has no painted bounds');
 if(raster)paintChecks.push({index,lines:rects.length});
 for(let i=0;i<rects.length;i++) {
  for(let parent=element;parent;parent=parent.parentElement) {
   const style=getComputedStyle(parent),box=parent.getBoundingClientRect(),rect=range.getClientRects()[i];
   if(/auto|scroll/.test(style.overflowY)) parent.scrollTop+=rect.top-box.top-Math.max(0,(parent.clientHeight-rect.height)/2);
  }
  let rect=range.getClientRects()[i];window.scrollBy(0,rect.top-Math.max(0,(innerHeight-rect.height)/2));
  rect=range.getClientRects()[i];
  if(rect.width<=0||rect.height<=0||rect.left<-.6||rect.right>innerWidth+.6||rect.top<-.6||rect.bottom>innerHeight+.6) throw new Error('Exported text is outside the viewport');
  for(let parent=element;parent;parent=parent.parentElement) {
   const style=getComputedStyle(parent),box=parent.getBoundingClientRect();
   if(/auto|scroll|hidden|clip/.test(style.overflowX)&&(rect.left<box.left-.6||rect.right>box.right+.6)) throw new Error('Exported text is horizontally clipped');
   if(/auto|scroll|hidden|clip/.test(style.overflowY)&&(rect.top<box.top-.6||rect.bottom>box.bottom+.6)) throw new Error('Exported text is vertically clipped');
  }
  const hit=document.elementFromPoint((rect.left+rect.right)/2,(rect.top+rect.bottom)/2);
  if(!hit||!(element.contains(hit)||hit.contains(element))) throw new Error('Exported text is covered');
 }
 texts.push(node.textContent);
}
for(const image of document.images) if(!image.complete||!image.naturalWidth) throw new Error('Embedded image failed to load');
const pseudo=[];
for(const element of document.body.querySelectorAll('*')) for(const kind of ['::before','::after']) {
 const value=getComputedStyle(element,kind).content;if(value&&value!=='none'&&value!=='normal')pseudo.push(value);
}
const root=document.querySelector('.phone-root'),pane=document.querySelector('#phone-pane');
let phone=null;
if(root&&pane) {
 const frame=root.getBoundingClientRect(),box=pane.getBoundingClientRect();
 phone={width:frame.width,height:frame.height,pane:{top:box.top,left:box.left,width:box.width,height:box.height},scroll_height:pane.scrollHeight,overflow:getComputedStyle(pane).overflowY};
 pane.scrollTop=0;
}
window.scrollTo(0,0);
return {text:texts.join(' '),pseudo,phone,images:document.images.length,paintChecks};
}'''


PAINT_REGION=r'''({index,line})=>{
 const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let node;
 for(let i=0;i<=index;i++)node=walker.nextNode();
 const element=node.parentElement,range=document.createRange();range.selectNodeContents(node);
 for(let parent=element;parent;parent=parent.parentElement){
  const style=getComputedStyle(parent),box=parent.getBoundingClientRect(),rect=range.getClientRects()[line];
  if(/auto|scroll/.test(style.overflowY))parent.scrollTop+=rect.top-box.top-Math.max(0,(parent.clientHeight-rect.height)/2);
 }
 let rect=range.getClientRects()[line];window.scrollBy(0,rect.top-Math.max(0,(innerHeight-rect.height)/2));
 rect=range.getClientRects()[line];
 const x=Math.max(0,Math.floor(rect.left)),y=Math.max(0,Math.floor(rect.top));
 const clip={x,y,width:Math.min(innerWidth,Math.ceil(rect.right))-x,height:Math.min(innerHeight,Math.ceil(rect.bottom))-y},glyphs=[];
 let offset=0;
 for(const char of node.textContent){
  range.setStart(node,offset);offset+=char.length;range.setEnd(node,offset);
  if(/^[\s\p{Mark}\p{Cf}]$/u.test(char))continue;
  for(const box of range.getClientRects()){
   if(box.width<=0||box.height<=0||Math.abs(box.top-rect.top)>.6)continue;
   glyphs.push([Math.max(0,Math.floor(box.left)-x),Math.max(0,Math.floor(box.top)-y),Math.min(clip.width,Math.ceil(box.right)-x),Math.min(clip.height,Math.ceil(box.bottom)-y)]);
  }
 }
 return {clip,glyphs};
}'''


TEXT_PAINT=r'''({index,restore,style})=>{
 const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let node;
 for(let i=0;i<=index;i++)node=walker.nextNode();
 const element=node.parentElement,original=element.getAttribute('style');
 if(restore){if(style===null)element.removeAttribute('style');else element.setAttribute('style',style);}
 else element.style.setProperty('-webkit-text-fill-color','transparent','important');
 return original;
}'''


def validate_local_paint(page,checks):
    from PIL import Image,ImageChops
    count=0
    for check in checks:
        for line in range(check['lines']):
            region=page.evaluate(PAINT_REGION,dict(index=check['index'],line=line))
            if not region['glyphs']:continue
            before=page.screenshot(clip=region['clip'],animations='disabled')
            style=page.evaluate(TEXT_PAINT,dict(index=check['index'],restore=False))
            try:after=page.screenshot(clip=region['clip'],animations='disabled')
            finally:page.evaluate(TEXT_PAINT,dict(index=check['index'],restore=True,style=style))
            with Image.open(io.BytesIO(before)) as first,Image.open(io.BytesIO(after)) as second:
                difference=ImageChops.difference(first.convert('RGB'),second.convert('RGB'))
                for bounds in region['glyphs']:
                    if bounds[2]<=bounds[0] or bounds[3]<=bounds[1] or difference.crop(tuple(bounds)).getbbox() is None:
                        raise ValueError('Exported text is indistinguishable from its local background')
                    count+=1
    page.evaluate("() => {const pane=document.querySelector('#phone-pane');if(pane)pane.scrollTop=0;window.scrollTo(0,0)}")
    return count


def validate_export_file(path,expected,width,height,device=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(headless=True)
        try:
            context=browser.new_context(viewport=dict(width=width,height=height),service_workers='block')
            blocked=[];errors=[]
            uri=path.resolve().as_uri()
            def route(request):
                if request.request.url==uri and request.request.is_navigation_request():request.continue_()
                else:
                    blocked.append(request.request.url);request.abort()
            context.route('**/*',route)
            page=context.new_page()
            page.on('console',lambda event:errors.append(event.text) if 'Content Security Policy' in event.text else None)
            page.goto(uri,wait_until='load')
            result=page.evaluate(READABLE)
            painted_glyphs=validate_local_paint(page,result['paintChecks'])
            if blocked or errors:raise ValueError('Standalone HTML attempted an external or CSP-blocked resource')
            normalize=lambda value:re.sub(r'\s+','',value).casefold()
            observed=normalize(result['text'])
            if any(normalize(value) not in observed for value in expected):raise ValueError('Standalone HTML is missing required source text')
            if any(cue_in_text(value) for value in result['pseudo']):raise ValueError('CSS exposes an origin cue')
            if device:
                phone=result['phone']
                if phone is None or (phone['width'],phone['height'])!=(device.width,device.height) or phone['overflow'] not in {'auto','scroll'}:
                    raise ValueError('Standalone phone frame does not match its device')
                pane=phone['pane']
                if pane['top']<device.safe_area.top or pane['top']+pane['height']>device.height-device.safe_area.bottom:
                    raise ValueError('Standalone phone pane violates safe areas')
            return dict(network_requests=0,required_text_count=len(expected),locally_verified_glyphs=painted_glyphs,chromium_version=browser.version,**({'phone':result['phone']} if device else {}))
        finally:browser.close()


def save_export(document,expected,output_path,metadata,device=None):
    path=Path(output_path).absolute()
    if path.suffix.lower()!='.html':raise ValueError('HTML output path must use .html')
    if any(p.is_symlink() for p in (path,*path.parents)) or path.exists():raise ValueError('HTML output requires a new non-symlink destination')
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.html-',suffix='.html',delete=False) as stream:
            temporary=Path(stream.name)
            stream.write(document.encode('utf-8'));stream.flush();os.fsync(stream.fileno())
        raw=temporary.read_bytes()
        if raw.decode('utf-8')!=document:raise ValueError('HTML bytes changed before validation')
        audit=validate_export_file(temporary,expected,metadata['viewport']['width'],metadata['viewport']['height'],device)
        if temporary.read_bytes()!=raw:raise ValueError('HTML bytes changed during validation')
        os.link(temporary,path,follow_symlinks=False)
        return dict(metadata,path=str(path),sha256=hashlib.sha256(raw).hexdigest(),format='html',renderer='playwright',pages=None,synthetic=True,export_validation=audit)
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)


def render_phone_export(content,category,output_path,device,platform,theme,language,captured_at,requested_alias,
                        profile_pictures=False,avatar_style=None,avatar_root=None,avatar_job_id='',avatar_chat_id='',avatar_generator=None):
    from .avatar_stage import AvatarCleanupPending,AvatarLease,avatar_plan
    from .phone_rendering import phone_html
    lease=None;bundle=None
    try:
        if profile_pictures:
            lease=AvatarLease(avatar_root or Path(output_path).parent/'.avatar-work',avatar_job_id or Path(output_path).parent.name,Path(output_path).stem)
            bundle=lease.generate(avatar_plan(content,category,platform,avatar_style,avatar_chat_id or avatar_job_id),avatar_generator)
        source,moment,template_id,version=phone_html(content,category,platform,device,theme,language,captured_at,bundle)
        document,expected,_=prepare_export(source,content,bundle,phone=True)
        avatars=bundle.metadata() if bundle else dict(enabled=False,assets=[])
    finally:
        if lease is not None:
            try:lease.close()
            except Exception:raise AvatarCleanupPending(lease.lease_id) from None
    metadata=dict(template_id=template_id,template_version=version,platform=platform or '',surface='mobile',requested_alias=requested_alias,
                  viewport=dict(width=device.width,height=device.height),request_version=2,device_profile=device.profile,os_family=device.os_family,
                  device=device.model_dump(),raster_scale=device.raster_scale,captured_at=moment,avatars=avatars)
    if content.get('time_presentation'):metadata['time_presentation']=content['time_presentation']
    return save_export(document,expected,output_path,metadata,device)


def validate_saved_html(raw):
    import base64
    from .avatar_images import normalize_avatar
    document=raw.decode('utf-8')
    if not document.lower().lstrip().startswith('<!doctype html>'):
        raise ValueError('Invalid standalone HTML signature')
    class EmbeddedImages:
        def check_image(self,attrs):
            value=attrs.get('src','')
            if not value.startswith('data:image/png;base64,'):raise ValueError('Unsafe saved HTML image')
            normalize_avatar(base64.b64decode(value.split(',',1)[1],validate=True),'image/png')
    class SavedMarkup(ExportMarkup):
        policy=None
        def handle_starttag(self,tag,attrs):
            values=dict(attrs)
            if tag=='meta' and values.get('http-equiv','').lower()=='content-security-policy':
                if self.policy is not None:raise ValueError('Duplicate HTML security policy')
                self.policy=values.get('content')
                return
            super().handle_starttag(tag,attrs)
    parser=SavedMarkup(EmbeddedImages());parser.feed(document);parser.close()
    expected="default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src "+('data:' if parser.images else "'none'")+"; font-src 'none'; connect-src 'none'; media-src 'none'; object-src 'none'; frame-src 'none'; worker-src 'none'; manifest-src 'none'; base-uri 'none'; form-action 'none'"
    if parser.stack or parser.heads!=1 or parser.policy!=expected:raise ValueError('Invalid saved HTML structure or security policy')
    validate_presentation_html(document);validate_time_html(document)
