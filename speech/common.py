from dataclasses import dataclass
import json

from handover.local_runtime import Fault


COMMON_SCHEMA = '''
CREATE TABLE IF NOT EXISTS common_claims (
    claim TEXT PRIMARY KEY,
    session TEXT NOT NULL REFERENCES sessions(session),
    pair TEXT NOT NULL REFERENCES pairs(pair),
    index_no INTEGER NOT NULL,
    text TEXT NOT NULL,
    origins TEXT NOT NULL,
    request TEXT NOT NULL,
    invocation TEXT,
    step TEXT,
    reserved_at INTEGER NOT NULL UNIQUE,
    spoken_at INTEGER,
    UNIQUE (session, request),
    UNIQUE (session, index_no)
);
CREATE TABLE IF NOT EXISTS common_receipts (
    claim TEXT PRIMARY KEY REFERENCES common_claims(claim),
    session TEXT NOT NULL REFERENCES sessions(session),
    pair TEXT NOT NULL REFERENCES pairs(pair),
    index_no INTEGER NOT NULL,
    text TEXT NOT NULL,
    origins TEXT NOT NULL,
    spoken_at INTEGER NOT NULL UNIQUE
);
'''


@dataclass(frozen=True)
class CommonClaimRecord:
    claim: str
    session: str
    pair: str
    index_no: int
    text: str
    origins: dict
    reserved_at: int
    spoken_at: int | None
    invocation: str | None = None
    step: str | None = None

    def as_result(self):
        return {
            'claim': self.claim, 'session': self.session, 'text': self.text,
            'origins': self.origins, 'reserved_at': self.reserved_at,
        }


def _from_row(row):
    return CommonClaimRecord(
        row['claim'], row['session'], row['pair'], row['index_no'], row['text'],
        json.loads(row['origins']), row['reserved_at'], row['spoken_at'],
        row['invocation'], row['step'],
    )


@dataclass(frozen=True)
class CommonReceiptRecord:
    claim: str
    session: str
    pair: str
    index_no: int
    text: str
    origins: dict
    spoken_at: int

    def as_result(self):
        return {
            'claim': self.claim, 'session': self.session, 'text': self.text,
            'origins': self.origins, 'spoken_at': self.spoken_at,
        }


def reserve_common_claim(db, seq, session, pair, index_no, text, origins, request,
                         invocation=None, step=None):
    number = seq.take()
    claim = f'l{number}'
    db.execute(
        '''INSERT INTO common_claims
           (claim, session, pair, index_no, text, origins, request, invocation, step, reserved_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (claim, session.session, pair.pair, index_no, text, json.dumps(origins), request,
         invocation, step, number),
    )
    return load_common_claim(db, session.session, claim)


def find_common_claim_by_request(db, session, request):
    row = db.execute('SELECT * FROM common_claims WHERE session = ? AND request = ?', (session, request)).fetchone()
    return _from_row(row) if row is not None else None


def load_common_claim(db, session, claim):
    row = db.execute('SELECT * FROM common_claims WHERE session = ? AND claim = ?', (session, claim)).fetchone()
    if row is None:
        raise Fault('unknown_claim', 'Unknown claim in this session.', 404)
    return _from_row(row)


def list_common_claims(db, session):
    rows = db.execute('SELECT * FROM common_claims WHERE session = ? ORDER BY index_no', (session,))
    return tuple(_from_row(row) for row in rows)


def next_common_index(db, session, total):
    row = db.execute('SELECT max(index_no) AS last FROM common_claims WHERE session = ?', (session,)).fetchone()
    if row['last'] is None:
        return 0 if total else None
    following = row['last'] + 1
    return following if following < total else None


def find_pending_common(db, session):
    rows = db.execute(
        'SELECT * FROM common_claims WHERE session = ? AND spoken_at IS NULL ORDER BY reserved_at', (session,)
    )
    return tuple(_from_row(row) for row in rows)


def find_common_receipt(db, session, claim):
    row = db.execute('SELECT * FROM common_receipts WHERE session = ? AND claim = ?', (session, claim)).fetchone()
    if row is None:
        return None
    return CommonReceiptRecord(
        row['claim'], row['session'], row['pair'], row['index_no'], row['text'],
        json.loads(row['origins']), row['spoken_at'],
    )


def mark_common_spoken(db, claim, seq):
    updated = db.execute('UPDATE common_claims SET spoken_at = ? WHERE claim = ? AND spoken_at IS NULL',
                         (int(seq), claim))
    if updated.rowcount != 1:
        raise RuntimeError('A first receipt requires an unsettled common claim.')


def store_common_receipt(db, seq, claim):
    number = seq.take()
    record = CommonReceiptRecord(
        claim.claim, claim.session, claim.pair, claim.index_no, claim.text, claim.origins, number,
    )
    db.execute(
        '''INSERT INTO common_receipts (claim, session, pair, index_no, text, origins, spoken_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (record.claim, record.session, record.pair, record.index_no, record.text,
         json.dumps(record.origins), record.spoken_at),
    )
    return record


def list_common_receipts(db, session):
    rows = db.execute('SELECT * FROM common_receipts WHERE session = ? ORDER BY spoken_at', (session,))
    return [
        CommonReceiptRecord(row['claim'], row['session'], row['pair'], row['index_no'], row['text'],
                            json.loads(row['origins']), row['spoken_at'])
        for row in rows
    ]


def bind_common_invocation(db, claim, invocation, step):
    db.execute(
        'UPDATE common_claims SET invocation = ?, step = ? WHERE claim = ? AND invocation IS NULL',
        (invocation, step, claim),
    )


def spoken_common_at_position(db, session, invocation, step):
    row = db.execute(
        '''SELECT 1 FROM common_claims
           WHERE session = ? AND invocation = ? AND step = ? AND spoken_at IS NOT NULL''',
        (session, invocation, step),
    ).fetchone()
    return row is not None


def pending_common_for(db, session, invocation):
    row = db.execute(
        '''SELECT 1 FROM common_claims
           WHERE session = ? AND invocation = ? AND spoken_at IS NULL''',
        (session, invocation),
    ).fetchone()
    return row is not None


def common_receipt_for_index(db, session, index_no):
    row = db.execute(
        'SELECT 1 FROM common_receipts WHERE session = ? AND index_no = ?', (session, index_no)
    ).fetchone()
    return row is not None
