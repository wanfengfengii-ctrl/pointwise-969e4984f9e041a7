from claims.eligibility import close_unclaimed_admission, list_active_claims
from claims.lookup import list_piece_claims
from common import Problem, finish_request, get_request, require_key, reserve_request
from listen.custody import CustodyCopy, load_copy, store_copy
from listen.receipts import HandoffReceipt, find_piece_receipt, get_handoff_receipt, store_handoff_receipt
from program.timing import ChapterSpan
from record.cut import cut_samples, encode_samples, sample_digest
from record.journal import RecordingOrigin


def _copy_from_source(piece_id, observed):
    try:
        origin = RecordingOrigin(**observed['origin'])
        if origin.piece_id != piece_id or not 0 <= origin.start < origin.end:
            raise ValueError('unexpected recording origin')
        span = ChapterSpan(origin.chapter, origin.start, origin.end)
        sample_bytes = encode_samples(cut_samples(observed['samples'], span))
        if sample_bytes.decode('utf-8') != observed['sample_json']:
            raise ValueError('unexpected recording bytes')
    except (KeyError, TypeError, ValueError, Problem) as error:
        raise Problem('source_mismatch', piece_id=piece_id) from error
    return CustodyCopy(origin, sample_bytes)


def submit_receive(db, piece_id, request_id, observed=None):
    require_key(piece_id, 'piece_id')
    request = reserve_request(db, 'receive', request_id, {'piece_id': piece_id})
    if request.result is not None:
        return request.result
    copy = load_copy(db, piece_id)
    if copy is None:
        if observed is None:
            return None
        if observed.get('status') in {'unknown_piece', 'source_gone'}:
            return {'status': observed['status'], 'piece_id': piece_id, 'request_id': request_id}
        if observed.get('status') != 'stored':
            raise Problem('source_mismatch', piece_id=piece_id)
        copy = store_copy(db, _copy_from_source(piece_id, observed))
    receipt = store_handoff_receipt(db, HandoffReceipt(request_id, piece_id, copy.origin.sample_sha256))
    return finish_request(db, 'receive', request_id, receipt.reply())


def query_receive(db, request_id):
    require_key(request_id, 'request_id')
    receipt = get_handoff_receipt(db, request_id)
    if receipt is None:
        return {'status': 'pending', 'request_id': request_id}
    return receipt.reply()


def read_release_facts(db, piece_id, request_id=None):
    require_key(piece_id, 'piece_id')
    active_tokens = [claim.token for claim in list_active_claims(db, piece_id)]
    withdrawn_seats = [claim.seat for claim in list_piece_claims(db, piece_id) if claim.withdrawal_id is not None]
    details = {'piece_id': piece_id, 'active_tokens': active_tokens, 'withdrawn_seats': withdrawn_seats}
    if request_id is not None:
        require_key(request_id, 'request_id')
        request = get_request(db, 'receive', request_id)
        if request is not None:
            reserve_request(db, 'receive', request_id, {'piece_id': piece_id})
        receipt = get_handoff_receipt(db, request_id)
    else:
        receipt = find_piece_receipt(db, piece_id)
    copy = load_copy(db, piece_id)
    if (
        receipt is not None and copy is not None
        and receipt.piece_id == copy.origin.piece_id == piece_id
        and receipt.sample_sha256 == copy.origin.sample_sha256 == sample_digest(copy.sample_bytes)
    ):
        return {'status': 'custody', 'coverage': 'all_active_claims', 'receipt': receipt.reply(), **details}
    if request_id is None and copy is None and close_unclaimed_admission(db, piece_id):
        return {'status': 'no_remaining', 'admission_closed': True, **details}
    return {'status': 'pending', **details}
