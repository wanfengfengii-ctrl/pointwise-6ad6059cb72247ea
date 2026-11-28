from handover.local_runtime import text_field
from speech.pending import find_pending_for_session
from speech.receipts import list_receipts
from walk.invocations import load_active_chain
from walk.remaining import compute_remaining
from walk.sessions import load_session


def get_live_state(db, *, session):
    active_session = load_session(db, text_field(session, 'session'))
    chain = load_active_chain(db, session)
    remaining = compute_remaining(db, active_session, chain=chain)
    return {
        'session': session,
        'edition': active_session.edition,
        'current': remaining.current.invocation,
        'chain': [frame.as_result() for frame in chain],
        'next': remaining.as_result(),
        'pending': [claim.as_result() for claim in find_pending_for_session(db, session)],
        'spoken': [receipt.as_result() for receipt in list_receipts(db, session)],
        'closed': active_session.closed_at is not None,
    }
