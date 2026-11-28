import json
import sqlite3
from contextlib import closing
from pathlib import Path


class Fault(Exception):
    def __init__(self, code, message, status=409):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def text_field(value, field):
    if not isinstance(value, str) or not value:
        raise Fault('invalid_input', f'{field} must be a nonempty string.', 400)
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise Fault('invalid_input', f'{field} must contain valid Unicode.', 400) from error
    return value


_RUNTIME_SCHEMA = '''
CREATE TABLE IF NOT EXISTS service_sequence (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    next_value INTEGER NOT NULL CHECK (next_value > 0)
);
INSERT OR IGNORE INTO service_sequence (singleton, next_value) VALUES (1, 1);
CREATE TABLE IF NOT EXISTS requests (
    operation TEXT NOT NULL,
    scope TEXT NOT NULL,
    request TEXT NOT NULL,
    arguments TEXT NOT NULL,
    result TEXT NOT NULL,
    PRIMARY KEY (operation, scope, request)
);
'''


def _connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_database(path):
    from editions.freeze import EDITION_SCHEMA
    from editions.pairing import PAIR_SCHEMA
    from editions.switches import SWITCH_SCHEMA
    from handover.closeout import CLOSEOUT_SCHEMA
    from scripts.draft_store import DRAFT_SCHEMA
    from speech.common import COMMON_SCHEMA
    from speech.pending import CLAIM_SCHEMA
    from speech.receipts import RECEIPT_SCHEMA
    from walk.invocations import INVOCATION_SCHEMA
    from walk.paired import CHOICE_SCHEMA
    from walk.sessions import SESSION_SCHEMA

    schemas = (
        _RUNTIME_SCHEMA, DRAFT_SCHEMA, EDITION_SCHEMA, PAIR_SCHEMA, SESSION_SCHEMA, INVOCATION_SCHEMA,
        CLAIM_SCHEMA, RECEIPT_SCHEMA, COMMON_SCHEMA, CHOICE_SCHEMA, SWITCH_SCHEMA, CLOSEOUT_SCHEMA,
    )
    with closing(_connect(path)) as db, db:
        db.executescript('BEGIN IMMEDIATE;\n' + '\n'.join(schemas) + '\nCOMMIT;')
        _upgrade_sessions(db)


def _upgrade_sessions(db):
    """Rebuild a pre-pair sessions table so an unselected edition may be NULL."""
    info = db.execute('PRAGMA table_info(sessions)').fetchall()
    columns = {row['name']: row for row in info}
    edition = columns.get('edition')
    if 'pair' in columns and 'side' in columns and (edition is None or not edition['notnull']):
        return
    from walk.sessions import SESSION_SCHEMA

    db.execute('PRAGMA foreign_keys = OFF')
    try:
        db.executescript(
            'BEGIN IMMEDIATE;\n'
            + SESSION_SCHEMA.replace('sessions (', 'sessions_upgraded (', 1)
            + '''
INSERT INTO sessions_upgraded (session, edition, pair, side, opened_at, closed_at)
    SELECT session, edition, NULL, NULL, opened_at, closed_at FROM sessions;
DROP TABLE sessions;
ALTER TABLE sessions_upgraded RENAME TO sessions;
COMMIT;'''
        )
    finally:
        db.execute('PRAGMA foreign_keys = ON')

def replay_request(db, operation, scope, request, arguments):
    row = db.execute(
        'SELECT arguments, result FROM requests WHERE operation = ? AND scope = ? AND request = ?',
        (operation, scope, request),
    ).fetchone()
    if row is None:
        return None
    if json.loads(row['arguments']) != arguments:
        raise Fault('request_conflict', 'The request already has different arguments.')
    return json.loads(row['result'])


def record_request(db, operation, scope, request, arguments, result):
    db.execute(
        'INSERT INTO requests (operation, scope, request, arguments, result) VALUES (?, ?, ?, ?, ?)',
        (operation, scope, request, json.dumps(arguments), json.dumps(result)),
    )


class Sequence(int):
    """An int-like receipt number that can also reserve extra consecutive numbers."""

    def __new__(cls, value):
        instance = super().__new__(cls, value)
        instance.used = 0
        return instance

    def take(self):
        value = int(self) + self.used
        self.used += 1
        return value


class LocalRuntime:
    def __init__(self, path):
        self.path = Path(path)
        initialize_database(self.path)

    def execute(self, operation, **arguments):
        with closing(_connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            start = db.execute('SELECT next_value FROM service_sequence WHERE singleton = 1').fetchone()[0]
            seq = Sequence(start)
            result = operation(db, seq, **arguments)
            if db.total_changes:
                db.execute('UPDATE service_sequence SET next_value = ? WHERE singleton = 1',
                           (int(seq) + max(1, seq.used),))
            return result

    def read(self, operation, **arguments):
        with closing(_connect(self.path)) as db, db:
            db.execute('PRAGMA query_only = ON')
            db.execute('BEGIN')
            return operation(db, **arguments)
