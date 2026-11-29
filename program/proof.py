import json
from dataclasses import asdict, dataclass

from common import Problem, encode_json, require_key
from program.draft import load_draft
from program.timing import ChapterSpan, compute_spans


PROOF_SCHEMA = '''
CREATE TABLE IF NOT EXISTS proofs (
    draft_id TEXT PRIMARY KEY REFERENCES drafts(draft_id),
    chapters TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class Proof:
    draft_id: str
    chapters: tuple[ChapterSpan, ...]

    def reply(self):
        return {
            'status': 'proofed',
            'draft_id': self.draft_id,
            'chapters': [asdict(chapter) for chapter in self.chapters],
        }


def proof_edition(db, draft_id):
    draft = load_draft(db, draft_id)
    existing = get_proof(db, draft_id)
    if existing is not None:
        return existing
    try:
        chapters = compute_spans(draft.chapters)
    except Problem as error:
        error.body['draft_id'] = draft_id
        raise
    proof = Proof(draft_id, chapters)
    db.execute(
        'INSERT INTO proofs (draft_id, chapters) VALUES (?, ?)',
        (draft_id, encode_json(proof.reply()['chapters']).decode('utf-8')),
    )
    return proof


def get_proof(db, draft_id):
    require_key(draft_id, 'draft_id')
    row = db.execute('SELECT chapters FROM proofs WHERE draft_id = ?', (draft_id,)).fetchone()
    if row is None:
        return None
    return Proof(draft_id, tuple(ChapterSpan(**chapter) for chapter in json.loads(row['chapters'])))
