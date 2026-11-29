import argparse

from claims.eligibility import ADMISSION_SCHEMA, close_admissions
from claims.issue import issue_claim
from claims.lookup import (
    CLAIM_SCHEMA, get_claim, get_claim_request, get_withdraw_request, list_piece_claims,
)
from claims.withdraw import withdraw_claim
from common import (
    JsonHandler, JsonServer, PeerUnavailable, Problem, initialize, open_db, require_key,
    saved_reply, transaction,
)
from listen.custody import CUSTODY_SCHEMA, load_copy
from listen.playback import PLAY_SCHEMA, list_play_results, play_claim
from listen.quotes import (
    QUOTE_SCHEMA, approve_quote, decide_quote_issue, preview_quote, read_quote_facts, veto_quote,
)
from listen.receipts import RECEIPT_SCHEMA
from listen.receive import query_receive, read_release_facts, submit_receive


def initialize_listener(db_path):
    initialize(db_path, CLAIM_SCHEMA, ADMISSION_SCHEMA, CUSTODY_SCHEMA, RECEIPT_SCHEMA, PLAY_SCHEMA,
               QUOTE_SCHEMA)


def read_close_snapshot(db, piece_ids):
    if not isinstance(piece_ids, list) or not piece_ids:
        raise Problem('invalid_request', field='piece_ids')
    for piece_id in piece_ids:
        require_key(piece_id, 'piece_id')
    if len(set(piece_ids)) != len(piece_ids):
        raise Problem('invalid_request', field='piece_ids')
    pieces = {}
    unsettled = False
    for piece_id in piece_ids:
        played_tokens = list_play_results(db, piece_id)
        claims = []
        for claim in list_piece_claims(db, piece_id):
            withdrawal = None
            if claim.withdrawal_id is not None:
                withdrawal = get_withdraw_request(db, claim.withdrawal_id).result
            played = claim.token in played_tokens
            claims.append({
                'token': claim.token,
                'seat': claim.seat,
                'claim_request_id': claim.issue_request_id,
                'played': played,
                'withdrawal': withdrawal,
            })
            unsettled = unsettled or (not played and withdrawal is None)
        pieces[piece_id] = claims
    if not unsettled:
        close_admissions(db, piece_ids)
    return {'status': 'snapshot', 'pieces': pieces, 'admission_closed': not unsettled}


class ListenHandler(JsonHandler):
    routes = {
        ('POST', '/claim'): 'claim',
        ('GET', '/claim-request'): 'claim_request',
        ('GET', '/claim-status'): 'claim_status',
        ('POST', '/withdraw'): 'withdraw',
        ('GET', '/withdraw-request'): 'withdraw_request',
        ('POST', '/receive'): 'receive',
        ('GET', '/receive-request'): 'receive_request',
        ('POST', '/release-facts'): 'release_facts',
        ('POST', '/play'): 'play',
        ('POST', '/close-snapshot'): 'close_snapshot',
        ('POST', '/quote-preview'): 'quote_preview',
        ('POST', '/quote-approve'): 'quote_approve',
        ('POST', '/quote-veto'): 'quote_veto',
        ('POST', '/quote-facts'): 'quote_facts',
        ('POST', '/quote-issue'): 'quote_issue',
    }

    def claim(self, piece_id, seat, request_id):
        require_key(piece_id, 'piece_id')
        with open_db(self.server.db_path) as db:
            with transaction(db):
                result = issue_claim(db, piece_id, seat, request_id, source_verified=load_copy(db, piece_id) is not None)
            if result is not None:
                return result
            try:
                source = self.peer_request('/origin', query={'piece_id': piece_id})
            except PeerUnavailable:
                return {'status': 'pending', 'request_id': request_id}
            if source.get('status') != 'found' or source.get('origin', {}).get('piece_id') != piece_id:
                return {'status': 'unknown_piece', 'piece_id': piece_id}
            with transaction(db):
                return issue_claim(db, piece_id, seat, request_id, source_verified=True)

    def claim_request(self, request_id):
        with open_db(self.server.db_path) as db:
            return saved_reply(get_claim_request(db, request_id), request_id)

    def claim_status(self, token):
        with open_db(self.server.db_path) as db:
            claim = get_claim(db, token)
            if claim is None:
                raise Problem('unknown_claim', token=token)
            result = claim.issue_reply()
            result['status'] = 'active' if claim.withdrawal_id is None else 'withdrawn'
            result['withdrawal_id'] = claim.withdrawal_id
            return result

    def withdraw(self, token, seat, request_id):
        with open_db(self.server.db_path) as db, transaction(db):
            return withdraw_claim(db, token, seat, request_id)

    def withdraw_request(self, request_id):
        with open_db(self.server.db_path) as db:
            return saved_reply(get_withdraw_request(db, request_id), request_id)

    def receive(self, piece_id, request_id):
        with open_db(self.server.db_path) as db:
            with transaction(db):
                result = submit_receive(db, piece_id, request_id)
            if result is not None:
                return result
            try:
                observed = self.peer_request('/sample', query={'piece_id': piece_id})
            except PeerUnavailable:
                observed = None
            with transaction(db):
                result = submit_receive(db, piece_id, request_id, observed)
            if result is None:
                return {'status': 'pending', 'piece_id': piece_id, 'request_id': request_id}
            return result

    def receive_request(self, request_id):
        with open_db(self.server.db_path) as db:
            return query_receive(db, request_id)

    def release_facts(self, piece_id, request_id=None):
        with open_db(self.server.db_path) as db, transaction(db):
            return read_release_facts(db, piece_id, request_id)

    def play(self, token):
        with open_db(self.server.db_path) as db, transaction(db):
            return play_claim(db, token)

    def close_snapshot(self, piece_ids):
        with open_db(self.server.db_path) as db, transaction(db):
            return read_close_snapshot(db, piece_ids)

    def quote_preview(self, quote_id, token, start, end):
        with open_db(self.server.db_path) as db, transaction(db):
            return preview_quote(db, quote_id, token, start, end)

    def quote_approve(self, quote_id, token, preview_id):
        with open_db(self.server.db_path) as db, transaction(db):
            return approve_quote(db, quote_id, token, preview_id)

    def quote_veto(self, quote_id, token):
        with open_db(self.server.db_path) as db, transaction(db):
            return veto_quote(db, quote_id, token)

    def quote_facts(self, quote_id):
        with open_db(self.server.db_path) as db, transaction(db, write=False):
            return read_quote_facts(db, quote_id)

    def quote_issue(self, quote_id):
        with open_db(self.server.db_path) as db, transaction(db):
            return decide_quote_issue(db, quote_id)


def create_listener(db_path, port, peer_port, handler=ListenHandler):
    initialize_listener(db_path)
    return JsonServer(port, handler, db_path, peer_port)


def run_listener(db_path, port, peer_port):
    with create_listener(db_path, port, peer_port) as server:
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description='Run the loopback listening service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--peer-port', type=int, required=True)
    args = parser.parse_args()
    try:
        run_listener(args.db, args.port, args.peer_port)
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
