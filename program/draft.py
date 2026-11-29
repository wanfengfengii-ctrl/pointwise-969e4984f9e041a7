import json
from dataclasses import dataclass

from common import Problem, encode_json, finish_request, require_key, reserve_request


DRAFT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY,
    lecture TEXT NOT NULL,
    chapters TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class Draft:
    draft_id: str
    lecture: str
    chapters: list

    def reply(self):
        return {
            'status': 'registered',
            'draft_id': self.draft_id,
            'lecture': self.lecture,
            'chapters': self.chapters,
        }


def register_draft(db, lecture, request_id, chapters):
    require_key(lecture, 'lecture')
    saved = reserve_request(db, 'draft', request_id, {'lecture': lecture, 'chapters': chapters})
    if saved.result is not None:
        return saved.result
    if not isinstance(chapters, list):
        raise Problem('invalid_draft', field='chapters')
    draft = Draft(f'draft:{request_id}', lecture, chapters)
    db.execute(
        'INSERT INTO drafts (draft_id, lecture, chapters) VALUES (?, ?, ?)',
        (draft.draft_id, lecture, encode_json(chapters).decode('utf-8')),
    )
    return finish_request(db, 'draft', request_id, draft.reply())


def load_draft(db, draft_id):
    require_key(draft_id, 'draft_id')
    row = db.execute('SELECT * FROM drafts WHERE draft_id = ?', (draft_id,)).fetchone()
    if row is None:
        raise Problem('unknown_draft', draft_id=draft_id)
    return Draft(row['draft_id'], row['lecture'], json.loads(row['chapters']))
