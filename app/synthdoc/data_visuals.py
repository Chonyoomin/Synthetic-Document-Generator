import math
from xml.etree.ElementTree import Element,SubElement,tostring

from .contracts import Content


ANALYSIS_LAYOUTS = frozenset({'data_table','chart_report','dashboard'})
COLORS = ('#007d86','#bd5d35','#6659a3','#39734b')


def display_value(value):
    if value is None:
        return 'Not recorded'
    if isinstance(value,float) and value.is_integer():
        return str(int(value))
    return str(value)


def column_label(column):
    return column.label+(f' ({column.unit})' if column.unit else '')


def calculate_metric(content,spec):
    table=next(table for table in content.tables if table.table_id==spec.table_id)
    unit='rows'
    if spec.operation=='count':
        value=len(table.rows)
    else:
        index=next(index for index,column in enumerate(table.columns) if column.key==spec.column)
        unit=table.columns[index].unit
        values=[row[index] for row in table.rows if row[index] is not None]
        value={'sum':sum,'mean':lambda items:sum(items)/len(items),'min':min,'max':max}[spec.operation](values)
    return dict(label=spec.label,value=f'{value:,.{spec.decimals}f}',unit=unit,
                detail=f'{spec.operation.title()} / {table.title}')


def chart_svg(content,spec):
    table=next(table for table in content.tables if table.table_id==spec.table_id)
    columns={column.key:(index,column) for index,column in enumerate(table.columns)}
    x_index,x_column=columns[spec.x_column]
    x_values=[row[x_index] for row in table.rows]
    series=[(columns[key][1],[row[columns[key][0]] for row in table.rows]) for key in spec.y_columns]
    values=[value for _,items in series for value in items if value is not None]
    low,high=min(0,min(values)),max(0,max(values))
    if high==low:
        high=low+1
    left,top,width,height=92,20,762,240
    root=Element('svg',{'xmlns':'http://www.w3.org/2000/svg','viewBox':'0 0 900 360',
                        'width':'900','height':'360','role':'img','aria-label':spec.title})
    SubElement(root,'title').text=spec.title
    def add(tag,attrs,text=None):
        node=SubElement(root,tag,{key:str(value) for key,value in attrs.items()})
        if text is not None:
            node.text=str(text)
        return node
    def text(x,y,value,anchor='middle',**attrs):
        return add('text',dict(x=x,y=y,fill='#354454',**{'font-family':'sans-serif','font-size':13,'text-anchor':anchor},**attrs),value)
    def sy(value):
        return top+height-(value-low)/(high-low)*height
    numeric_x=spec.kind!='bar' and x_column.kind=='number'
    x_low,x_high=(min(x_values),max(x_values)) if numeric_x else (0,max(1,len(x_values)-1))
    if x_low==x_high:
        x_low,x_high=x_low-.5,x_high+.5
    def sx(index):
        if spec.kind=='bar':
            return left+(index+.5)*width/len(x_values)
        value=x_values[index] if numeric_x else index
        return left+width/2 if len(x_values)==1 else left+(value-x_low)/(x_high-x_low)*width
    for step in range(5):
        value=low+(high-low)*step/4
        y=sy(value)
        add('line',{'x1':left,'y1':y,'x2':left+width,'y2':y,'stroke':'#dce5eb','stroke-width':1})
        text(left-12,y+4,f'{value:.4g}','end')
    add('line',{'x1':left,'y1':top,'x2':left,'y2':top+height,'stroke':'#728391'})
    add('line',{'x1':left,'y1':sy(0),'x2':left+width,'y2':sy(0),'stroke':'#728391'})
    tick_step=max(1,math.ceil(len(x_values)/6))
    for index,value in enumerate(x_values):
        if index%tick_step and index!=len(x_values)-1:
            continue
        label=display_value(value)
        node=text(sx(index),top+height+23,label if len(label)<=18 else label[:15]+'...')
        SubElement(node,'title').text=label
    text(left+width/2,316,column_label(x_column))
    y_unit=series[0][0].unit
    y_label=column_label(series[0][0]) if len(series)==1 else ('Value'+(f' ({y_unit})' if y_unit else ''))
    text(20,top+height/2,y_label,transform=f'rotate(-90 20 {top+height/2})')
    for series_index,(column,items) in enumerate(series):
        color=COLORS[series_index]
        path=[]
        active=False
        for index,value in enumerate(items):
            if value is None:
                active=False
                continue
            x,y=sx(index),sy(value)
            if spec.kind=='bar':
                band=width/len(x_values)*.72
                bar_width=band/len(series)
                add('rect',{'x':x-band/2+series_index*bar_width,'y':min(y,sy(0)),
                            'width':max(.2,bar_width-2),'height':max(.3,abs(sy(0)-y)),'fill':color})
                if len(items)*len(series)<=16:
                    text(x-band/2+(series_index+.5)*bar_width,y-7 if value>=0 else y+16,display_value(value))
            else:
                if spec.kind=='line':
                    path.append(f'{"L" if active else "M"} {x:.4f} {y:.4f}')
                    active=True
                add('circle',{'cx':x,'cy':y,'r':4,'fill':color})
        if path:
            add('path',{'d':' '.join(path),'fill':'none','stroke':color,'stroke-width':2})
        legend_x=100+series_index*195
        add('rect',{'x':legend_x,'y':340,'width':12,'height':12,'fill':color})
        label=column.label if len(column.label)<=23 else column.label[:20]+'...'
        text(legend_x+19,351,label,'start')
    return tostring(root,encoding='unicode')


