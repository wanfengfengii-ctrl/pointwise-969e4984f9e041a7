from claims.eligibility import claim_admission_open, require_seat
from claims.lookup import Claim, get_claim_for_seat
from common import finish_request, require_key, reserve_request


def issue_claim(db, piece_id, seat, request_id, *, source_verified):
    require_key(piece_id, 'piece_id')
    request = reserve_request(db, 'claim', request_id, {'piece_id': piece_id, 'seat': seat})
    if request.result is not None:
        return request.result
    require_seat(seat)
    existing = get_claim_for_seat(db, piece_id, seat)
    if existing is not None:
        return finish_request(db, 'claim', request_id, existing.issue_reply())
    if not claim_admission_open(db, piece_id):
        return {'status': 'admission_closed', 'piece_id': piece_id, 'seat': seat}
    if not source_verified:
        return None
    claim = Claim(f'claim:{request_id}', piece_id, seat, request_id, None)
    db.execute(
        'INSERT INTO seat_claims (token, piece_id, seat, issue_request_id) VALUES (?, ?, ?, ?)',
        (claim.token, piece_id, seat, request_id),
    )
    return finish_request(db, 'claim', request_id, claim.issue_reply())
