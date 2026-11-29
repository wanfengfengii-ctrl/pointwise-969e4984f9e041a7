from close.archive import lecture_is_closing
from common import Problem, encode_json, finish_request
from program.catalog import get_published_span
from record.cut import cut_samples, encode_samples, sample_digest
from record.journal import append_recording, reserve_record_request
from record.slot import get_slot, replace_slot


def record_piece(db, edition_id, chapter, request_id, samples):
    digest = sample_digest(encode_json(samples))
    request = reserve_record_request(db, request_id, edition_id, chapter, digest)
    if request.result is not None:
        return request.result
    edition, span = get_published_span(db, edition_id, chapter)
    sample_bytes = encode_samples(cut_samples(samples, span))
    if lecture_is_closing(db, edition.lecture):
        raise Problem('lecture_closed', lecture=edition.lecture)
    slot = get_slot(db)
    if slot is not None and not slot.releasable:
        return {'status': 'slot_busy', 'piece_id': slot.piece_id, 'request_id': request_id}
    origin = append_recording(db, request_id, edition, span, digest)
    replace_slot(db, origin.piece_id, sample_bytes)
    return finish_request(db, 'record', request_id, {'status': 'recorded', 'origin': origin.as_dict()})
