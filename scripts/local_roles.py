import argparse
import json
import time
from pathlib import Path

from synthetic_agents.workflow import Config, run


class LocalRoles:
    def __init__(self, directory):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self.sequence = max((int(p.name.split('_')[0]) for p in directory.glob('*.request.json')), default=0)

    def with_structured_output(self, schema):
        parent = self

        class Invocation:
            def invoke(self, messages):
                parent.sequence += 1
                stem = parent.directory / f'{parent.sequence:03d}_{schema.__name__}'
                request = {'schema': schema.model_json_schema(), 'messages': messages}
                stem.with_suffix('.request.json').write_text(json.dumps(request, indent=2))
                print(f'Awaiting local {schema.__name__}: {stem}', flush=True)
                response = stem.with_suffix('.response.json')
                while not response.exists():
                    time.sleep(.2)
                return schema.model_validate_json(response.read_text())

        return Invocation()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prd', type=Path, default=Path('docs/PRD.md'))
    args = parser.parse_args()
    result = run(args.prd.read_text(), LocalRoles(Path('tmp/roles')), Config(max_context_chars=200000, execution_evidence=Path('memory/execution_evidence.txt')))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
