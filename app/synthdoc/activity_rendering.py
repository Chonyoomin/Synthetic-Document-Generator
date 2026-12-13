import re
from html.parser import HTMLParser


class ActivityMarkup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[]
        self.rows=[]

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        node=dict(tag=tag,attrs=attrs,text=[],required_text=[],own_required=bool(attrs.get('data-required')),required=bool(attrs.get('data-required')))
        if attrs.get('data-activity-kind'):
            self.rows.append(node)
        for parent in self.stack:
            if node['required']:parent['required']=True
        if tag not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}:
            self.stack.append(node)

    def handle_endtag(self,tag):
        for index in range(len(self.stack)-1,-1,-1):
            if self.stack[index]['tag']==tag:
                del self.stack[index:]
                break

    def handle_data(self,value):
        for node in self.stack:
            node['text'].append(value)
            if any(parent['own_required'] for parent in self.stack):node['required_text'].append(value)


def activity_rows(content,chat=None,email=None,presentation=None,webpage=None):
    plan=content.get('activity_plan')
    if not plan:return []
    targets=plan['targets'];rows=[]
    if 'adjacent_conversations' in targets:
        for item in (chat or {}).get('adjacent',[]):
            if not item['selected']:
                rows.append(dict(kind='adjacent_conversations',key=item['conversation_id'],values=[item['name'],item['preview'],item['time'],str(item['unread']) if item['unread'] else '']))
    elif 'inbox_rows' in targets:
        for index,item in enumerate((email or {}).get('inbox',[]),1):
            rows.append(dict(kind='inbox_rows',key=f'inbox-{index}',values=[item['sender']['name'],item['subject'],item['summary'],item['time']]))
    elif 'thread_entries' in targets:
        entries=(webpage or presentation or {}).get('messages',[])
        if sum(bool(item.get('parent_id')) for item in entries)!=targets.get('replies',0):
            raise ValueError('Planned reply count differs from the complete thread')
        if presentation and not webpage and presentation.get('comments')!=len(entries):
            raise ValueError('Visible comment total differs from the complete thread')
        for item in entries:
            rows.append(dict(kind='thread_entries',key=item['message_id'],parent=item.get('parent_id',''),values=[item['sender'],item['text'],item.get('time','')]))
    count=next((value for key,value in targets.items() if key!='replies'),0)
    if len(rows)!=count:raise ValueError('Planned activity count does not match complete presentation rows')
    return rows


def validate_activity_html(html,content,**contexts):
    expected=activity_rows(content,**contexts)
    if not content.get('activity_plan'):return
    parser=ActivityMarkup();parser.feed(html)
    actual={(node['attrs']['data-activity-kind'],node['attrs'].get('data-activity-id','')):node for node in parser.rows}
    keys={(row['kind'],row['key']) for row in expected}
    if len(actual)!=len(parser.rows) or len(keys)!=len(expected) or set(actual)!=keys:
        raise ValueError('Rendered activity omits, repeats or adds a planned entry')
    compact=lambda value:re.sub(r'\s+','',str(value)).casefold()
    for row in expected:
        node=actual[row['kind'],row['key']]
        if not node['required']:raise ValueError('Activity entry lacks required visibility markers')
        if 'parent' in row and node['attrs'].get('data-parent-id','')!=row['parent']:
            raise ValueError('Rendered activity changes a reply relationship')
        text=compact(''.join(node['required_text']))
        if any(compact(value) not in text for value in row['values'] if value):
            raise ValueError('Rendered activity drops requested attribution, text, timestamp or count')
