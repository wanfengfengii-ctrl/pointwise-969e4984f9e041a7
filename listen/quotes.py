import json
from dataclasses import dataclass

from claims.eligibility import check_playback_claim
from claims.lookup import get_claim
from common import Problem, encode_json, finish_request, require_key, reserve_request
from listen.custody import load_copy
from record.cut import decode_samples
from record.journal import RecordingOrigin


QUOTE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS quote_previews (
    quote_id TEXT PRIMARY KEY,
    preview_id TEXT NOT NULL UNIQUE,
    token TEXT NOT NULL REFERENCES seat_claims(token),
    seat TEXT NOT NULL,
    piece_id TEXT NOT NULL,
    origin TEXT NOT NULL,
    window_start INTEGER NOT NULL,
    window_end INTEGER NOT NULL,
    samples TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quote_outcomes (
    quote_id TEXT PRIMARY KEY REFERENCES quote_previews(quote_id),
    outcome TEXT NOT NULL CHECK(outcome IN ('approved', 'vetoed', 'issued'))
);
'''


@dataclass(frozen=True)
class QuotePreview:
    quote_id: str
    preview_id: str
    token: str
    seat: str
    piece_id: str
    origin: RecordingOrigin
    window_start: int
    window_end: int
    samples: tuple

    def facts(self, status):
        return {
            'status': status,
            'quote_id': self.quote_id,
            'preview_id': self.preview_id,
            'origin': self.origin.as_dict(),
            'start': self.window_start,
            'end': self.window_end,
            'samples': list(self.samples),
        }


def _to_preview(row):
    return QuotePreview(
        quote_id=row['quote_id'],
        preview_id=row['preview_id'],
        token=row['token'],
        seat=row['seat'],
        piece_id=row['piece_id'],
        origin=RecordingOrigin(**json.loads(row['origin'])),
        window_start=row['window_start'],
        window_end=row['window_end'],
        samples=tuple(json.loads(row['samples'])),
    )


def get_quote_preview(db, quote_id):
    row = db.execute('SELECT * FROM quote_previews WHERE quote_id = ?', (quote_id,)).fetchone()
    return None if row is None else _to_preview(row)


def get_quote_outcome(db, quote_id):
    row = db.execute('SELECT outcome FROM quote_outcomes WHERE quote_id = ?', (quote_id,)).fetchone()
    return None if row is None else row['outcome']


def _set_outcome(db, quote_id, outcome):
    db.execute(
        'INSERT OR REPLACE INTO quote_outcomes (quote_id, outcome) VALUES (?, ?)',
        (quote_id, outcome),
    )


def _require_quote_seat(db, preview, token):
    if preview.token == token:
        return
    if get_claim(db, token) is None:
        raise Problem('unknown_claim', token=token)
    raise Problem('wrong_seat', quote_id=preview.quote_id, token=token, seat=preview.seat)


def preview_quote(db, quote_id, token, start, end):
    require_key(token, 'token')
    request = reserve_request(db, 'quote-preview', quote_id, {'token': token, 'start': start, 'end': end})
    if request.result is not None:
        return request.result
    claim = check_playback_claim(db, token)
    copy = load_copy(db, claim.piece_id)
    if copy is None:
        raise Problem('awaiting_delivery', token=token, piece_id=claim.piece_id, seat=claim.seat)
    origin = copy.origin
    if type(start) is not int or type(end) is not int:
        raise Problem('invalid_window', reason='bound_type')
    if not origin.start <= start < end <= origin.end:
        raise Problem('invalid_window', reason='out_of_bounds', start=start, end=end,
                      piece_start=origin.start, piece_end=origin.end)
    samples = decode_samples(copy.sample_bytes)[start - origin.start:end - origin.start]
    preview = QuotePreview(
        quote_id=quote_id,
        preview_id=f'preview:{quote_id}',
        token=claim.token,
        seat=claim.seat,
        piece_id=origin.piece_id,
        origin=origin,
        window_start=start,
        window_end=end,
        samples=tuple(samples),
    )
    db.execute(
        '''INSERT INTO quote_previews
           (quote_id, preview_id, token, seat, piece_id, origin, window_start, window_end, samples)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (preview.quote_id, preview.preview_id, preview.token, preview.seat, preview.piece_id,
         encode_json(origin.as_dict()).decode('utf-8'), start, end, encode_json(samples).decode('utf-8')),
    )
    return finish_request(db, 'quote-preview', quote_id, preview.facts('previewed'))


def approve_quote(db, quote_id, token, preview_id):
    require_key(token, 'token')
    require_key(preview_id, 'preview_id')
    request = reserve_request(db, 'quote-approve', quote_id, {'token': token, 'preview_id': preview_id})
    if request.result is not None:
        return request.result
    preview = get_quote_preview(db, quote_id)
    if preview is None:
        raise Problem('unknown_quote', quote_id=quote_id)
    _require_quote_seat(db, preview, token)
    if preview.preview_id != preview_id:
        raise Problem('preview_mismatch', quote_id=quote_id, preview_id=preview_id)
    outcome = get_quote_outcome(db, quote_id)
    if outcome == 'vetoed':
        raise Problem('vetoed', quote_id=quote_id)
    if outcome is None:
        _set_outcome(db, quote_id, 'approved')
    return finish_request(db, 'quote-approve', quote_id, {'status': 'approved', 'quote_id': quote_id})


def veto_quote(db, quote_id, token):
    require_key(token, 'token')
    request = reserve_request(db, 'quote-veto', quote_id, {'token': token})
    if request.result is not None:
        return request.result
    preview = get_quote_preview(db, quote_id)
    if preview is None:
        raise Problem('unknown_quote', quote_id=quote_id)
    _require_quote_seat(db, preview, token)
    outcome = get_quote_outcome(db, quote_id)
    if outcome is None:
        raise Problem('not_approved', quote_id=quote_id)
    if outcome == 'issued':
        raise Problem('already_issued', quote_id=quote_id)
    if outcome == 'approved':
        _set_outcome(db, quote_id, 'vetoed')
    return finish_request(db, 'quote-veto', quote_id, {'status': 'vetoed', 'quote_id': quote_id})


def read_quote_facts(db, quote_id):
    require_key(quote_id, 'quote_id')
    preview = get_quote_preview(db, quote_id)
    if preview is None:
        return {'status': 'unknown_quote', 'quote_id': quote_id}
    outcome = get_quote_outcome(db, quote_id)
    if outcome is None:
        return {'status': 'not_approved', 'quote_id': quote_id}
    if outcome == 'vetoed':
        return {'status': 'vetoed', 'quote_id': quote_id}
    return preview.facts(outcome)


def decide_quote_issue(db, quote_id):
    require_key(quote_id, 'quote_id')
    preview = get_quote_preview(db, quote_id)
    if preview is None:
        return {'status': 'unknown_quote', 'quote_id': quote_id}
    outcome = get_quote_outcome(db, quote_id)
    if outcome is None:
        return {'status': 'not_approved', 'quote_id': quote_id}
    if outcome == 'vetoed':
        return {'status': 'vetoed', 'quote_id': quote_id}
    if outcome == 'approved':
        _set_outcome(db, quote_id, 'issued')
    return preview.facts('issued')
