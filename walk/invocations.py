from dataclasses import dataclass

from handover.local_runtime import Fault
from scripts.references import ReturnAnchor


INVOCATION_SCHEMA = '''
CREATE TABLE IF NOT EXISTS invocations (
    invocation TEXT PRIMARY KEY,
    session TEXT NOT NULL REFERENCES sessions(session),
    section TEXT NOT NULL,
    parent TEXT REFERENCES invocations(invocation),
    site TEXT,
    return_section TEXT,
    return_step TEXT,
    cursor INTEGER NOT NULL DEFAULT 0 CHECK (cursor >= 0),
    entered_at INTEGER NOT NULL UNIQUE,
    returned_at INTEGER,
    CHECK ((parent IS NULL AND site IS NULL AND return_section IS NULL AND return_step IS NULL)
        OR (parent IS NOT NULL AND site IS NOT NULL AND return_section IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_invocation_root ON invocations(session) WHERE parent IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS one_active_child ON invocations(parent)
    WHERE parent IS NOT NULL AND returned_at IS NULL;
CREATE INDEX IF NOT EXISTS invocation_session ON invocations(session, entered_at);
'''


@dataclass(frozen=True)
class Invocation:
    invocation: str
    session: str
    section: str
    parent: str | None
    site: str | None
    return_to: ReturnAnchor | None
    cursor: int
    entered_at: int
    returned_at: int | None

    def as_result(self):
        return {
            'invocation': self.invocation, 'section': self.section, 'parent': self.parent,
            'site': self.site, 'return_to': self.return_to.as_result() if self.return_to else None,
            'cursor': self.cursor, 'entered_at': self.entered_at,
        }


def _from_row(row):
    anchor = None
    if row['return_section'] is not None:
        anchor = ReturnAnchor(row['return_section'], row['return_step'])
    return Invocation(
        row['invocation'], row['session'], row['section'], row['parent'], row['site'], anchor,
        row['cursor'], row['entered_at'], row['returned_at'],
    )


def create_root(db, seq, session, entry):
    invocation = f'i{seq}'
    db.execute(
        'INSERT INTO invocations (invocation, session, section, entered_at) VALUES (?, ?, ?, ?)',
        (invocation, session, entry, seq),
    )
    return invocation


def enter_child(db, seq, parent, index, step, anchor):
    invocation = f'i{seq}'
    write_cursor(db, parent.invocation, index)
    db.execute(
        '''INSERT INTO invocations
           (invocation, session, section, parent, site, return_section, return_step, entered_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
        (invocation, parent.session, step.target, parent.invocation, step.id, anchor.section, anchor.step, seq),
    )
    return invocation


def load_active_chain(db, session):
    rows = db.execute(
        'SELECT * FROM invocations WHERE session = ? AND returned_at IS NULL ORDER BY entered_at',
        (session,),
    )
    return tuple(_from_row(row) for row in rows)


def load_invocation(db, session, invocation):
    row = db.execute('SELECT * FROM invocations WHERE session = ? AND invocation = ?', (session, invocation)).fetchone()
    if row is None:
        raise Fault('unknown_invocation', 'Unknown invocation in this session.', 404)
    return _from_row(row)


def write_cursor(db, invocation, index):
    db.execute('UPDATE invocations SET cursor = ? WHERE invocation = ?', (index, invocation))


def rebase_invocations(db, continuations):
    for continuation in continuations:
        anchor = continuation.return_to
        db.execute(
            '''UPDATE invocations SET cursor = ?, return_section = ?, return_step = ?
               WHERE invocation = ? AND returned_at IS NULL''',
            (continuation.cursor, anchor.section if anchor else None, anchor.step if anchor else None,
             continuation.invocation),
        )


def finish_invocation(db, seq, child, parent_cursor):
    updated = db.execute(
        'UPDATE invocations SET returned_at = ? WHERE invocation = ? AND returned_at IS NULL',
        (seq, child.invocation),
    )
    if updated.rowcount != 1:
        raise Fault('invalid_action', 'This invocation has already returned.')
    write_cursor(db, child.parent, parent_cursor)
