from handover.local_runtime import Fault, text_field
from speech.pending import load_claim, mark_spoken
from speech.receipts import find_receipt, store_receipt
from walk.invocations import load_active_chain
from walk.sessions import load_session


def speak_claim(db, seq, *, session, claim):
    text_field(session, 'session')
    text_field(claim, 'claim')
    active_session = load_session(db, session)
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
    mark_spoken(db, claim, seq)
    return first.as_result()
