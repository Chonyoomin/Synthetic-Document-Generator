import json
from collections import defaultdict, deque

from synthdoc.routing import Result


def report(passed=True):
    return {'criteria':[{'name':name,'passed':passed,'evidence':'Paragraph 1',
                         'issue':'' if passed else 'Repair the ending in paragraph 1'}
                        for name in ('request_compliance','consistency','completeness','repetition')]}


class FakeBackend:
    name='fixture'

    def __init__(self):
        self.responses=defaultdict(deque)
        self.calls=[]
        self.usage={'input_tokens':20,'output_tokens':30,'total_tokens':50}

    def invoke(self,spec,effort,schema,messages,output_tokens):
        payload=json.loads(messages[-1]['content'])
        self.calls.append(dict(model=spec.model,effort=effort,schema=schema.__name__,payload=payload,output_tokens=output_tokens))
        if self.responses[schema.__name__]:
            response=self.responses[schema.__name__].popleft()
            if isinstance(response,Exception):
                raise response
            return Result(response,self.usage)
        if schema.__name__=='Plan':
            data=dict(brief='Follow the explicit request',constraints=[],complexity='simple',clarification='')
        elif schema.__name__=='Content':
            request=payload['request']
            identity=payload.get('identity',{}).get('name','Jordan Reed')
            words=(identity+' '+' '.join(f'word{i}' for i in range(request['target_words']))).split()[:request['target_words']]
            data=dict(title='Community record',paragraphs=[' '.join(words)],refusal='')
        else:
            data=report()
        return Result(data,self.usage)
