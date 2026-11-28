from editions.freeze import load_edition
from handover.local_runtime import Fault, record_request, replay_request, text_field
from walk.invocations import enter_child
from walk.paired import ensure_walkable
from walk.remaining import compute_remaining
from walk.returns import return_to_parent
from walk.sessions import load_session


def load_advance_result(db, session, request, invocation, action):
    return replay_request(db, 'advance', session, request, {'invocation': invocation, 'action': action})


def advance_session(db, seq, *, session, invocation=None, request, action):
    text_field(session, 'session')
    text_field(request, 'request')
    text_field(action, 'action')
    active_session = load_session(db, session)
    if invocation is not None:
        text_field(invocation, 'invocation')
    ensure_walkable(active_session)
    sent_invocation = invocation
    replay = load_advance_result(db, session, request, sent_invocation, action)
    if replay is not None:
        return replay
    if active_session.closed_at is not None:
        raise Fault('session_closed', 'This session is closed.')
    if action not in ('enter', 'return'):
        raise Fault('invalid_input', 'advance action must be enter or return.', 400)

    edition = load_edition(db, active_session.edition)
    remaining = compute_remaining(db, active_session, edition=edition)
    if invocation is None:
        if action == 'enter':
            raise Fault('invalid_input', 'invocation is required to enter a call.', 400)
        invocation = remaining.current.invocation
    if action == 'enter':
        if remaining.action != 'enter' or remaining.current.invocation != invocation:
            raise Fault('invalid_action', 'There is no call to enter on this invocation now.')
        accepted = seq.take()
        child = enter_child(db, accepted, remaining.current, remaining.index, remaining.step, remaining.return_to)
        event = {'entered': child}
    else:
        accepted = seq.take()
        event = {'returned': return_to_parent(db, accepted, active_session, edition, remaining, invocation)}

    updated = compute_remaining(db, active_session, edition=edition)
    result = {
        'session': session, 'action': action, 'accepted': accepted, **event,
        'invocation': updated.current.invocation, 'next': updated.as_result(),
    }
    record_request(db, 'advance', session, request, {'invocation': sent_invocation, 'action': action}, result)
    return result
