from claims.eligibility import require_seat
from claims.lookup import get_claim, get_withdraw_request
from common import Problem, finish_request, reserve_request


def withdraw_claim(db, token, seat, request_id):
    request = reserve_request(db, 'withdraw', request_id, {'token': token, 'seat': seat})
    if request.result is not None:
        return request.result
    require_seat(seat)
    claim = get_claim(db, token)
    if claim is None:
        raise Problem('unknown_claim', token=token)
    if claim.seat != seat:
        raise Problem('wrong_seat', token=token, seat=seat)
    if claim.withdrawal_id is not None:
        first = get_withdraw_request(db, claim.withdrawal_id)
        result = {'status': 'already_withdrawn', 'withdrawal': first.result}
    else:
        db.execute('UPDATE seat_claims SET withdrawal_id = ? WHERE token = ?', (request_id, claim.token))
        result = {
            'status': 'withdrawn',
            'request_id': request_id,
            'piece_id': claim.piece_id,
            'seat': claim.seat,
            'token': claim.token,
        }
    return finish_request(db, 'withdraw', request_id, result)
