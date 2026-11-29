import json
from dataclasses import dataclass

from common import Problem, encode_json
from record.cut import decode_samples, sample_digest
from record.journal import RecordingOrigin


CUSTODY_SCHEMA = '''
CREATE TABLE IF NOT EXISTS custody_copies (
    piece_id TEXT PRIMARY KEY,
    origin TEXT NOT NULL,
    sample_bytes BLOB NOT NULL
);
'''


@dataclass(frozen=True)
class CustodyCopy:
    origin: RecordingOrigin
    sample_bytes: bytes

    def playback(self, token, seat):
        return {
            'status': 'played',
            'token': token,
            'seat': seat,
            'origin': self.origin.as_dict(),
            'samples': decode_samples(self.sample_bytes),
            'sample_json': self.sample_bytes.decode('utf-8'),
        }


def store_copy(db, copy):
    origin = copy.origin
    if sample_digest(copy.sample_bytes) != origin.sample_sha256:
        raise Problem('source_mismatch', piece_id=origin.piece_id)
    existing = load_copy(db, origin.piece_id)
    if existing is not None:
        if existing != copy:
            raise Problem('source_mismatch', piece_id=origin.piece_id)
        return existing
    db.execute(
        'INSERT INTO custody_copies (piece_id, origin, sample_bytes) VALUES (?, ?, ?)',
        (origin.piece_id, encode_json(origin.as_dict()).decode('utf-8'), copy.sample_bytes),
    )
    return copy


def load_copy(db, piece_id):
    row = db.execute('SELECT origin, sample_bytes FROM custody_copies WHERE piece_id = ?', (piece_id,)).fetchone()
    if row is None:
        return None
    return CustodyCopy(RecordingOrigin(**json.loads(row['origin'])), row['sample_bytes'])
