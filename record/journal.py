import json
from dataclasses import asdict, dataclass

from common import encode_json, get_request, require_key, reserve_request


JOURNAL_SCHEMA = '''
CREATE TABLE IF NOT EXISTS recordings (
    piece_id TEXT PRIMARY KEY,
    lecture TEXT NOT NULL,
    capture_order INTEGER NOT NULL CHECK(capture_order > 0),
    origin TEXT NOT NULL,
    UNIQUE (lecture, capture_order)
);
'''


@dataclass(frozen=True)
class RecordingOrigin:
    piece_id: str
    lecture: str
    edition_id: str
    chapter: str
    start: int
    end: int
    capture_order: int
    sample_sha256: str

    def as_dict(self):
        return asdict(self)


def reserve_record_request(db, request_id, edition_id, chapter, digest):
    return reserve_request(db, 'record', request_id, {
        'edition_id': edition_id,
        'chapter': chapter,
        'samples_sha256': digest,
    })


def get_record_request(db, request_id):
    require_key(request_id, 'request_id')
    return get_request(db, 'record', request_id)


def append_recording(db, request_id, edition, span, digest):
    next_order = db.execute(
        'SELECT COALESCE(MAX(capture_order), 0) + 1 FROM recordings WHERE lecture = ?',
        (edition.lecture,),
    ).fetchone()[0]
    origin = RecordingOrigin(
        piece_id=f'piece:{request_id}',
        lecture=edition.lecture,
        edition_id=edition.edition_id,
        chapter=span.name,
        start=span.start,
        end=span.end,
        capture_order=next_order,
        sample_sha256=digest,
    )
    db.execute(
        'INSERT INTO recordings (piece_id, lecture, capture_order, origin) VALUES (?, ?, ?, ?)',
        (origin.piece_id, origin.lecture, next_order, encode_json(origin.as_dict()).decode('utf-8')),
    )
    return origin


def get_origin(db, piece_id):
    require_key(piece_id, 'piece_id')
    row = db.execute('SELECT origin FROM recordings WHERE piece_id = ?', (piece_id,)).fetchone()
    return None if row is None else RecordingOrigin(**json.loads(row['origin']))


def list_recordings(db, lecture):
    require_key(lecture, 'lecture')
    rows = db.execute('SELECT origin FROM recordings WHERE lecture = ? ORDER BY capture_order', (lecture,))
    return [RecordingOrigin(**json.loads(row['origin'])) for row in rows]
