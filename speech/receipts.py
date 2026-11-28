from dataclasses import asdict, dataclass


RECEIPT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS receipts (
    claim TEXT PRIMARY KEY REFERENCES claims(claim),
    session TEXT NOT NULL REFERENCES sessions(session),
    invocation TEXT NOT NULL REFERENCES invocations(invocation),
    edition TEXT NOT NULL REFERENCES editions(edition),
    section TEXT NOT NULL,
    step TEXT NOT NULL,
    cue TEXT NOT NULL,
    text TEXT NOT NULL,
    spoken_at INTEGER NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS receipt_session ON receipts(session, spoken_at);
'''


@dataclass(frozen=True)
class Receipt:
    claim: str
    session: str
    invocation: str
    edition: str
    section: str
    step: str
    cue: str
    text: str
    spoken_at: int

    def as_result(self):
        return asdict(self)


def find_receipt(db, session, claim):
    row = db.execute('SELECT * FROM receipts WHERE session = ? AND claim = ?', (session, claim)).fetchone()
    return Receipt(**dict(row)) if row is not None else None


def store_receipt(db, seq, claim):
    number = seq.take()
    receipt = Receipt(
        claim.claim, claim.session, claim.invocation, claim.edition,
        claim.section, claim.step, claim.cue, claim.text, number,
    )
    db.execute(
        '''INSERT INTO receipts (claim, session, invocation, edition, section, step, cue, text, spoken_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (receipt.claim, receipt.session, receipt.invocation, receipt.edition, receipt.section,
         receipt.step, receipt.cue, receipt.text, receipt.spoken_at),
    )
    return receipt


def list_receipts(db, session):
    rows = db.execute('SELECT * FROM receipts WHERE session = ? ORDER BY spoken_at', (session,))
    return [Receipt(**dict(row)) for row in rows]
