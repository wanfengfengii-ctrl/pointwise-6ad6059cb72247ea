import json
from dataclasses import dataclass

from editions.preview import PreviewPlan, compute_preview
from handover.local_runtime import Fault, text_field
from scripts.draft_store import load_revision
from scripts.sections import Section, parse_sections, sections_document


EDITION_SCHEMA = '''
CREATE TABLE IF NOT EXISTS editions (
    edition TEXT PRIMARY KEY,
    revision TEXT NOT NULL UNIQUE REFERENCES revisions(revision),
    script TEXT NOT NULL,
    entry TEXT NOT NULL,
    sections TEXT NOT NULL,
    preview TEXT NOT NULL,
    accepted INTEGER NOT NULL UNIQUE
);
'''


@dataclass(frozen=True)
class Edition:
    edition: str
    revision: str
    script: str
    entry: str
    sections: dict[str, Section]
    preview: PreviewPlan


def freeze_revision(db, seq, *, revision):
    text_field(revision, 'revision')
    existing = db.execute('SELECT edition, script FROM editions WHERE revision = ?', (revision,)).fetchone()
    if existing is not None:
        return {'edition': existing['edition'], 'revision': revision, 'script': existing['script']}

    source = load_revision(db, revision)
    plan = compute_preview(source.entry, source.sections)
    number = seq.take()
    edition = f'e{number}'
    db.execute(
        '''INSERT INTO editions (edition, revision, script, entry, sections, preview, accepted)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (edition, revision, source.script, source.entry, json.dumps(sections_document(source.sections)),
         json.dumps(plan.actions), number),
    )
    return {'edition': edition, 'revision': revision, 'script': source.script}


def load_edition(db, edition):
    row = db.execute('SELECT * FROM editions WHERE edition = ?', (edition,)).fetchone()
    if row is None:
        raise Fault('unknown_edition', 'Unknown frozen edition.', 404)
    entry = row['entry']
    return Edition(
        row['edition'], row['revision'], row['script'], entry,
        parse_sections(entry, json.loads(row['sections'])),
        PreviewPlan(entry, tuple(json.loads(row['preview']))),
    )
