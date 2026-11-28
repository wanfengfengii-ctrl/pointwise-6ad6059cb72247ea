from dataclasses import dataclass

from editions.freeze import load_edition
from handover.local_runtime import Fault, record_request, replay_request, text_field
from walk.invocations import create_root


SESSION_SCHEMA = '''
CREATE TABLE IF NOT EXISTS sessions (
    session TEXT PRIMARY KEY,
    edition TEXT REFERENCES editions(edition),
    pair TEXT REFERENCES pairs(pair),
    side TEXT,
    opened_at INTEGER NOT NULL UNIQUE,
    closed_at INTEGER,
    CHECK ((pair IS NULL AND side IS NULL) OR (pair IS NOT NULL AND side IN ('A', 'B')))
);
'''


@dataclass(frozen=True)
class Session:
    session: str
    edition: str | None
    opened_at: int
    closed_at: int | None
    pair: str | None = None
    side: str | None = None


def load_session(db, session):
    row = db.execute('SELECT * FROM sessions WHERE session = ?', (session,)).fetchone()
    if row is None:
        raise Fault('unknown_session', 'Unknown session.', 404)
    return Session(row['session'], row['edition'], row['opened_at'], row['closed_at'], row['pair'], row['side'])


def open_session(db, seq, *, edition, request):
    from walk.remaining import compute_remaining

    text_field(edition, 'edition')
    text_field(request, 'request')
    arguments = {'edition': edition}
    previous = replay_request(db, 'open', '', request, arguments)
    if previous is not None:
        return previous

    frozen = load_edition(db, edition)
    number = seq.take()
    session = f's{number}'
    db.execute('INSERT INTO sessions (session, edition, opened_at) VALUES (?, ?, ?)', (session, edition, number))
    invocation = create_root(db, number, session, frozen.entry)
    remaining = compute_remaining(db, load_session(db, session), edition=frozen)
    result = {'session': session, 'edition': edition, 'invocation': invocation, 'next': remaining.as_result()}
    record_request(db, 'open', '', request, arguments, result)
    return result


def open_paired_session(db, seq, *, pair, request):
    from editions.pairing import load_pair

    text_field(pair, 'pair')
    text_field(request, 'request')
    arguments = {'pair': pair}
    previous = replay_request(db, 'open', '', request, arguments)
    if previous is not None:
        return previous

    load_pair(db, pair)
    number = seq.take()
    session = f's{number}'
    db.execute('INSERT INTO sessions (session, edition, opened_at, pair, side) VALUES (?, NULL, ?, ?, NULL)',
               (session, number, pair))
    result = {
        'session': session, 'pair': pair, 'edition': None, 'invocation': None,
        'next': {'action': 'claim', 'invocation': None},
    }
    record_request(db, 'open', '', request, arguments, result)
    return result


def set_current_edition(db, session, edition):
    db.execute('UPDATE sessions SET edition = ? WHERE session = ?', (edition, session))


def set_side(db, session, side, edition):
    db.execute('UPDATE sessions SET side = ?, edition = ? WHERE session = ?', (side, edition, session))


def mark_session_closed(db, session, seq):
    db.execute('UPDATE sessions SET closed_at = ? WHERE session = ?', (seq, session))
