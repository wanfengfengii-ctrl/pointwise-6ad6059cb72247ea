from dataclasses import dataclass

from handover.local_runtime import Fault, text_field
from scripts.cues import CueStep
from scripts.draft_store import load_revision
from scripts.references import ReturnAnchor, anchor_after_call, validate_reference_graph
from scripts.sections import Section


@dataclass(frozen=True)
class PreviewPlan:
    entry: str
    actions: tuple[dict, ...]

    def as_result(self):
        return {'entry': self.entry, 'actions': list(self.actions)}


@dataclass
class _PreviewFrame:
    section: Section
    path: tuple[str, ...]
    return_to: ReturnAnchor | None = None
    cursor: int = 0


def compute_preview(entry, sections):
    validate_reference_graph(sections)
    actions = []
    stack = [_PreviewFrame(sections[entry], ())]
    while stack:
        frame = stack[-1]
        section = frame.section
        if frame.cursor == len(section.steps):
            stack.pop()
            if frame.return_to is not None:
                actions.append({
                    'action': 'return', 'path': list(frame.path), 'section': section.id,
                    'return_to': frame.return_to.as_result(),
                })
            continue

        index = frame.cursor
        step = section.steps[index]
        frame.cursor += 1
        if isinstance(step, CueStep):
            actions.append({
                'action': 'claim', 'path': list(frame.path), 'section': section.id,
                'step': step.id, 'cue': step.cue, 'text': step.text,
            })
        else:
            path = (*frame.path, step.id)
            anchor = anchor_after_call(section, index)
            actions.append({
                'action': 'enter', 'path': list(path), 'section': section.id,
                'step': step.id, 'target': step.target, 'return_to': anchor.as_result(),
            })
            stack.append(_PreviewFrame(sections[step.target], path, anchor))
    return PreviewPlan(entry, tuple(actions))


def preview_revision(db, *, revision=None, edition=None):
    if (revision is None) == (edition is None):
        raise Fault('invalid_input', 'Supply exactly one revision or edition.', 400)
    if edition is not None:
        from editions.freeze import load_edition

        frozen = load_edition(db, text_field(edition, 'edition'))
        return {'edition': frozen.edition, 'revision': frozen.revision, **frozen.preview.as_result()}
    source = load_revision(db, text_field(revision, 'revision'))
    return {'revision': source.revision, **compute_preview(source.entry, source.sections).as_result()}
