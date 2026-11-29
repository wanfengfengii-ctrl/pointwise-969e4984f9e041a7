from dataclasses import dataclass

from record.journal import get_origin
from record.slot import mark_slot_releasable


@dataclass(frozen=True)
class ReleaseEvidence:
    piece_id: str
    basis: str


def evaluate_release(db, piece_id, facts, request_id=None):
    if facts.get('piece_id') != piece_id:
        return None
    origin = get_origin(db, piece_id)
    if origin is None:
        return None
    if facts.get('status') == 'custody':
        receipt = facts.get('receipt')
        if not isinstance(receipt, dict):
            return None
        if (
            receipt.get('status') == 'received'
            and receipt.get('piece_id') == origin.piece_id
            and receipt.get('sample_sha256') == origin.sample_sha256
            and facts.get('coverage') == 'all_active_claims'
            and (request_id is None or receipt.get('request_id') == request_id)
        ):
            return ReleaseEvidence(piece_id, 'custody')
    if (
        request_id is None
        and facts.get('status') == 'no_remaining'
        and facts.get('admission_closed') is True
        and facts.get('active_tokens') == []
    ):
        return ReleaseEvidence(piece_id, 'no_remaining')
    return None


def apply_release(db, evidence):
    if not mark_slot_releasable(db, evidence.piece_id):
        return {'status': 'stale', 'piece_id': evidence.piece_id}
    return {'status': 'released', 'piece_id': evidence.piece_id, 'basis': evidence.basis}
