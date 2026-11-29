from dataclasses import dataclass


SLOT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS recording_slot (
    slot_id INTEGER PRIMARY KEY CHECK(slot_id = 1),
    piece_id TEXT NOT NULL REFERENCES recordings(piece_id),
    sample_bytes BLOB NOT NULL,
    releasable INTEGER NOT NULL CHECK(releasable IN (0, 1))
);
'''


@dataclass(frozen=True)
class SlotOccupancy:
    piece_id: str
    sample_bytes: bytes
    releasable: bool


def get_slot(db):
    row = db.execute('SELECT piece_id, sample_bytes, releasable FROM recording_slot WHERE slot_id = 1').fetchone()
    if row is None:
        return None
    return SlotOccupancy(row['piece_id'], row['sample_bytes'], bool(row['releasable']))


def mark_slot_releasable(db, piece_id):
    update = db.execute(
        'UPDATE recording_slot SET releasable = 1 WHERE slot_id = 1 AND piece_id = ?',
        (piece_id,),
    )
    return update.rowcount == 1


def replace_slot(db, piece_id, sample_bytes):
    update = db.execute(
        '''INSERT INTO recording_slot (slot_id, piece_id, sample_bytes, releasable) VALUES (1, ?, ?, 0)
           ON CONFLICT(slot_id) DO UPDATE SET piece_id = excluded.piece_id,
               sample_bytes = excluded.sample_bytes, releasable = 0
           WHERE recording_slot.releasable = 1''',
        (piece_id, sample_bytes),
    )
    if update.rowcount != 1:
        raise RuntimeError('attempted to replace an unreleased recording slot')
