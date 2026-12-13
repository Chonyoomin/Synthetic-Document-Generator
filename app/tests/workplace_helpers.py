from chat_helpers import chat_content


def workplace_content(channel=False, workspace_field='Workspace'):
    content = chat_content()
    content['fields'].append(dict(label=workspace_field, value='Alder Archive Circle'))
    if channel:
        content['fields'].append(dict(label='Channel', value='reading-room'))
    return content
