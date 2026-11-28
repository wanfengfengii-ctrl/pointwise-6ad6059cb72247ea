import json

from editions.compatibility import assess_switch
from editions.freeze import load_edition
from handover.local_runtime import Fault, text_field
from speech.pending import (
    clear_direct_continuations, find_pending_for_session, list_direct_continuations, store_direct_continuation,
)
from walk.invocations import load_active_chain, rebase_invocations
from walk.remaining import compute_remaining
from walk.sessions import load_session, set_current_edition


SWITCH_SCHEMA = '''
CREATE TABLE IF NOT EXISTS switches (
    accepted INTEGER PRIMARY KEY,
    session TEXT NOT NULL REFERENCES sessions(session),
    request TEXT NOT NULL,
    edition TEXT NOT NULL REFERENCES editions(edition),
    result TEXT NOT NULL,
    UNIQUE (session, request)
);
'''


def load_switch_result(db, session, request, edition):
    row = db.execute('SELECT edition, result FROM switches WHERE session = ? AND request = ?', (session, request)).fetchone()
    if row is None:
        return None
    if row['edition'] != edition:
        raise Fault('request_conflict', 'The switch request already names a different edition.')
    return json.loads(row['result'])


def switch_edition(db, seq, *, session, edition, request):
    text_field(session, 'session')
    text_field(edition, 'edition')
    text_field(request, 'request')
    active_session = load_session(db, session)
    replay = load_switch_result(db, session, request, edition)
    if replay is not None:
        return replay
    if active_session.closed_at is not None:
        raise Fault('session_closed', 'This session is closed.')
    if active_session.pair is not None:
        raise Fault('invalid_action', 'A paired session chooses its route with /choose, not /switch.')

    previous = load_edition(db, active_session.edition)
    candidate = load_edition(db, edition)
    chain = load_active_chain(db, session)
    pending = find_pending_for_session(db, session)
    existing = list_direct_continuations(db, session, previous.edition)
    decision = assess_switch(previous, candidate, chain, pending, existing)

    rebase_invocations(db, decision.frames)
    set_current_edition(db, session, decision.edition)
    clear_direct_continuations(db, session)
    for link in decision.claims:
        store_direct_continuation(db, session, decision.edition, link)
    remaining = compute_remaining(db, load_session(db, session), edition=candidate)
    number = seq.take()
    result = {
        'session': session, 'previous': previous.edition, 'edition': decision.edition,
        'accepted': number, 'continuations': [link.as_result() for link in decision.claims],
        'next': remaining.as_result(),
    }
    db.execute(
        'INSERT INTO switches (accepted, session, request, edition, result) VALUES (?, ?, ?, ?, ?)',
        (number, session, request, edition, json.dumps(result)),
    )
    return result
