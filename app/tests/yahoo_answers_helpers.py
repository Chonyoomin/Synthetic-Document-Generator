from quora_helpers import QuoraBackend, quora_request


class YahooAnswersBackend(QuoraBackend):
    def __init__(self, update=None):
        def historical(data):
            forum=data['forum']
            forum.pop('qa')
            forum.update(platform='yahoo_answers',site_name='Yahoo Answers',published_at='2018-06-12T14:00:00+00:00',navigation=['Arts & Humanities','Books & Authors'],yahoo_answers=dict(best_answer_id='answer_one',answer_levels={'answer_one':4,'answer_two':3}))
            for index,message in enumerate(data['messages'],1):
                message['timestamp']=f'2018-06-12T14:0{index}:00+00:00'
            if update:
                update(data)
        super().__init__(historical)


def yahoo_answers_request(**updates):
    values=quora_request(platform='yahoo_answers',prompt='Create a Yahoo Answers question and answers page about arranging the reading-room folders.',captured_at='2018-06-12T14:10:00+00:00')
    values.update(updates)
    return values
