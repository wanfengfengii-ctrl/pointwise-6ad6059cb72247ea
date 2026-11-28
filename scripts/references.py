from dataclasses import dataclass

from handover.local_runtime import Fault, text_field


@dataclass(frozen=True)
class CallStep:
    id: str
    target: str

    def as_document(self):
        return {'id': self.id, 'kind': 'call', 'target': self.target}


@dataclass(frozen=True)
class ReturnAnchor:
    section: str
    step: str | None

    def as_result(self):
        return {'section': self.section, 'step': self.step}


def parse_call(value):
    if set(value) != {'id', 'kind', 'target'} or value['kind'] != 'call':
        raise Fault('invalid_input', 'A call needs id, kind and target.', 400)
    return CallStep(text_field(value['id'], 'step id'), text_field(value['target'], 'target'))


def validate_reference_graph(sections):
    edges = {}
    for section in sections.values():
        targets = []
        for step in section.steps:
            if isinstance(step, CallStep):
                if step.target not in sections:
                    raise Fault('missing_reference', f'{section.id}/{step.id} refers to {step.target}.', 422)
                targets.append(step.target)
        edges[section.id] = targets

    complete = set()
    for root in edges:
        if root in complete:
            continue
        active = {root}
        stack = [(root, iter(edges[root]))]
        while stack:
            section, targets = stack[-1]
            target = next(targets, None)
            if target is None:
                stack.pop()
                active.remove(section)
                complete.add(section)
            elif target in active:
                cycle = [name for name, _ in stack]
                cycle = cycle[cycle.index(target):] + [target]
                raise Fault('reference_cycle', ' -> '.join(cycle), 422)
            elif target not in complete:
                active.add(target)
                stack.append((target, iter(edges[target])))


def anchor_after_call(section, index):
    following = index + 1
    step_id = section.steps[following].id if following < len(section.steps) else None
    return ReturnAnchor(section.id, step_id)