def visual_context(content):
    content=content if isinstance(content,Content) else Content.model_validate(content)
    return dict(metrics=[calculate_metric(content,spec) for spec in content.metrics],
                charts=[dict(title=spec.title,svg=chart_svg(content,spec),
                             source=next(table.title for table in content.tables if table.table_id==spec.table_id))
                        for spec in content.charts])


def manuscript_prose(content):
    if content.manuscript is None:
        return []
    paper=content.manuscript
    return [paper.abstract,*[paragraph for section in paper.sections for paragraph in section.paragraphs],*paper.references]


def layout_issues(content,layout):
    if layout=='research_paper':
        return [] if content.manuscript else [dict(criterion='completeness',evidence='Missing manuscript',fix='Provide complete manuscript authors, affiliations, abstract, ordered sections and references')]
    if layout not in ANALYSIS_LAYOUTS:
        return []
    missing=[]
    if not content.tables:
        missing.append('a structured source table')
    if layout in ('chart_report','dashboard') and not content.charts:
        missing.append('a chart bound to a source table')
    if layout=='dashboard' and not content.metrics:
        missing.append('a calculated summary card')
    if content.messages or content.line_items:
        missing.append('messages and line_items empty for analysis layouts')
    return [dict(criterion='request_compliance',evidence=f'{layout} layout content',
                 fix='Provide '+', '.join(missing))] if missing else []


def content_words(content,layout,language='en'):
    parts=manuscript_prose(content) if layout=='research_paper' else list(content.paragraphs)
    if layout in ANALYSIS_LAYOUTS:
        parts.extend([content.title,*[field.label+' '+field.value for field in content.fields]])
        for table in content.tables:
            parts.extend([table.title,*[column_label(column) for column in table.columns]])
            parts.extend(display_value(value) for row in table.rows for value in row)
        parts.extend(spec.title for spec in content.charts)
        parts.extend(spec.label for spec in content.metrics)
    from .output_language import count_text_units
    return count_text_units(parts,language)


def structured_pdf_text(content):
    content=Content.model_validate(content)
    values=[]
    for table in content.tables:
        values.extend([table.title,*[column_label(column) for column in table.columns]])
        values.extend(display_value(value) for row in table.rows for value in row)
    values.extend(spec.title for spec in content.charts)
    for spec in content.metrics:
        metric=calculate_metric(content,spec)
        values.extend([metric['label'],metric['value']])
    return values
