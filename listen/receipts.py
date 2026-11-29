from dataclasses import asdict, dataclass


RECEIPT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS handoff_receipts (
    request_id TEXT PRIMARY KEY,
    piece_id TEXT NOT NULL REFERENCES custody_copies(piece_id),
    sample_sha256 TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS handoff_by_piece ON handoff_receipts(piece_id);
'''


@dataclass(frozen=True)
class HandoffReceipt:
    request_id: str
    piece_id: str
    sample_sha256: str

    def reply(self):
        return {'status': 'received', **asdict(self)}


def get_handoff_receipt(db, request_id):
    row = db.execute('SELECT * FROM handoff_receipts WHERE request_id = ?', (request_id,)).fetchone()
    return None if row is None else HandoffReceipt(**dict(row))


def store_handoff_receipt(db, receipt):
    db.execute(
        'INSERT INTO handoff_receipts (request_id, piece_id, sample_sha256) VALUES (?, ?, ?)',
        (receipt.request_id, receipt.piece_id, receipt.sample_sha256),
    )
    return receipt


def find_piece_receipt(db, piece_id):
    row = db.execute(
        'SELECT * FROM handoff_receipts WHERE piece_id = ? ORDER BY rowid LIMIT 1', (piece_id,),
    ).fetchone()
    return None if row is None else HandoffReceipt(**dict(row))
