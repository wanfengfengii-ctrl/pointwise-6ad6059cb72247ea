from dataclasses import dataclass

from handover.local_runtime import Fault, text_field


@dataclass(frozen=True)
class CueStep:
    id: str
    cue: str
    text: str

    def as_document(self):
        return {'id': self.id, 'kind': 'cue', 'cue': self.cue, 'text': self.text}


def parse_cue(value):
    if set(value) != {'id', 'kind', 'cue', 'text'} or value['kind'] != 'cue':
        raise Fault('invalid_input', 'A cue needs id, kind, cue and text.', 400)
    return CueStep(
        text_field(value['id'], 'step id'),
        text_field(value['cue'], 'cue'),
        text_field(value['text'], 'text'),
    )
