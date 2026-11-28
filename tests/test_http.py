import argparse
import json
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from handover.http_api import make_server
from handover.local_runtime import LocalRuntime
from tests import ROOT


@contextmanager
def running_server(path):
    with make_server(LocalRuntime(path)) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            thread.join()


class Client:
    def __init__(self, url, prefix):
        self.url = url
        self.prefix = prefix
        self.counter = 0

    def _request(self, operation, fields):
        request = Request(f'{self.url}/{operation}', data=json.dumps(fields).encode('utf-8'),
                          headers={'Content-Type': 'application/json'}, method='POST')
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            with error:
                return error.code, json.load(error)

    def post(self, operation, **fields):
        status, body = self._request(operation, fields)
        if status != 200 or not body['ok']:
            raise AssertionError(f'{operation} failed with {status}: {body}')
        return body['result']

    def reject(self, operation, status, code, **fields):
        observed_status, body = self._request(operation, fields)
        if observed_status != status or body.get('ok') is not False or body['error']['code'] != code:
            raise AssertionError(f'{operation} returned {observed_status}: {body}')

    def next_request(self):
        self.counter += 1
        return f'{self.prefix}-{self.counter}'

    def advance(self, session, invocation, action):
        return self.post('advance', session=session, invocation=invocation, action=action, request=self.next_request())

    def claim(self, session, invocation):
        return self.post('claim', session=session, invocation=invocation, request=self.next_request())

    def speak(self, session, claim):
        return self.post('speak', session=session, claim=claim['claim'])


def run_day(config_path):
    config_path = config_path.resolve()
    config = json.loads(config_path.read_text(encoding='utf-8'))
    source = json.loads((config_path.parent / config['sample']).read_text(encoding='utf-8'))
    expected = [
        ['Y1', 'T', 'A', '旧短例'],
        ['X1', 'R', 'B', '新附讲'],
        ['X1', 'Q', 'A', '旧原话\n请看左岸。 '],
        ['M', 'N', 'B', '新提示'],
        ['X2', 'Q', 'B', '二次原话'],
        ['Y2', 'T', 'B', '新版短例'],
        ['X2', 'R', 'B', '新附讲'],
    ]
    check = unittest.TestCase()
    with tempfile.TemporaryDirectory() as directory:
        db = Path(directory) / 'guide.sqlite3'
        with running_server(db) as url:
            client = Client(url, config['request_prefix'])
            editions = {}
            for label, document in source.items():
                revision = client.post('edit', **document)['revision']
                trial = client.post('preview', revision=revision)
                check.assertEqual(trial['actions'][0]['step'], 'a')
                editions[label] = client.post('freeze', revision=revision)['edition']

            opened = client.post('open', edition=editions['A'], request=client.next_request())
            session, m = opened['session'], opened['invocation']
            x = client.advance(session, m, 'enter')['entered']
            y = client.advance(session, x, 'enter')['entered']
            receipts = [client.speak(session, client.claim(session, y))]
            client.advance(session, y, 'return')
            old_q = client.claim(session, x)
            check.assertEqual(client.post('state', session=session)['pending'], [old_q])
            switched = client.post('switch', session=session, edition=editions['B'], request=client.next_request())
            check.assertEqual(switched['continuations'], [{'claim': old_q['claim'], 'invocation': m, 'step': 'main-q'}])
            receipts.append(client.speak(session, client.claim(session, x)))
            client.reject('advance', 409, 'pending_speech', session=session, invocation=x,
                          request=client.next_request(), action='return')
            receipts.append(client.speak(session, old_q))
            check.assertEqual(client.advance(session, x, 'return')['next']['step'], 'n')
            receipts.append(client.speak(session, client.claim(session, m)))
            x2 = client.advance(session, m, 'enter')['entered']
            receipts.append(client.speak(session, client.claim(session, x2)))
            y2 = client.advance(session, x2, 'enter')['entered']
            receipts.append(client.speak(session, client.claim(session, y2)))
            client.advance(session, y2, 'return')
            receipts.append(client.speak(session, client.claim(session, x2)))
            client.advance(session, x2, 'return')
            check.assertEqual(client.speak(session, old_q), receipts[2])
            check.assertLess(receipts[2]['spoken_at'], receipts[4]['spoken_at'])
            live = client.post('state', session=session)
            check.assertEqual(live['next']['action'], 'done')
            check.assertEqual(live['pending'], [])
            check.assertEqual(live['spoken'], receipts)
            album = client.post('close', session=session)

        with running_server(db) as url:
            client = Client(url, config['request_prefix'])
            readback = client.post('lookup', album=album['album'])
            check.assertEqual(readback, album)
            check.assertEqual(client.post('close', session=session), album)
            check.assertEqual(readback['transcript'], receipts)
            client.reject('lookup', 404, 'unknown_album', album='a-missing')

    names = {m: 'M', x: 'X1', y: 'Y1', x2: 'X2', y2: 'Y2'}
    versions = {edition: label for label, edition in editions.items()}

    def summarize(rows):
        return [[names[row['invocation']], row['cue'], versions[row['edition']], row['text']] for row in rows]

    actual = summarize(live['spoken'])
    downstream = summarize(readback['transcript'])
    check.assertEqual(actual, expected)
    check.assertEqual(downstream, expected)
    return {
        'case_id': 'v6',
        'input': {'drafts': source, 'events': ['a', 'y', 'speak T', 'return Y1', 'claim Q', 'switch B',
                                              'speak R', 'reject early X1 return', 'speak Q', 'return X1',
                                              'speak N', 'b', 'speak Q', 'y', 'speak T', 'return Y2',
                                              'speak R', 'return X2', 'close', 'restart', 'lookup']},
        'expected': expected,
        'actual': actual,
        'downstream_expected': expected,
        'downstream_actual': downstream,
        'code_paths': ['editions/switches.py', 'editions/continuation.py', 'walk/remaining.py',
                       'walk/returns.py', 'speech/utterances.py', 'handover/closeout.py', 'handover/lookup.py'],
        'oracle': '按样例调用位和实讲请求手列七行，a 后跳过主讲 Q，b 独立领 Q，重启按原册号读回。',
    }


