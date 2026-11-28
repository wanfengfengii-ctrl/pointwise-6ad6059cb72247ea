from handover.local_runtime import Fault, text_field
from speech.common import (
    find_common_receipt, load_common_claim, mark_common_spoken, store_common_receipt,
)
from speech.pending import load_claim, mark_spoken
from speech.receipts import find_receipt, store_receipt
from walk.invocations import load_active_chain
from walk.sessions import load_session


def _first_speech(db, seq, active_session, claim):
    row = db.execute('SELECT 1 FROM common_claims WHERE session = ? AND claim = ?',
                     (active_session.session, claim)).fetchone()
    if row is not None:
        original = load_common_claim(db, active_session.session, claim)
        first = find_common_receipt(db, active_session.session, claim)
        if first is not None:
            return first.as_result()
        if active_session.closed_at is not None:
            raise Fault('session_closed', 'This session is closed.')
        if original.invocation is not None:
            current = load_active_chain(db, active_session.session)[-1]
            if current.invocation != original.invocation:
                raise Fault('claim_not_current', 'First speech must occur on the invocation that holds the claim.')
        first = store_common_receipt(db, seq, original)
        mark_common_spoken(db, claim, first.spoken_at)
        return first.as_result()
    return None


def speak_claim(db, seq, *, session, claim):
    text_field(session, 'session')
    text_field(claim, 'claim')
    active_session = load_session(db, session)

    common = _first_speech(db, seq, active_session, claim)
    if common is not None:
        return common

    original = load_claim(db, session, claim)
    first = find_receipt(db, session, claim)
    if first is not None:
        return first.as_result()
    if active_session.closed_at is not None:
        raise Fault('session_closed', 'This session is closed.')

    current = load_active_chain(db, session)[-1]
    if current.invocation != original.invocation:
        raise Fault('claim_not_current', 'First speech must occur on the invocation that holds the claim.')
    first = store_receipt(db, seq, original)
    mark_spoken(db, claim, first.spoken_at)
    return first.as_result()
