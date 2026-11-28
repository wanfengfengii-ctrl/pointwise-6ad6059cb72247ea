from dataclasses import dataclass

from handover.local_runtime import Fault


CLAIM_SCHEMA = '''
CREATE TABLE IF NOT EXISTS claims (
    claim TEXT PRIMARY KEY,
    session TEXT NOT NULL REFERENCES sessions(session),
    invocation TEXT NOT NULL REFERENCES invocations(invocation),
    edition TEXT NOT NULL REFERENCES editions(edition),
    section TEXT NOT NULL,
    step TEXT NOT NULL,
    cue TEXT NOT NULL,
    text TEXT NOT NULL,
    request TEXT NOT NULL,
    reserved_at INTEGER NOT NULL UNIQUE,
    spoken_at INTEGER,
    UNIQUE (session, request),
    UNIQUE (invocation, edition, step)
);
CREATE INDEX IF NOT EXISTS pending_session ON claims(session, reserved_at) WHERE spoken_at IS NULL;
CREATE TABLE IF NOT EXISTS direct_continuations (
    session TEXT NOT NULL REFERENCES sessions(session),
    edition TEXT NOT NULL REFERENCES editions(edition),
    invocation TEXT NOT NULL REFERENCES invocations(invocation),
    step TEXT NOT NULL,
    claim TEXT NOT NULL REFERENCES claims(claim),
    PRIMARY KEY (session, edition, invocation, step),
    UNIQUE (session, edition, claim)
);
'''


@dataclass(frozen=True)
class ClaimRecord:
    claim: str
    session: str
    invocation: str
    edition: str
    section: str
    step: str
    cue: str
    text: str
    reserved_at: int
    spoken_at: int | None

    def as_result(self):
        return {
            'claim': self.claim, 'session': self.session, 'invocation': self.invocation,
            'edition': self.edition, 'section': self.section, 'step': self.step,
            'cue': self.cue, 'text': self.text, 'reserved_at': self.reserved_at,
        }


def _from_row(row):
    return ClaimRecord(
        row['claim'], row['session'], row['invocation'], row['edition'], row['section'],
        row['step'], row['cue'], row['text'], row['reserved_at'], row['spoken_at'],
    )


def reserve_claim(db, seq, session, invocation, step, request):
    number = seq.take()
    claim = f'l{number}'
    db.execute(
        '''INSERT INTO claims
           (claim, session, invocation, edition, section, step, cue, text, request, reserved_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (claim, session.session, invocation.invocation, session.edition, invocation.section,
         step.id, step.cue, step.text, request, number),
    )
    return load_claim(db, session.session, claim)


def find_claim_by_request(db, session, request):
    row = db.execute('SELECT * FROM claims WHERE session = ? AND request = ?', (session, request)).fetchone()
    return _from_row(row) if row is not None else None


def load_claim(db, session, claim):
    row = db.execute('SELECT * FROM claims WHERE session = ? AND claim = ?', (session, claim)).fetchone()
    if row is None:
        raise Fault('unknown_claim', 'Unknown claim in this session.', 404)
    return _from_row(row)


def find_pending_for_invocation(db, session, invocation):
    rows = db.execute(
        '''SELECT * FROM claims WHERE session = ? AND invocation = ? AND spoken_at IS NULL
           ORDER BY reserved_at''',
        (session, invocation),
    )
    return tuple(_from_row(row) for row in rows)


def find_pending_for_session(db, session):
    rows = db.execute('SELECT * FROM claims WHERE session = ? AND spoken_at IS NULL ORDER BY reserved_at', (session,))
    return tuple(_from_row(row) for row in rows)


def was_reserved(db, session, edition, invocation, step):
    row = db.execute(
        'SELECT 1 FROM claims WHERE session = ? AND edition = ? AND invocation = ? AND step = ?',
        (session, edition, invocation, step),
    ).fetchone()
    return row is not None


def list_direct_continuations(db, session, edition):
    rows = db.execute(
        '''SELECT invocation, step, claim FROM direct_continuations WHERE session = ? AND edition = ?
           ORDER BY invocation, step''',
        (session, edition),
    )
    return tuple((row['invocation'], row['step'], row['claim']) for row in rows)


def clear_direct_continuations(db, session):
    db.execute('DELETE FROM direct_continuations WHERE session = ?', (session,))


def store_direct_continuation(db, session, edition, continuation):
    db.execute(
        'INSERT INTO direct_continuations (session, edition, invocation, step, claim) VALUES (?, ?, ?, ?, ?)',
        (session, edition, continuation.invocation, continuation.step, continuation.claim),
    )


def is_direct_continuation_spoken(db, session, edition, invocation, step):
    row = db.execute(
        '''SELECT c.spoken_at FROM direct_continuations d JOIN claims c ON c.claim = d.claim
           WHERE d.session = ? AND d.edition = ? AND d.invocation = ? AND d.step = ?''',
        (session, edition, invocation, step),
    ).fetchone()
    return row is not None and row['spoken_at'] is not None


def mark_spoken(db, claim, seq):
    updated = db.execute('UPDATE claims SET spoken_at = ? WHERE claim = ? AND spoken_at IS NULL', (int(seq), claim))
    if updated.rowcount != 1:
        raise RuntimeError('A first receipt requires an unsettled claim.')
