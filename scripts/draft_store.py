import json
from dataclasses import dataclass

from handover.local_runtime import Fault
from scripts.sections import Section, parse_sections, sections_document


DRAFT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS revisions (
    revision TEXT PRIMARY KEY,
    script TEXT NOT NULL,
    entry TEXT NOT NULL,
    sections TEXT NOT NULL,
    accepted INTEGER NOT NULL UNIQUE
);
'''


@dataclass(frozen=True)
class Revision:
    revision: str
    script: str
    entry: str
    sections: dict[str, Section]


def insert_revision(db, seq, script, entry, sections):
    number = seq.take()
    revision = f'r{number}'
    db.execute(
        'INSERT INTO revisions (revision, script, entry, sections, accepted) VALUES (?, ?, ?, ?, ?)',
        (revision, script, entry, json.dumps(sections_document(sections)), number),
    )
    return revision


def load_revision(db, revision):
    row = db.execute('SELECT * FROM revisions WHERE revision = ?', (revision,)).fetchone()
    if row is None:
        raise Fault('unknown_revision', 'Unknown draft revision.', 404)
    return Revision(row['revision'], row['script'], row['entry'], parse_sections(row['entry'], json.loads(row['sections'])))
