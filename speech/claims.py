from handover.local_runtime import Fault, text_field
from speech.pending import find_claim_by_request, reserve_claim
from walk.invocations import write_cursor
from walk.remaining import compute_remaining
from walk.sessions import load_session


def claim_prompt(db, seq, *, session, invocation, request):
    text_field(session, 'session')
    text_field(invocation, 'invocation')
    text_field(request, 'request')
    active_session = load_session(db, session)
    old_claim = find_claim_by_request(db, session, request)
    if old_claim is not None:
        if old_claim.invocation != invocation:
            raise Fault('request_conflict', 'The claim request belongs to another invocation.')
        return old_claim.as_result()
    if active_session.closed_at is not None:
        raise Fault('session_closed', 'This session is closed.')

    remaining = compute_remaining(db, active_session)
    if remaining.action != 'claim' or remaining.current.invocation != invocation:
        raise Fault('claim_unavailable', 'There is no prompt to claim on this invocation now.')
    claim = reserve_claim(db, seq, active_session, remaining.current, remaining.step, request)
    write_cursor(db, invocation, remaining.index + 1)
    return claim.as_result()
