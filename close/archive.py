import json
from dataclasses import dataclass

from common import Problem, encode_json, finish_request, get_request, require_key, reserve_request


ARCHIVE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS closing_lectures (
    lecture TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS lecture_archives (
    archive_id TEXT PRIMARY KEY,
    lecture TEXT NOT NULL UNIQUE REFERENCES closing_lectures(lecture),
    document TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class ArchivePackage:
    archive_id: str
    lecture: str
    first_request_id: str
    entries: list[dict]

    def document(self):
        return {
            'archive_id': self.archive_id,
            'lecture': self.lecture,
            'first_request_id': self.first_request_id,
            'entries': self.entries,
        }

    def reply(self):
        return {'status': 'sealed', 'archive': self.document()}


def get_seal_request(db, request_id):
    require_key(request_id, 'request_id')
    return get_request(db, 'seal', request_id)


def reserve_seal_request(db, lecture, request_id):
    require_key(lecture, 'lecture')
    return reserve_request(db, 'seal', request_id, {'lecture': lecture})


def begin_lecture_close(db, lecture):
    db.execute('INSERT OR IGNORE INTO closing_lectures (lecture) VALUES (?)', (lecture,))


def lecture_is_closing(db, lecture):
    return db.execute('SELECT 1 FROM closing_lectures WHERE lecture = ?', (lecture,)).fetchone() is not None


def archive_for_lecture(db, lecture):
    row = db.execute('SELECT document FROM lecture_archives WHERE lecture = ?', (lecture,)).fetchone()
    return None if row is None else ArchivePackage(**json.loads(row['document']))


def finish_seal_request(db, request_id, archive):
    return finish_request(db, 'seal', request_id, archive.reply())


def store_archive(db, archive, request_id):
    db.execute(
        'INSERT INTO lecture_archives (archive_id, lecture, document) VALUES (?, ?, ?)',
        (archive.archive_id, archive.lecture, encode_json(archive.document()).decode('utf-8')),
    )
    return finish_seal_request(db, request_id, archive)


def read_archive(db, archive_id):
    require_key(archive_id, 'archive_id')
    row = db.execute('SELECT document FROM lecture_archives WHERE archive_id = ?', (archive_id,)).fetchone()
    if row is None:
        raise Problem('unknown_archive', archive_id=archive_id)
    return ArchivePackage(**json.loads(row['document']))
