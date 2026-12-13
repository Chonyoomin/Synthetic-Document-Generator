from .contracts import Content
from .forum_addresses import forum_address
from .social_presentation import social_presentation
from .time_presentation import format_time


def forum_presentation(content, platform, time_context=None):
    parsed = Content.model_validate({key:value for key,value in content.items() if key not in {'identity','identities','scenario','chat_title','activity_plan'}})
    if parsed.forum is None or parsed.forum.platform != platform:
        raise ValueError('Forum page metadata must match the selected platform')
    forum = parsed.forum.model_dump()
    address = forum_address(platform, forum['site_name'], parsed.title, forum['context'], forum['host'], forum['path'])
    discussion = social_presentation(dict(content, social=dict(author=forum['author'],timestamp=forum['published_at'],context=forum['context'])), 'forum_thread', time_context=time_context)
    by_id = {item['message_id']:item for item in discussion['messages']}
    for item in discussion['messages']:
        item['parent_sender'] = by_id[item['parent_id']]['sender'] if item['parent_id'] else ''
    result = dict(site_name=forum['site_name'],host=address['host'],path=address['path'],navigation=forum['navigation'],
                section=forum['context'],author=discussion['author'],author_handle=discussion['handle'],
                published_at=forum['published_at'],published_time=format_time(forum['published_at'],time_context,'datetime') if time_context else forum['published_at'],
                messages=discussion['messages'],thread=discussion['thread'],sections=[],cards=[])
    if platform == 'yahoo_news_comments':
        result.update(news=parsed.forum.news.model_dump(),comment_count=len(discussion['messages']),root_count=len(discussion['roots']),reply_count=sum(bool(item['parent_id']) for item in discussion['messages']))
    if platform in {'quora','yahoo_answers'}:
        qa = parsed.forum.qa.model_dump() if platform == 'quora' else parsed.forum.yahoo_answers.model_dump()
        answers = []
        for item in discussion['messages']:
            if not item['parent_id']:
                if platform == 'quora':
                    item['credential'] = qa['answer_credentials'][item['message_id']]
                else:
                    item['level'] = qa['answer_levels'][item['message_id']]
                    item['best'] = qa['best_answer_id'] == item['message_id']
                item['replies'] = []
                answers.append(item)
            else:
                parent = item
                while parent['parent_id']:
                    parent = by_id[parent['parent_id']]
                parent['replies'].append(item)
        if platform == 'yahoo_answers':
            from .historical_forum import validate_historical_content
            validate_historical_content(content,time_context)
            for item in discussion['messages']:
                item['time'] = format_time(item['timestamp'],time_context,'datetime') if time_context else item['timestamp']
        result.update(qa=qa,answers=answers,answer_count=len(answers))
    return result
