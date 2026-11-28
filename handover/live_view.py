from handover.local_runtime import text_field
from speech.common import find_pending_common, list_common_receipts
from speech.pending import find_pending_for_session
from speech.receipts import list_receipts
from walk.invocations import load_active_chain
from walk.paired import paired_next
from walk.remaining import compute_remaining
from walk.sessions import load_session


def get_live_state(db, *, session):
    active_session = load_session(db, text_field(session, 'session'))
    if active_session.pair is not None:
        return _paired_state(db, active_session)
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


def _paired_state(db, active_session):
    session = active_session.session
    pending = [claim.as_result() for claim in find_pending_for_session(db, session)]
    pending += [claim.as_result() for claim in find_pending_common(db, session)]
    pending.sort(key=lambda claim: claim['reserved_at'])
    spoken = [receipt.as_result() for receipt in list_receipts(db, session)]
    spoken += [receipt.as_result() for receipt in list_common_receipts(db, session)]
    spoken.sort(key=lambda receipt: receipt['spoken_at'])
    if active_session.side is None:
        return {
            'session': session, 'pair': active_session.pair, 'side': None,
            'edition': None, 'current': None, 'chain': [],
            'next': paired_next(db, active_session),
            'pending': pending, 'spoken': spoken,
            'closed': active_session.closed_at is not None,
        }
    chain = load_active_chain(db, session)
    remaining = compute_remaining(db, active_session, chain=chain)
    return {
        'session': session, 'pair': active_session.pair, 'side': active_session.side,
        'edition': active_session.edition, 'current': remaining.current.invocation,
        'chain': [frame.as_result() for frame in chain],
        'next': remaining.as_result(),
        'pending': pending, 'spoken': spoken,
        'closed': active_session.closed_at is not None,
    }
