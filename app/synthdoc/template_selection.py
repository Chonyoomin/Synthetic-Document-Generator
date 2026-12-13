import re


def research_paper_intent(text):
    quotes=r"`[^`]*`|\"[^\"]*\"|“[^”]*”|(?<!\w)'(?:[^']|'(?=\w))*?'(?!\w)|‘(?:[^’]|’(?=\w))*?’(?!\w)"
    text=re.sub(quotes, ' ', text.lower().replace('_',' '))
    text=re.sub(r"\bdon['’]t\b", 'do not', text)
    paper=r'(?:research[ -]paper|scholarly[ -]paper|academic[ -]paper|preprint|arxiv(?:[ -]style)?[ -]paper)s?\b'
    pattern=r'(?:^|[.!?;]\s*|\b(?:write|create|generate|draft|prepare|compose|produce|make)\s+)((?:[a-z0-9-]+\s+){0,5})'+paper
    for match in re.finditer(pattern,text):
        if re.search(r'\b(?:do not|never|avoid)\s+(?:[a-z]+\s+){0,2}$',text[:match.start()]):
            continue
        if not re.search(r'\b(?:about|discuss|discussing|mentions?|without|not|never|avoid|report|story|letter|table|dataset)\b',match.group(1)):
            return True
    return False


def intent_layout(request):
    text=' '.join((request.prompt,request.topic,request.scenario,request.artifact_type)).lower().replace('_',' ')
    if research_paper_intent(text):
        return 'research_paper','The request explicitly asks for an academic manuscript; incidental data terms remain part of the paper.'
    graph=r'\b(?:graphs?|charts?|plots?|visualizations?|visualisations?)\b'
    no_graph=bool(re.search(r"\b(?:no|without|omit|exclude|avoid|(?:do not|don't) (?:include|use|add))\s+(?:(?:any|all|the)\s+)?(?:(?:bar|line|scatter)\s+)?"+graph,text))
    narrative=re.search(r'\b(?:stor(?:y|ies)|novel|poem|diary|journal entry|personal letter|narrative)\b',text)
    prose_report=re.search(r'\b(?:police report|incident report|case narrative|memo|essay|letter)\b',text)
    table=bool(re.search(r'\b(?:tables?|tabular|spreadsheets?|data sheets?)\b',text))
    dashboard=bool(re.search(r'\b(?:dashboards?|summary cards?|kpis?)\b',text))
    graph_request=bool(re.search(graph,text)) and not no_graph
    explicit_data=bool(re.search(r'\b(?:datasets?|data (?:document|report|table|sheet)|tabular|spreadsheet|dashboard)\b',text))
    structured=re.search(r'\b(?:datasets?|data (?:document|report|table|sheet)|tables?|tabular|spreadsheets?|dashboards?|graphs?|charts?|plots?|summary cards?|kpis?)\b',text)
    additional=bool(re.search(r'\b(?:include|add|plus|with)\b.{0,30}\b(?:table|graph|chart|plot|dashboard)\b',text))
    if narrative and (not structured or narrative.start()<structured.start()) and not additional:
        return 'narrative','The requested output is a story or narrative; incidental data terms do not change its format.'
    if prose_report and (not structured or prose_report.start()<structured.start()) and not additional:
        return 'document','The requested output is a formal prose record rather than an analysis document.'
    numeric=bool(re.search(r'\b(?:counts?|quantities|quantity|totals?|numeric|numerical|quantitative|sales|revenue|measurements?|inventor(?:y|ies))\b',text))
    data=explicit_data or table or dashboard or numeric or bool(re.search(r'\b(?:data|statistics|metrics|comparisons?|compare|comparing)\b',text))
    if no_graph and (data or bool(re.search(graph,text))):
        return 'data_table','The request calls for data without graphs.'
    if dashboard or (table and graph_request):
        return 'dashboard','The request combines tabular data with graphs or calculated summaries.'
    if graph_request:
        return 'chart_report','The request calls for graphs with their underlying source tables.'
    if table:
        return 'data_table','The request explicitly calls for a table or tabular records.'
    if data:
        return ('dashboard','The request is a numeric data overview suited to tables, graphs and calculated summaries.') if numeric else ('data_table','The request is for structured data; use rows and columns rather than prose.')
    return None,''


def select_template(request,plan,layouts,explicit_fields):
    proposed=plan.request_updates.layout
    if proposed=='auto':
        proposed=None
    if proposed is not None and proposed not in layouts:
        raise ValueError('Planner selected an unknown template: '+proposed)
    requested=request.layout
    source='planner'
    if requested!='auto':
        selected=requested if 'layout' in explicit_fields else proposed or requested
        source='explicit' if 'layout' in explicit_fields else 'planner' if proposed else 'legacy'
        reason='Preserve the explicitly selected template.' if source=='explicit' else 'Preserve the saved concrete layout and its existing plan.'
    else:
        preferred,reason=intent_layout(request)
        if preferred:
            candidates={'research_paper':['research_paper'],'data_table':['data_table'],'chart_report':['chart_report','dashboard'],
                        'dashboard':['dashboard','chart_report'],'narrative':['narrative','document'],
                        'document':['document','narrative']}[preferred]
            selected=next((name for name in candidates if name in layouts),None)
            if selected is None:
                raise ValueError('No compatible template is registered for automatic '+preferred+' selection')
            source='intent_rule'
            if proposed==selected:
                source='planner+intent_rule'
                if plan.layout_reason:
                    reason+=' '+plan.layout_reason
        elif proposed:
            selected=proposed
            reason=plan.layout_reason or 'The planner selected this registered template from the request context.'
        else:
            selected=next((name for name in ('narrative','document') if name in layouts),next(iter(layouts)))
            source='fallback'
            reason='No specific data or document format was requested; use a registered default template.'
    return dict(requested_layout=requested,selected_layout=selected,source=source,reason=reason,planner_layout=proposed)
