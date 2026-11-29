from claims.eligibility import check_playback_claim
from listen.custody import load_copy


PLAY_SCHEMA = '''
CREATE TABLE IF NOT EXISTS successful_plays (
    token TEXT PRIMARY KEY REFERENCES seat_claims(token)
);
'''


def play_claim(db, token):
    claim = check_playback_claim(db, token)
    copy = load_copy(db, claim.piece_id)
    if copy is None:
        return {'status': 'awaiting_delivery', 'token': token, 'piece_id': claim.piece_id, 'seat': claim.seat}
    result = copy.playback(token, claim.seat)
    db.execute('INSERT OR IGNORE INTO successful_plays (token) VALUES (?)', (token,))
    return result


def list_play_results(db, piece_id):
    rows = db.execute(
        '''SELECT plays.token FROM successful_plays AS plays
           JOIN seat_claims AS claims ON claims.token = plays.token WHERE claims.piece_id = ?''',
        (piece_id,),
    )
    return {row['token'] for row in rows}
