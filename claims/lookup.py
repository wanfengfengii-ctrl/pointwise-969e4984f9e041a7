from dataclasses import dataclass

from common import get_request, require_key


CLAIM_SCHEMA = '''
CREATE TABLE IF NOT EXISTS seat_claims (
    token TEXT PRIMARY KEY,
    piece_id TEXT NOT NULL,
    seat TEXT NOT NULL CHECK(seat IN ('A', 'B')),
    issue_request_id TEXT NOT NULL,
    withdrawal_id TEXT,
    UNIQUE (piece_id, seat)
);
'''


@dataclass(frozen=True)
class Claim:
    token: str
    piece_id: str
    seat: str
    issue_request_id: str
    withdrawal_id: str | None

    def issue_reply(self):
        return {
            'status': 'claimed',
            'token': self.token,
            'piece_id': self.piece_id,
            'seat': self.seat,
            'request_id': self.issue_request_id,
        }


def get_claim(db, token):
    require_key(token, 'token')
    row = db.execute('SELECT * FROM seat_claims WHERE token = ?', (token,)).fetchone()
    return None if row is None else Claim(**dict(row))


def get_claim_for_seat(db, piece_id, seat):
    row = db.execute('SELECT * FROM seat_claims WHERE piece_id = ? AND seat = ?', (piece_id, seat)).fetchone()
    return None if row is None else Claim(**dict(row))


def list_piece_claims(db, piece_id):
    rows = db.execute('SELECT * FROM seat_claims WHERE piece_id = ? ORDER BY seat', (piece_id,))
    return [Claim(**dict(row)) for row in rows]


def get_claim_request(db, request_id):
    require_key(request_id, 'request_id')
    return get_request(db, 'claim', request_id)


def get_withdraw_request(db, request_id):
    require_key(request_id, 'request_id')
    return get_request(db, 'withdraw', request_id)
