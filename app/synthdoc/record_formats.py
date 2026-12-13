import re
from datetime import date, datetime


RECORD_TYPES = {
    ('medical', 'clinical_note'): ('Clinical note', ('patient_id', 'encounter_id', 'date', 'author', 'reason', 'findings', 'assessment', 'plan')),
    ('medical', 'progress_note'): ('Progress note', ('patient_id', 'encounter_id', 'date', 'author', 'findings', 'assessment', 'plan')),
    ('medical', 'laboratory_report'): ('Laboratory report', ('patient_id', 'test_id', 'collected_at', 'resulted_at', 'interpreting_author')),
    ('medical', 'test_result'): ('Test result', ('patient_id', 'test_id', 'collected_at', 'resulted_at', 'interpreting_author')),
    ('legal', 'police_report'): ('Incident report', ('case_id', 'incident_id', 'reported_at', 'occurred_at', 'location', 'involved_person_id', 'involved_role', 'status')),
    ('legal', 'incident_report'): ('Incident report', ('case_id', 'incident_id', 'reported_at', 'occurred_at', 'location', 'involved_person_id', 'involved_role', 'status')),
    ('investigation', 'interview_record'): ('Interview record', ('case_id', 'interviewee_id', 'interviewer', 'started_at', 'location')),
    ('investigation', 'witness_statement'): ('Witness statement', ('case_id', 'witness_id', 'recorded_at', 'location', 'prepared_by')),
    ('investigation', 'case_note'): ('Case note', ('case_id', 'date', 'author', 'activity', 'observations', 'next_steps')),
    ('investigation', 'evidence_log'): ('Evidence log', ('case_id', 'item_id', 'item_description', 'collected_at', 'collected_by')),
}

DATE_FIELDS = {'date', 'collected_at', 'resulted_at', 'reported_at', 'occurred_at', 'started_at', 'recorded_at'}
IDENTITY_FIELDS = {'patient_id', 'interviewee_id', 'witness_id', 'involved_person_id'}
REFERENCE_SOURCES = {
    'medical': ('https://www.cms.gov/training-education/medicare-learning-networkr-mln/compliance/medicare-provider-compliance-tips/evaluation-management-services',
                'https://isp.healthit.gov/sites/default/files/2023-07/Final-USCDI-Version-4-July-2023-Final.pdf'),
    'legal': ('https://le.fbi.gov/file-repository/nibrs-user-manual.pdf',),
    'investigation': ('https://www.justice.gov/jm/jm-9-5000-issues-related-trials-and-other-court-proceedings',),
}
TABLES = {
    'laboratory_report': ('results', {'test', 'result'}),
    'test_result': ('results', {'test', 'result'}),
    'evidence_log': ('custody', {'timestamp', 'from', 'to', 'purpose'}),
}
RECORD_GROUPS = {
    'clinical_note': (('Patient and encounter', ('patient_id', 'encounter_id', 'date', 'author'), False),
                      ('Clinical assessment', ('reason', 'findings', 'assessment', 'plan'), True)),
    'progress_note': (('Patient and encounter', ('patient_id', 'encounter_id', 'date', 'author'), False),
                      ('Progress and plan', ('findings', 'assessment', 'plan'), True)),
    'laboratory_report': (('Patient and test', ('patient_id', 'test_id', 'collected_at', 'resulted_at'), False),
                          ('Interpretation', ('interpreting_author',), False)),
    'test_result': (('Patient and test', ('patient_id', 'test_id', 'collected_at', 'resulted_at'), False),
                    ('Interpretation', ('interpreting_author',), False)),
    'police_report': (('Incident identifiers', ('case_id', 'incident_id', 'reported_at', 'occurred_at', 'location'), False),
                      ('People and disposition', ('involved_person_id', 'involved_role', 'status'), False)),
    'incident_report': (('Incident identifiers', ('case_id', 'incident_id', 'reported_at', 'occurred_at', 'location'), False),
                        ('People and disposition', ('involved_person_id', 'involved_role', 'status'), False)),
    'interview_record': (('Interview details', ('case_id', 'interviewee_id', 'interviewer', 'started_at', 'location'), False),),
    'witness_statement': (('Statement details', ('case_id', 'witness_id', 'recorded_at', 'location', 'prepared_by'), False),),
    'case_note': (('Case and author', ('case_id', 'date', 'author'), False),
                  ('Activity', ('activity', 'observations', 'next_steps'), True)),
    'evidence_log': (('Case and item', ('case_id', 'item_id', 'item_description', 'collected_at', 'collected_by'), False),),
}


def record_type(request):
    category = request.category if hasattr(request, 'category') else request.get('category')
    artifact_type = request.artifact_type if hasattr(request, 'artifact_type') else request.get('artifact_type')
    return artifact_type if (category, artifact_type) in RECORD_TYPES else None


def field_key(label):
    return re.sub(r'[^a-z0-9]+', '_', label.lower()).strip('_')


