from dataclasses import dataclass

from editions.freeze import load_edition
from scripts.cues import CueStep
from scripts.references import CallStep, ReturnAnchor, anchor_after_call
from speech.common import pending_common_for, spoken_common_at_position
from speech.pending import find_pending_for_invocation, is_direct_continuation_spoken, was_reserved
from walk.invocations import Invocation, load_active_chain


@dataclass(frozen=True)
class RemainingRoute:
    current: Invocation
    index: int
    action: str
    step: CueStep | CallStep | None = None
    return_to: ReturnAnchor | None = None

    def as_result(self):
        result = {'action': self.action, 'invocation': self.current.invocation, 'section': self.current.section}
        if isinstance(self.step, CueStep):
            result.update(step=self.step.id, cue=self.step.cue)
        elif isinstance(self.step, CallStep):
            result.update(step=self.step.id, target=self.step.target)
        if self.return_to is not None:
            result['return_to'] = self.return_to.as_result()
        return result


def compute_remaining(db, session, *, edition=None, chain=None):
    chain = load_active_chain(db, session.session) if chain is None else chain
    current = chain[-1]
    if session.closed_at is not None:
        return RemainingRoute(current, current.cursor, 'closed')

    edition = load_edition(db, session.edition) if edition is None else edition
    if pending_common_for(db, session.session, current.invocation):
        return RemainingRoute(current, current.cursor, 'settle')
    section = edition.sections[current.section]
    for index in range(current.cursor, len(section.steps)):
        step = section.steps[index]
        if isinstance(step, CallStep):
            return RemainingRoute(current, index, 'enter', step, anchor_after_call(section, index))
        identity = (session.session, edition.edition, current.invocation, step.id)
        if is_direct_continuation_spoken(db, *identity) or was_reserved(db, *identity):
            continue
        if spoken_common_at_position(db, session.session, current.invocation, step.id):
            continue
        return RemainingRoute(current, index, 'claim', step)
    end = len(section.steps)
    if find_pending_for_invocation(db, session.session, current.invocation) \
            or pending_common_for(db, session.session, current.invocation):
        return RemainingRoute(current, end, 'settle')
    if current.parent is not None:
        return RemainingRoute(current, end, 'return', return_to=current.return_to)
    return RemainingRoute(current, end, 'done')
