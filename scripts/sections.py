from dataclasses import dataclass

from handover.local_runtime import Fault, text_field
from scripts.cues import CueStep, parse_cue
from scripts.references import CallStep, parse_call


@dataclass(frozen=True)
class Section:
    id: str
    steps: tuple[CueStep | CallStep, ...]

    def as_document(self):
        return {'id': self.id, 'steps': [step.as_document() for step in self.steps]}


def _parse_steps(values, section_id):
    if not isinstance(values, list):
        raise Fault('invalid_input', 'steps must be an array.', 400)
    steps = {}
    for value in values:
        if not isinstance(value, dict):
            raise Fault('invalid_input', 'A step must be an object.', 400)
        kind = value.get('kind')
        if kind == 'cue':
            step = parse_cue(value)
        elif kind == 'call':
            step = parse_call(value)
        else:
            raise Fault('invalid_input', 'Unknown step kind.', 400)
        if step.id in steps:
            raise Fault('invalid_input', f'Duplicate step {section_id}/{step.id}.', 400)
        steps[step.id] = step
    return tuple(steps.values())


def parse_sections(entry, values):
    text_field(entry, 'entry')
    if not isinstance(values, list):
        raise Fault('invalid_input', 'sections must be an array.', 400)
    sections = {}
    for value in values:
        if not isinstance(value, dict) or set(value) != {'id', 'steps'}:
            raise Fault('invalid_input', 'A section needs id and steps.', 400)
        section_id = text_field(value['id'], 'section id')
        if section_id in sections:
            raise Fault('invalid_input', f'Duplicate section {section_id}.', 400)
        sections[section_id] = Section(section_id, _parse_steps(value['steps'], section_id))
    if entry not in sections:
        raise Fault('invalid_input', 'The entry must name a submitted section.', 400)
    return sections


def find_step(section, step_id):
    for index, step in enumerate(section.steps):
        if step.id == step_id:
            return index
    return None


def sections_document(sections):
    return [section.as_document() for section in sections.values()]
