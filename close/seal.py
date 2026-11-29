from close.archive import (
    ArchivePackage, archive_for_lecture, begin_lecture_close, finish_seal_request,
    reserve_seal_request, store_archive,
)
from close.ordering import order_by_capture
from close.reconcile import reconcile_lecture
from common import PeerUnavailable, Problem, transaction
from record.journal import list_recordings


def seal_lecture(db, lecture, request_id, read_snapshot):
    with transaction(db):
        request = reserve_seal_request(db, lecture, request_id)
        if request.result is not None:
            return request.result
        archive = archive_for_lecture(db, lecture)
        if archive is not None:
            return finish_seal_request(db, request_id, archive)
        recordings = order_by_capture(list_recordings(db, lecture))
        if not recordings:
            raise Problem('no_recordings', lecture=lecture)
        begin_lecture_close(db, lecture)
    piece_ids = [origin.piece_id for origin in recordings]
    try:
        snapshot = read_snapshot(piece_ids)
    except PeerUnavailable:
        return {'status': 'pending', 'request_id': request_id}
    facts = reconcile_lecture(recordings, snapshot)
    with transaction(db):
        request = reserve_seal_request(db, lecture, request_id)
        if request.result is not None:
            return request.result
        archive = archive_for_lecture(db, lecture)
        if archive is not None:
            return finish_seal_request(db, request_id, archive)
        if facts.pending_tokens:
            return {'status': 'unsettled', 'request_id': request_id, 'pending_tokens': facts.pending_tokens}
        if snapshot.get('admission_closed') is not True:
            return {'status': 'pending', 'request_id': request_id}
        archive = ArchivePackage(f'archive:{request_id}', lecture, request_id, facts.entries)
        return store_archive(db, archive, request_id)