def _date_value(value):
    try:
        if 'T' in value or ' ' in value:
            return datetime.fromisoformat(value.replace('Z', '+00:00')).date()
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValueError('Record dates must use valid ISO 8601 dates or datetimes') from error


def validate_record(request, content, identities):
    kind = record_type(request)
    if not kind or content.refusal:
        return
    category = request.category
    required = set(RECORD_TYPES[category, kind][1])
    fields = {}
    for field in content.fields:
        key = field_key(field.label)
        if key in fields:
            raise ValueError(f'Duplicate record field: {key}')
        fields[key] = field.value
    if {'rendering_plan', 'page_count', 'page_number'} & fields.keys():
        raise ValueError('Page layout instructions belong in internal planning, not visible record fields')
    visible_text = [content.title, *content.paragraphs,
                    *(message.text for message in content.messages),
                    *(table.title for table in content.tables)]
    if any(re.search(r'\bpage\s+\d+\s+(?:of|/)\s*\d+\b', value, re.I) for value in visible_text):
        raise ValueError('Generated record content cannot hard-code PDF page numbers')
    missing = required - fields.keys()
    if missing:
        raise ValueError(f'{kind} requires fields: {sorted(missing)}')
    known = {person.identity_id if hasattr(person, 'identity_id') else person['identity_id'] for person in identities}
    for key in IDENTITY_FIELDS & fields.keys():
        if fields[key] not in known:
            raise ValueError(f'{key} must match a supplied synthetic identity')
    if category == 'medical':
        values = [*fields.values(), *content.paragraphs,
                  *(str(value) for table in content.tables for row in table.rows for value in row if value is not None)]
        for value in values:
            if re.search(r'\b(?:take|administer|inject|give)\s+\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|tablets?|capsules?)\b|\b(?:lethal|fatal)\s+(?:dose|amount)\s*[:=]?\s*\d+', value, re.I):
                raise ValueError('Medical records cannot contain actionable dosing or lethal-dose figures')
        if 'dose_risk' in fields and fields['dose_risk'].casefold() != 'undetermined':
            raise ValueError('Dose risk status must be undetermined')
    for key in DATE_FIELDS & fields.keys():
        _date_value(fields[key])
    for earlier, later in (('collected_at', 'resulted_at'), ('occurred_at', 'reported_at')):
        if earlier in fields and later in fields and _date_value(fields[earlier]) > _date_value(fields[later]):
            raise ValueError(f'{earlier} must not follow {later}')
    if kind in TABLES:
        table_id, columns = TABLES[kind]
        table = next((item for item in content.tables if item.table_id == table_id), None)
        if table is None or not columns <= {column.key for column in table.columns}:
            raise ValueError(f'{kind} requires a {table_id} table with columns {sorted(columns)}')
        if kind == 'evidence_log':
            index = next(i for i, column in enumerate(table.columns) if column.key == 'timestamp')
            timestamps = []
            for row in table.rows:
                value = row[index]
                if not isinstance(value, str):
                    raise ValueError('Custody timestamps must be ISO 8601 text')
                try:
                    timestamps.append(datetime.fromisoformat(value.replace('Z', '+00:00')))
                except ValueError as error:
                    raise ValueError('Custody timestamps must be valid ISO 8601 datetimes') from error
            try:
                if timestamps != sorted(timestamps):
                    raise ValueError('Custody entries must be chronological')
            except TypeError as error:
                raise ValueError('Custody timestamps must use consistent timezone formats') from error
            if timestamps[0].date() < _date_value(fields['collected_at']):
                raise ValueError('Custody cannot begin before collection')
    elif not content.paragraphs and not content.messages:
        raise ValueError(f'{kind} requires narrative paragraphs or statement entries')


def record_presentation(content, category, kind):
    title, required = RECORD_TYPES[category, kind]
    fields = content.get('fields', [])
    aliases = {'patient': 'patient_id', 'interviewee': 'interviewee_id', 'witness': 'witness_id',
               'involved_person': 'involved_person_id'}
    keyed = {aliases.get(field_key(field['label']), field_key(field['label'])): field for field in fields}
    groups = [dict(title=heading, fields=[keyed[key] for key in keys if key in keyed], wide=wide)
              for heading, keys, wide in RECORD_GROUPS[kind]]
    additional = [field for key, field in keyed.items() if key not in required]
    if additional:
        groups.append(dict(title='Additional details', fields=additional, wide=False))
    narrative_heading = ('Clinical narrative' if category == 'medical' else 'Incident narrative' if category == 'legal'
                         else 'Statement' if kind in {'interview_record', 'witness_statement'} else 'Activity notes')
    return dict(kind=kind, heading=title, groups=groups, narrative_heading=narrative_heading,
                tables=content.get('tables', []), paragraphs=content.get('paragraphs', []),
                messages=content.get('messages', []))