class HttpTests(unittest.TestCase):
    def test_demo_and_restart(self):
        run_day(ROOT / 'run.json')

    def test_bad_json_and_conflicting_open_leave_state_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            with running_server(Path(directory) / 'guide.sqlite3') as url:
                client = Client(url, 'http-errors')
                client.reject('edit', 400, 'invalid_input', script='river', entry='M', sections=None)
                rev = client.post('edit', script='river', entry='M', sections=[{'id': 'M', 'steps': []}])['revision']
                edition = client.post('freeze', revision=rev)['edition']
                opened = client.post('open', edition=edition, request='opening')
                client.reject('open', 409, 'request_conflict', edition='e-other', request='opening')
                self.assertEqual(client.post('open', edition=edition, request='opening'), opened)
                self.assertEqual(client.post('state', session=opened['session'])['next']['action'], 'done')
                client.reject('state', 404, 'unknown_session', session='s-missing')
                malformed = Request(f'{url}/edit', data=b'{"script":"a","script":"b"}', method='POST')
                with self.assertRaises(HTTPError) as caught:
                    urlopen(malformed, timeout=5)
                with caught.exception as response:
                    self.assertEqual(response.code, 400)
                    self.assertEqual(json.load(response)['error']['code'], 'invalid_input')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Run the guide desk HTTP demonstration.')
    parser.add_argument('--demo', type=Path, required=True)
    args = parser.parse_args()
    print('POINTWISE_SCENARIO ' + json.dumps(run_day(args.demo), ensure_ascii=False, separators=(',', ':')))
