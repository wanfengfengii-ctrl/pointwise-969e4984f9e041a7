import json
from dataclasses import asdict, dataclass

from common import Problem, encode_json, require_key
from program.timing import ChapterSpan


CATALOG_SCHEMA = '''
CREATE TABLE IF NOT EXISTS editions (
    edition_id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL UNIQUE REFERENCES drafts(draft_id),
    lecture TEXT NOT NULL,
    chapters TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS current_editions (
    lecture TEXT PRIMARY KEY,
    edition_id TEXT NOT NULL REFERENCES editions(edition_id)
);
'''


@dataclass(frozen=True)
class PublishedEdition:
    edition_id: str
    draft_id: str
    lecture: str
    chapters: tuple[ChapterSpan, ...]

    def reply(self):
        return {
            'status': 'published',
            'edition_id': self.edition_id,
            'draft_id': self.draft_id,
            'lecture': self.lecture,
            'chapters': [asdict(chapter) for chapter in self.chapters],
        }


def store_edition(db, edition):
    existing = get_edition(db, edition.edition_id)
    if existing is not None:
        return existing
    db.execute(
        'INSERT INTO editions (edition_id, draft_id, lecture, chapters) VALUES (?, ?, ?, ?)',
        (edition.edition_id, edition.draft_id, edition.lecture,
         encode_json(edition.reply()['chapters']).decode('utf-8')),
    )
    db.execute(
        '''INSERT INTO current_editions (lecture, edition_id) VALUES (?, ?)
           ON CONFLICT(lecture) DO UPDATE SET edition_id = excluded.edition_id''',
        (edition.lecture, edition.edition_id),
    )
    return edition


def get_edition(db, edition_id):
    require_key(edition_id, 'edition_id')
    row = db.execute('SELECT * FROM editions WHERE edition_id = ?', (edition_id,)).fetchone()
    if row is None:
        return None
    chapters = tuple(ChapterSpan(**chapter) for chapter in json.loads(row['chapters']))
    return PublishedEdition(row['edition_id'], row['draft_id'], row['lecture'], chapters)


def get_current_edition(db, lecture):
    require_key(lecture, 'lecture')
    row = db.execute('SELECT edition_id FROM current_editions WHERE lecture = ?', (lecture,)).fetchone()
    if row is None:
        raise Problem('unknown_lecture', lecture=lecture)
    return get_edition(db, row['edition_id'])


def get_published_span(db, edition_id, chapter):
    require_key(chapter, 'chapter')
    edition = get_edition(db, edition_id)
    if edition is None:
        raise Problem('unknown_edition', edition_id=edition_id)
    for span in edition.chapters:
        if span.name == chapter:
            return edition, span
    raise Problem('unknown_chapter', edition_id=edition_id, chapter=chapter)
