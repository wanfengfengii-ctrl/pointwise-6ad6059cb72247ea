from editions.pairing import load_pair
from handover.local_runtime import Fault, text_field
from speech.common import (
    find_common_claim_by_request, find_pending_common, next_common_index, reserve_common_claim,
)
from speech.pending import find_claim_by_request, reserve_claim
from walk.invocations import write_cursor
from walk.remaining import compute_remaining
from walk.sessions import load_session


def _claim_common(db, seq, active_session, *, request):
    pair = load_pair(db, active_session.pair)
    if find_pending_common(db, active_session.session):
        raise Fault('claim_unavailable', 'Speak the pending common claim before reserving another.')
    index = next_common_index(db, active_session.session, len(pair.pairs))
    if index is None:
        raise Fault('claim_unavailable', 'Every paired sentence has already been reserved.')
    source = pair.pairs[index]
    return reserve_common_claim(
        db, seq, active_session, pair, index, pair.texts[index], source, request,
    ).as_result()


def claim_prompt(db, seq, *, session, invocation=None, request):
    text_field(session, 'session')
    text_field(request, 'request')
    active_session = load_session(db, session)

    if active_session.pair is not None:
        common = find_common_claim_by_request(db, active_session.session, request)
        if common is not None:
            if invocation is not None:
                raise Fault('request_conflict', 'This claim request already reserved a common sentence.')
            return common.as_result()
        if active_session.closed_at is not None:
            raise Fault('session_closed', 'This session is closed.')
        if active_session.side is None:
            if invocation is not None:
                raise Fault('invalid_input', 'A paired claim must omit invocation before a side is chosen.', 400)
            return _claim_common(db, seq, active_session, request=request)
        text_field(invocation, 'invocation')
        old_claim = find_claim_by_request(db, session, request)
        if old_claim is not None:
            if old_claim.invocation != invocation:
                raise Fault('request_conflict', 'The claim request belongs to another invocation.')
            return old_claim.as_result()
        return _claim_walk(db, seq, active_session, invocation, request)

    text_field(invocation, 'invocation')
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


def _claim_walk(db, seq, active_session, invocation, request):
    remaining = compute_remaining(db, active_session)
    if remaining.action != 'claim' or remaining.current.invocation != invocation:
        raise Fault('claim_unavailable', 'There is no prompt to claim on this invocation now.')
    claim = reserve_claim(db, seq, active_session, remaining.current, remaining.step, request)
    write_cursor(db, invocation, remaining.index + 1)
    return claim.as_result()
