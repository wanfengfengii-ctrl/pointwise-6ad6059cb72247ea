from handover.local_runtime import Fault
from scripts.sections import find_step
from speech.common import pending_common_for
from speech.pending import find_pending_for_invocation
from walk.invocations import finish_invocation, load_invocation


def return_to_parent(db, seq, session, edition, remaining, invocation):
    child = load_invocation(db, session.session, invocation)
    if child.invocation != remaining.current.invocation or child.returned_at is not None or child.parent is None:
        raise Fault('invalid_action', 'Only the current child invocation can return.')
    if find_pending_for_invocation(db, session.session, child.invocation) \
            or pending_common_for(db, session.session, child.invocation):
        raise Fault('pending_speech', 'Speak this invocation\'s pending claims before returning.')
    if remaining.action != 'return':
        raise Fault('invalid_action', 'The current invocation has remaining route steps.')

    parent = load_invocation(db, session.session, child.parent)
    anchor = child.return_to
    if anchor is None or anchor.section != parent.section:
        raise RuntimeError('The return anchor must belong to the actual parent.')
    section = edition.sections[parent.section]
    cursor = len(section.steps) if anchor.step is None else find_step(section, anchor.step)
    if cursor is None:
        raise RuntimeError('The current edition lost an approved return anchor.')
    finish_invocation(db, seq, child, cursor)
    return child.invocation
