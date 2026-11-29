import json

from common import encode_json
from record.journal import get_origin


QUOTE_DECISION_SCHEMA = '''
CREATE TABLE IF NOT EXISTS quote_decisions (
    quote_id TEXT PRIMARY KEY,
    state TEXT NOT NULL CHECK(state IN ('issued', 'vetoed')),
    certificate TEXT
);
'''


def get_quote_decision(db, quote_id):
    row = db.execute(
        'SELECT state, certificate FROM quote_decisions WHERE quote_id = ?', (quote_id,),
    ).fetchone()
    if row is None:
        return None
    if row['state'] == 'vetoed':
        return {'status': 'vetoed', 'quote_id': quote_id}
    return json.loads(row['certificate'])


def store_quote_decision(db, quote_id, reply):
    if reply['status'] == 'issued':
        db.execute(
            'INSERT OR IGNORE INTO quote_decisions (quote_id, state, certificate) VALUES (?, ?, ?)',
            (quote_id, 'issued', encode_json(reply).decode('utf-8')),
        )
    else:
        db.execute(
            'INSERT OR IGNORE INTO quote_decisions (quote_id, state, certificate) VALUES (?, ?, ?)',
            (quote_id, 'vetoed', None),
        )
    return reply


def certificate_from_facts(db, quote_id, facts):
    if not isinstance(facts, dict) or facts.get('quote_id') != quote_id:
        return None
    preview_id = facts.get('preview_id')
    if not isinstance(preview_id, str) or not preview_id.strip():
        return None
    origin = facts.get('origin')
    if not isinstance(origin, dict):
        return None
    piece_id = origin.get('piece_id')
    if not isinstance(piece_id, str) or not piece_id.strip():
        return None
    journal = get_origin(db, piece_id)
    if journal is None or journal.as_dict() != origin:
        return None
    start = facts.get('start')
    end = facts.get('end')
    if type(start) is not int or type(end) is not int:
        return None
    if not journal.start <= start < end <= journal.end:
        return None
    samples = facts.get('samples')
    if not isinstance(samples, list) or len(samples) != end - start:
        return None
    if any(type(sample) is not int for sample in samples):
        return None
    return {
        'status': 'issued',
        'quote_id': quote_id,
        'preview_id': preview_id,
        'origin': journal.as_dict(),
        'start': start,
        'end': end,
        'samples': samples,
    }


def apply_quote_facts(db, quote_id, facts):
    status = facts.get('status') if isinstance(facts, dict) else None
    if status == 'vetoed' and facts.get('quote_id') == quote_id:
        return store_quote_decision(db, quote_id, {'status': 'vetoed', 'quote_id': quote_id})
    if status == 'issued':
        certificate = certificate_from_facts(db, quote_id, facts)
        if certificate is not None:
            return store_quote_decision(db, quote_id, certificate)
    return None
