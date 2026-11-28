from dataclasses import dataclass

from editions.continuation import (
    DirectClaimContinuation, FrameContinuation, claim_remains_in_frame,
    match_direct_claim, resolve_frame_continuation,
)
from handover.local_runtime import Fault
from scripts.sections import find_step


@dataclass(frozen=True)
class SwitchDecision:
    edition: str
    frames: tuple[FrameContinuation, ...]
    claims: tuple[DirectClaimContinuation, ...]


def _carry_existing_links(previous, candidate, frames, projected, pending, links):
    pending_ids = {claim.claim for claim in pending}
    carried = []
    for invocation, step, claim in links:
        frame = frames.get(invocation)
        if frame is None:
            continue
        old_position = find_step(previous.sections[frame.section], step)
        if old_position is None or old_position < frame.cursor:
            continue
        new_position = find_step(candidate.sections[frame.section], step)
        if new_position is None or new_position < projected[invocation].cursor:
            if claim in pending_ids:
                raise Fault('unsafe_switch', 'The candidate lost a pending continuation position.')
            continue
        carried.append(DirectClaimContinuation(claim, invocation, step))
    return carried


def assess_switch(previous, candidate, chain, pending, existing=()):
    if previous.script != candidate.script or candidate.entry != chain[0].section:
        raise Fault('unsafe_switch', 'The candidate must preserve this script and root section.')
    frames = {frame.invocation: frame for frame in chain}
    projected = {}
    for index, frame in enumerate(chain):
        parent = chain[index - 1] if index else None
        child = chain[index + 1] if index + 1 < len(chain) else None
        projected[frame.invocation] = resolve_frame_continuation(previous, candidate, frame, parent, child)

    links = _carry_existing_links(previous, candidate, frames, projected, pending, existing)
    linked_claims = {link.claim for link in links}
    destinations = {(link.invocation, link.step) for link in links}
    for claim in pending:
        if claim.claim in linked_claims:
            continue
        frame = frames[claim.invocation]
        position = projected[frame.invocation]
        link = match_direct_claim(previous, candidate, frame, position, claim, chain[-1].invocation)
        if link is None:
            if not claim_remains_in_frame(candidate, position, claim):
                raise Fault('unsafe_switch', f'Cannot continue reserved prompt {claim.claim}.')
            continue
        destination = (link.invocation, link.step)
        if destination in destinations:
            raise Fault('unsafe_switch', 'Multiple claims match the same continuation position.')
        destinations.add(destination)
        links.append(link)
    return SwitchDecision(candidate.edition, tuple(projected.values()), tuple(links))
