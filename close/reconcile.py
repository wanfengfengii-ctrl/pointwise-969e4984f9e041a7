from dataclasses import dataclass

from claims.eligibility import SEATS
from common import Problem


@dataclass(frozen=True)
class CloseFacts:
    entries: list[dict]
    pending_tokens: list[str]


def reconcile_lecture(recordings, snapshot):
    pieces = snapshot.get('pieces')
    if snapshot.get('status') != 'snapshot' or not isinstance(pieces, dict):
        raise Problem('snapshot_unavailable')
    if set(pieces) != {origin.piece_id for origin in recordings}:
        raise Problem('snapshot_unavailable')
    entries = []
    pending = []
    for origin in recordings:
        claims = pieces[origin.piece_id]
        by_seat = {claim['seat']: claim for claim in claims}
        if len(by_seat) != len(claims) or set(by_seat) - set(SEATS):
            raise Problem('snapshot_unavailable')
        seats = []
        for seat in SEATS:
            claim = by_seat.get(seat)
            if claim is None:
                seats.append({'seat': seat, 'status': 'unclaimed'})
                continue
            if claim['withdrawal'] is not None:
                status = 'withdrawn'
            elif claim['played']:
                status = 'played'
            else:
                status = 'pending'
                pending.append(claim['token'])
            seats.append({**claim, 'status': status})
        entries.append({'origin': origin.as_dict(), 'seats': seats})
    return CloseFacts(entries, pending)
