from claims.lookup import get_claim, list_piece_claims
from common import Problem


SEATS = ('A', 'B')
ADMISSION_SCHEMA = '''
CREATE TABLE IF NOT EXISTS closed_admissions (
    piece_id TEXT PRIMARY KEY
);
'''


def require_seat(seat):
    if seat not in SEATS:
        raise Problem('invalid_seat')
    return seat


def check_playback_claim(db, token):
    claim = get_claim(db, token)
    if claim is None:
        raise Problem('unknown_claim', token=token)
    if claim.withdrawal_id is not None:
        raise Problem('withdrawn', token=token, seat=claim.seat, piece_id=claim.piece_id)
    return claim


def list_active_claims(db, piece_id):
    return [claim for claim in list_piece_claims(db, piece_id) if claim.withdrawal_id is None]


def claim_admission_open(db, piece_id):
    row = db.execute('SELECT 1 FROM closed_admissions WHERE piece_id = ?', (piece_id,)).fetchone()
    return row is None


def close_admissions(db, piece_ids):
    db.executemany('INSERT OR IGNORE INTO closed_admissions (piece_id) VALUES (?)', ((piece,) for piece in piece_ids))


def close_unclaimed_admission(db, piece_id):
    if list_active_claims(db, piece_id):
        return False
    close_admissions(db, [piece_id])
    return True
