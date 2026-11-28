from dataclasses import dataclass

from handover.local_runtime import Fault
from scripts.cues import CueStep
from scripts.references import CallStep, ReturnAnchor, anchor_after_call
from scripts.sections import find_step


@dataclass(frozen=True)
class FrameContinuation:
    invocation: str
    cursor: int
    return_to: ReturnAnchor | None


@dataclass(frozen=True)
class DirectClaimContinuation:
    claim: str
    invocation: str
    step: str

    def as_result(self):
        return {'claim': self.claim, 'invocation': self.invocation, 'step': self.step}


def _step_identity(step):
    if isinstance(step, CueStep):
        return 'cue', step.cue
    return 'call', step.target


def _project_boundary(before, after, cursor):
    former = {step.id: (index, step) for index, step in enumerate(before.steps)}
    passed = []
    remaining = []
    for index, step in enumerate(after.steps):
        old = former.get(step.id)
        if old is None:
            continue
        old_index, old_step = old
        if _step_identity(old_step) != _step_identity(step):
            raise Fault('unsafe_switch', f'The identity of {after.id}/{step.id} changed.')
        if old_index < cursor:
            passed.append(index)
        else:
            remaining.append(index)
    boundary = max(passed, default=-1) + 1
    if remaining and min(remaining) < boundary:
        raise Fault('unsafe_switch', f'The candidate crosses traversed and remaining steps in {after.id}.')
    return boundary


def _call_site(section, site, target):
    index = find_step(section, site)
    if index is not None:
        step = section.steps[index]
        if isinstance(step, CallStep) and step.target == target:
            return index
    raise Fault('unsafe_switch', f'The exact call {section.id}/{site} to {target} is unavailable.')


def resolve_frame_continuation(previous, candidate, frame, parent=None, child=None):
    before = previous.sections[frame.section]
    after = candidate.sections.get(frame.section)
    if after is None:
        raise Fault('unsafe_switch', f'The active section {frame.section} is unavailable.')

    return_to = None
    if parent is not None:
        caller = candidate.sections.get(parent.section)
        if caller is None:
            raise Fault('unsafe_switch', f'The parent section {parent.section} is unavailable.')
        index = _call_site(caller, frame.site, frame.section)
        return_to = anchor_after_call(caller, index)

    cursor = _project_boundary(before, after, frame.cursor)
    if child is not None:
        site = _call_site(after, child.site, child.section)
        after_child = _project_boundary(before, after, frame.cursor + 1)
        if cursor > site or after_child != site + 1:
            raise Fault('unsafe_switch', f'The candidate moved the active call {after.id}/{child.site} across progress.')
        cursor = site
    return FrameContinuation(frame.invocation, cursor, return_to)


def match_direct_claim(previous, candidate, frame, continuation, claim, current_invocation):
    anchor = continuation.return_to
    if anchor is None or anchor.step is None:
        return None
    caller = candidate.sections[anchor.section]
    index = find_step(caller, anchor.step)
    step = caller.steps[index]
    if not isinstance(step, CueStep) or step.cue != claim.cue:
        return None
    if find_step(previous.sections[anchor.section], step.id) is not None:
        return None
    if frame.invocation != current_invocation:
        raise Fault('unsafe_switch', 'A suspended invocation has no direct continuation for this claim.')
    return DirectClaimContinuation(claim.claim, frame.parent, step.id)


def claim_remains_in_frame(candidate, continuation, claim):
    section = candidate.sections[claim.section]
    index = find_step(section, claim.step)
    if index is None or index >= continuation.cursor:
        return False
    step = section.steps[index]
    return isinstance(step, CueStep) and step.cue == claim.cue
