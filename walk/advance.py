from editions.freeze import load_edition
from handover.local_runtime import Fault, record_request, replay_request, text_field
from walk.invocations import enter_child
from walk.remaining import compute_remaining
from walk.returns import return_to_parent
from walk.sessions import load_session


def load_advance_result(db, session, request, invocation, action):
    return replay_request(db, 'advance', session, request, {'invocation': invocation, 'action': action})


def advance_session(db, seq, *, session, invocation, request, action):
    text_field(session, 'session')
    text_field(invocation, 'invocation')
    text_field(request, 'request')
    text_field(action, 'action')
    active_session = load_session(db, session)
    replay = load_advance_result(db, session, request, invocation, action)
    if replay is not None:
        return replay
    if active_session.closed_at is not None:
        raise Fault('session_closed', 'This session is closed.')
    if action not in ('enter', 'return'):
        raise Fault('invalid_input', 'advance action must be enter or return.', 400)

    edition = load_edition(db, active_session.edition)
    remaining = compute_remaining(db, active_session, edition=edition)
    if action == 'enter':
        if remaining.action != 'enter' or remaining.current.invocation != invocation:
            raise Fault('invalid_action', 'There is no call to enter on this invocation now.')
        child = enter_child(db, seq, remaining.current, remaining.index, remaining.step, remaining.return_to)
        event = {'entered': child}
    else:
        event = {'returned': return_to_parent(db, seq, active_session, edition, remaining, invocation)}

    updated = compute_remaining(db, active_session, edition=edition)
    result = {
        'session': session, 'action': action, 'accepted': seq, **event,
        'invocation': updated.current.invocation, 'next': updated.as_result(),
    }
    arguments = {'invocation': invocation, 'action': action}
    record_request(db, 'advance', session, request, arguments, result)
    return result
