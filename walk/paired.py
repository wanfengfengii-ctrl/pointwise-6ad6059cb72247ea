import json
from dataclasses import dataclass

from editions.freeze import load_edition
from editions.pairing import load_pair
from handover.local_runtime import Fault, text_field
from scripts.references import anchor_after_call
from scripts.sections import find_step
from speech.common import (
    bind_common_invocation, find_pending_common, list_common_claims,
)
from walk.invocations import (
    create_root, enter_child, finish_invocation, load_invocation, write_cursor,
)
from walk.sessions import load_session


CHOICE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS choices (
    session TEXT PRIMARY KEY REFERENCES sessions(session),
    request TEXT NOT NULL,
    side TEXT NOT NULL,
    result TEXT NOT NULL,
    UNIQUE (session, request)
);
'''


@dataclass
class _Frame:
    invocation: str
    section: str


def reconstruct(db, seq, session, edition):
    """Rebuild the walk up to the last common claim that was actually reserved."""
    claims = list_common_claims(db, session.session)
    root = create_root(db, seq.take(), session.session, edition.entry)
    positions = {}
    if not claims:
        return root, positions

    target = claims[-1].index_no
    spoken_target = claims[-1].spoken_at is not None
    stack = [_Frame(root, edition.entry)]
    order = 0
    for action in edition.preview.actions:
        frame = stack[-1]
        section = edition.sections[frame.section]
        if action['action'] == 'enter':
            index = find_step(section, action['step'])
            step = section.steps[index]
            parent = load_invocation(db, session.session, frame.invocation)
            child = enter_child(db, seq.take(), parent, index, step, anchor_after_call(section, index))
            stack.append(_Frame(child, step.target))
        elif action['action'] == 'claim':
            index = find_step(section, action['step'])
            positions[order] = (frame.invocation, action['step'])
            if order == target:
                write_cursor(db, frame.invocation, index + 1 if spoken_target else index)
                return root, positions
            write_cursor(db, frame.invocation, index + 1)
            order += 1
        else:
            child = load_invocation(db, session.session, frame.invocation)
            anchor = child.return_to
            caller = edition.sections[anchor.section]
            cursor = len(caller.steps) if anchor.step is None else find_step(caller, anchor.step)
            finish_invocation(db, seq.take(), child, cursor)
            stack.pop()
    return root, positions


def choose_side(db, seq, *, session, request, side):
    text_field(session, 'session')
    text_field(request, 'request')
    text_field(side, 'side')
    active = load_session(db, session)
    if side not in ('A', 'B'):
        raise Fault('invalid_input', 'side must be A or B.', 400)

    row = db.execute('SELECT side, result FROM choices WHERE session = ? AND request = ?', (session, request)).fetchone()
    if row is not None:
        if row['side'] != side:
            raise Fault('request_conflict', 'This choose request already names another side.')
        return json.loads(row['result'])
    if active.closed_at is not None:
        raise Fault('session_closed', 'This session is closed.')
    if active.pair is None:
        raise Fault('invalid_action', 'Only a paired session chooses a side.')
    if active.side is not None:
        raise Fault('invalid_action', 'This session has already chosen a side.')

    pair = load_pair(db, active.pair)
    edition = load_edition(db, pair.editions[side])
    _, positions = reconstruct(db, seq, active, edition)
    for claim in list_common_claims(db, active.session):
        if claim.index_no in positions:
            bind_common_invocation(db, claim.claim, *positions[claim.index_no])
    db.execute('UPDATE sessions SET side = ?, edition = ? WHERE session = ?', (side, edition.edition, session))
    result = {'session': session, 'pair': pair.pair, 'side': side, 'edition': edition.edition}
    db.execute('INSERT INTO choices (session, request, side, result) VALUES (?, ?, ?, ?)',
               (session, request, side, json.dumps(result)))
    return result


def paired_next(db, session):
    pair = load_pair(db, session.pair)
    if find_pending_common(db, session.session):
        return {'action': 'settle'}
    last = db.execute('SELECT max(index_no) AS last FROM common_claims WHERE session = ?',
                      (session.session,)).fetchone()
    following = 0 if last['last'] is None else last['last'] + 1
    if following < len(pair.pairs):
        return {'action': 'claim'}
    return {'action': 'choose'}


def ensure_walkable(session):
    if session.pair is not None and session.side is None:
        raise Fault('side_not_chosen', 'Choose a side before walking this paired session.')
