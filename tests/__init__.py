import itertools
import json
import tempfile
import unittest
from pathlib import Path

from handover.http_api import dispatch_request
from handover.local_runtime import Fault, LocalRuntime


ROOT = Path(__file__).resolve().parents[1]


def sample():
    return json.loads((ROOT / 'examples/day.json').read_text(encoding='utf-8'))


def cue(step, code, text):
    return {'id': step, 'kind': 'cue', 'cue': code, 'text': text}


def call(step, target):
    return {'id': step, 'kind': 'call', 'target': target}


def draft(**sections):
    return {
        'script': 'river', 'entry': 'M',
        'sections': [{'id': name, 'steps': steps} for name, steps in sections.items()],
    }


class ServiceCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'guide.sqlite3'
        self.runtime = LocalRuntime(self.path)
        self.requests = itertools.count(1)

    def restart(self):
        self.runtime = LocalRuntime(self.path)

    def request(self, operation, **fields):
        return dispatch_request(self.runtime, operation, fields)

    def rejected(self, code, operation, **fields):
        with self.assertRaises(Fault) as error:
            self.request(operation, **fields)
        self.assertEqual(error.exception.code, code)

    def count(self, table):
        queries = {
            'revisions': 'SELECT count(*) FROM revisions',
            'editions': 'SELECT count(*) FROM editions',
            'sessions': 'SELECT count(*) FROM sessions',
            'closeouts': 'SELECT count(*) FROM closeouts',
            'switches': 'SELECT count(*) FROM switches',
        }
        return self.runtime.read(lambda db: db.execute(queries[table]).fetchone()[0])

    def publication(self, document):
        revision = self.request('edit', **document)['revision']
        return self.request('freeze', revision=revision)['edition']

    def open_route(self, edition, request='open'):
        return self.request('open', edition=edition, request=request)

    def state(self, session):
        return self.request('state', session=session)

    def advance(self, session, action, invocation=None, request=None):
        if invocation is None:
            invocation = self.state(session)['current']
        if request is None:
            request = f'advance-{next(self.requests)}'
        return self.request('advance', session=session, invocation=invocation, request=request, action=action)

    def claim(self, session, invocation=None, request=None):
        if invocation is None:
            invocation = self.state(session)['current']
        if request is None:
            request = f'claim-{next(self.requests)}'
        return self.request('claim', session=session, invocation=invocation, request=request)

    def speak(self, session, claim):
        return self.request('speak', session=session, claim=claim['claim'])

    def drain(self, session):
        spoken = []
        for _ in range(100):
            state = self.state(session)
            action = state['next']['action']
            if action == 'done':
                return spoken
            if action in ('enter', 'return'):
                self.advance(session, action)
            elif action == 'claim':
                spoken.append(self.speak(session, self.claim(session)))
            elif action == 'settle':
                claim = next(item for item in state['pending'] if item['invocation'] == state['current'])
                spoken.append(self.speak(session, claim))
            else:
                self.fail(f'Unexpected next action {action}')
        self.fail('The sample did not reach the end of its route.')
