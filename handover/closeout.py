import json

from handover.local_runtime import Fault, text_field
from handover.transcript import build_transcript
from speech.common import find_pending_common
from speech.pending import find_pending_for_session
from walk.remaining import compute_remaining
from walk.sessions import load_session, mark_session_closed


CLOSEOUT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS closeouts (
    album TEXT PRIMARY KEY,
    session TEXT NOT NULL UNIQUE REFERENCES sessions(session),
    result TEXT NOT NULL
);
'''


def load_closeout(db, album):
    row = db.execute('SELECT result FROM closeouts WHERE album = ?', (album,)).fetchone()
    if row is None:
        raise Fault('unknown_album', 'Unknown closeout album.', 404)
    return json.loads(row['result'])


def close_session(db, seq, *, session):
    active_session = load_session(db, text_field(session, 'session'))
    existing = db.execute('SELECT album FROM closeouts WHERE session = ?', (session,)).fetchone()
    if existing is not None:
        return load_closeout(db, existing['album'])

    if active_session.edition is None:
        raise Fault('not_ready_to_close', 'Choose a side and finish its route before closing.')
    remaining = compute_remaining(db, active_session)
    if remaining.action != 'done' or find_pending_for_session(db, session) or find_pending_common(db, session):
        raise Fault('not_ready_to_close', 'Finish the route and speak all pending claims before closing.')
    number = seq.take()
    album = f'a{number}'
    result = {
        'album': album, 'session': session, 'edition': active_session.edition,
        'closed_at': number, 'transcript': build_transcript(db, session, active_session.side),
    }
    db.execute('INSERT INTO closeouts (album, session, result) VALUES (?, ?, ?)', (album, session, json.dumps(result)))
    mark_session_closed(db, session, number)
    return result
