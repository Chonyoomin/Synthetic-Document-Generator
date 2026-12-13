import hashlib
from pathlib import Path

from jinja2 import Environment,FileSystemLoader,StrictUndefined,select_autoescape

from .html_export import prepare_export,save_export
from .time_presentation import make_time_context,format_time,validate_timestamp
from .web_addresses import webpage_address_v2


PROFILES={
    'broadcast':('broadcast','Veyra Public Radio'),
    'network':('network','Orvel Dispatch'),
    'world':('world','Luma World Report'),
    'journal':('journal','The Neral Chronicle'),
    'neutral':('editorial','Asterwick Ledger'),
}
TEMPLATES=Path(__file__).parent/'templates'


def news_design_html(content,profile='neutral',source=False,locale='en_US',time_zone='UTC',language='en'):
    if profile not in PROFILES:raise ValueError('Unknown local news design profile')
    allowed={'title','deck','section','author','author_role','published_at','captured_at','paragraphs','subheading','related','publisher','host','path'}
    if not isinstance(content,dict) or set(content)-allowed:raise ValueError('News designs accept article text, not markup or style instructions')
    required=['title','deck','section','author','author_role','published_at','subheading']
    if any(not isinstance(content.get(k),str) or not content[k].strip() for k in required):raise ValueError('News design requires complete article headings and attribution')
    if not isinstance(content.get('paragraphs'),list) or len(content['paragraphs'])<2 or any(not isinstance(p,str) or not p.strip() for p in content['paragraphs']):raise ValueError('News article needs readable paragraphs')
    related=content.get('related')
    if not isinstance(related,list) or not related or any(not isinstance(item,dict) or set(item)!={'title','section','summary'} or any(not isinstance(v,str) or not v.strip() for v in item.values()) for item in related):raise ValueError('News article needs complete related-story text')
    layout,publisher=PROFILES[profile]
    publisher=content.get('publisher',publisher)
    if not isinstance(publisher,str) or not publisher.strip():raise ValueError('News design requires an invented publisher')
    publisher=' '.join(publisher.split())
    if publisher.casefold() in {'npr','fox','fox news','bbc','bbc news','the washington post','washington post'}:raise ValueError('Reference publishers must remain internal')
    address=webpage_address_v2(publisher,content['title'],'article',content.get('host'),content.get('path'))
    context=make_time_context(locale,time_zone,content.get('captured_at') or content['published_at'])
    if validate_timestamp(content['published_at'],time_zone)>validate_timestamp(context['captured_at'],time_zone):raise ValueError('News publication cannot follow its capture instant')
    label=format_time(content['published_at'],context,'datetime')
    data=dict(content,publisher=publisher,publisher_initials=[part[0].upper() for part in publisher.split() if part.casefold()!='the'][:3],published_label=label,address=address['address'])
    css=(TEMPLATES/'news_base.css').read_text()+'\n'+(TEMPLATES/f'news_{layout}.css').read_text()
    env=Environment(loader=FileSystemLoader(TEMPLATES),autoescape=select_autoescape(['html']),undefined=StrictUndefined)
    raw=env.get_template(f'news_{layout}.html').render(article=data,stylesheet=css)
    import html
    raw=raw.replace('<html lang="en">','<html lang="'+html.escape(language,quote=True)+'">',1)
    visible={k:v for k,v in data.items() if k not in {'published_at','captured_at','host','path'}}
    document,expected,_=prepare_export(raw,dict(visible,presentation_policy_version=2))
    sources=[TEMPLATES/p for p in ['news_base.html','news_parts.html','news_base.css',f'news_{layout}.html',f'news_{layout}.css']]
    version=hashlib.sha256(b''.join(p.read_bytes() for p in sources)).hexdigest()[:16]
    return (raw if source else document),expected,dict(template_id='news-'+layout,template_version=version,design_profile=profile,web_address=address,time_presentation=context)


def render_news_design(content,output_path,profile='neutral',viewport=(1440,900)):
    if len(viewport)!=2 or any(not isinstance(n,int) or n<=0 for n in viewport):raise ValueError('News viewport requires positive integer dimensions')
    document,expected,metadata=news_design_html(content,profile)
    metadata.update(viewport=dict(width=viewport[0],height=viewport[1]))
    return save_export(document,expected,output_path,metadata)
