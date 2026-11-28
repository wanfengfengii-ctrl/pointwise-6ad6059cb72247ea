import argparse
import inspect
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from editions.freeze import freeze_revision
from editions.pairing import pair_editions
from editions.preview import preview_revision
from editions.switches import switch_edition
from handover.closeout import close_session
from handover.live_view import get_live_state
from handover.local_runtime import Fault, LocalRuntime
from handover.lookup import lookup_closeout
from scripts.revisions import edit_revision
from speech.claims import claim_prompt
from speech.utterances import speak_claim
from walk.advance import advance_session
from walk.paired import choose_side
from walk.sessions import open_paired_session, open_session


def open_any(db, seq, *, request, edition=None, pair=None):
    if (edition is None) == (pair is None):
        raise Fault('invalid_input', 'Supply exactly one edition or pair.', 400)
    if pair is not None:
        return open_paired_session(db, seq, pair=pair, request=request)
    return open_session(db, seq, edition=edition, request=request)


_OPERATIONS = {
    'edit': (edit_revision, True),
    'preview': (preview_revision, False),
    'freeze': (freeze_revision, True),
    'pair': (pair_editions, True),
    'open': (open_any, True),
    'advance': (advance_session, True),
    'claim': (claim_prompt, True),
    'speak': (speak_claim, True),
    'choose': (choose_side, True),
    'switch': (switch_edition, True),
    'state': (get_live_state, False),
    'close': (close_session, True),
    'lookup': (lookup_closeout, False),
}
_MAX_BODY = 1024 * 1024


def dispatch_request(runtime, operation, arguments):
    if operation not in _OPERATIONS:
        raise Fault('unknown_operation', 'Unknown HTTP operation.', 404)
    if not isinstance(arguments, dict):
        raise Fault('invalid_input', 'The request body must be an object.', 400)
    handler, changes = _OPERATIONS[operation]
    injected = (None, 0) if changes else (None,)
    try:
        inspect.signature(handler).bind(*injected, **arguments)
    except TypeError as error:
        raise Fault('invalid_input', str(error), 400) from error
    if changes:
        return runtime.execute(handler, **arguments)
    return runtime.read(handler, **arguments)


def _unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('Duplicate JSON field.')
        value[key] = item
    return value


def _invalid_constant(value):
    raise ValueError(f'{value} is not a JSON value.')


class JsonRequestHandler(BaseHTTPRequestHandler):
    def _send(self, status, value, *, allow=None):
        raw = json.dumps(value, separators=(',', ':')).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        if allow is not None:
            self.send_header('Allow', allow)
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self):
        try:
            length = int(self.headers.get('Content-Length', ''))
        except ValueError as error:
            raise Fault('invalid_input', 'A valid Content-Length is required.', 400) from error
        if length < 1 or length > _MAX_BODY:
            raise Fault('invalid_input', 'Send a JSON body of at most 1 MiB.', 400)
        try:
            raw = self.rfile.read(length).decode('utf-8')
            return json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
        except (ValueError, RecursionError) as error:
            raise Fault('invalid_input', 'Send valid UTF-8 JSON with unique fields.', 400) from error

    def do_POST(self):
        try:
            arguments = self._read_json()
            result = dispatch_request(self.server.runtime, self.path.removeprefix('/'), arguments)
        except Fault as error:
            self._send(error.status, {'ok': False, 'error': {'code': error.code, 'message': error.message}})
        except sqlite3.Error as error:
            self.log_error('SQLite failed: %s', error)
            self._send(500, {'ok': False, 'error': {'code': 'storage_error', 'message': 'The operation could not be stored or read.'}})
        else:
            self._send(200, {'ok': True, 'result': result})

    def do_GET(self):
        self._send(405, {'ok': False, 'error': {'code': 'method_not_allowed', 'message': 'Use POST.'}}, allow='POST')

    def log_request(self, code='-', size='-'):
        pass


def make_server(runtime, port=0):
    server = ThreadingHTTPServer(('127.0.0.1', port), JsonRequestHandler)
    server.runtime = runtime
    return server


def serve_local(runtime, port=8000):
    with make_server(runtime, port) as server:
        print(f'Listening on http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


def main():
    parser = argparse.ArgumentParser(description='Run the local gallery guide service.')
    subcommands = parser.add_subparsers(dest='command', required=True)
    serve = subcommands.add_parser('serve')
    serve.add_argument('--db', required=True)
    serve.add_argument('--port', type=int, default=8000)
    arguments = parser.parse_args()
    serve_local(LocalRuntime(arguments.db), arguments.port)


if __name__ == '__main__':
    main()
