import argparse

from close.archive import ARCHIVE_SCHEMA, get_seal_request, read_archive
from close.seal import seal_lecture
from common import (
    JsonHandler, JsonServer, PeerUnavailable, Problem, initialize, open_db, require_key,
    saved_reply, transaction,
)
from program.catalog import CATALOG_SCHEMA, get_current_edition, get_edition
from program.draft import DRAFT_SCHEMA, load_draft, register_draft
from program.proof import PROOF_SCHEMA, get_proof, proof_edition
from program.release import publish_edition
from record.capture import record_piece
from record.cut import decode_samples
from record.journal import JOURNAL_SCHEMA, get_origin, get_record_request, list_recordings
from record.quotes import (
    QUOTE_DECISION_SCHEMA, apply_quote_facts, certificate_from_facts, get_quote_decision,
)
from record.release import apply_release, evaluate_release
from record.slot import SLOT_SCHEMA, get_slot


def initialize_source(db_path):
    initialize(db_path, DRAFT_SCHEMA, PROOF_SCHEMA, CATALOG_SCHEMA, JOURNAL_SCHEMA, SLOT_SCHEMA,
               ARCHIVE_SCHEMA, QUOTE_DECISION_SCHEMA)


class SourceHandler(JsonHandler):
    routes = {
        ('POST', '/draft'): 'draft',
        ('GET', '/draft'): 'draft_detail',
        ('POST', '/proof'): 'proof',
        ('GET', '/proof'): 'proof_detail',
        ('POST', '/publish'): 'publish',
        ('POST', '/prepare'): 'prepare',
        ('GET', '/edition'): 'edition',
        ('GET', '/current-edition'): 'current_edition',
        ('POST', '/record'): 'record',
        ('GET', '/record-request'): 'record_request',
        ('GET', '/slot'): 'slot',
        ('GET', '/sample'): 'sample',
        ('GET', '/origin'): 'origin',
        ('GET', '/recordings'): 'recordings',
        ('POST', '/confirm'): 'confirm',
        ('POST', '/seal'): 'seal',
        ('GET', '/seal-request'): 'seal_request',
        ('GET', '/archive'): 'archive',
        ('POST', '/quote-publish'): 'quote_publish',
        ('GET', '/quote'): 'quote_detail',
    }

    def draft(self, lecture, request_id, chapters):
        with open_db(self.server.db_path) as db, transaction(db):
            return register_draft(db, lecture, request_id, chapters)

    def draft_detail(self, draft_id):
        with open_db(self.server.db_path) as db:
            return load_draft(db, draft_id).reply()

    def proof(self, draft_id):
        with open_db(self.server.db_path) as db, transaction(db):
            return proof_edition(db, draft_id).reply()

    def proof_detail(self, draft_id):
        with open_db(self.server.db_path) as db:
            load_draft(db, draft_id)
            proof = get_proof(db, draft_id)
            if proof is None:
                return {'status': 'proof_required', 'draft_id': draft_id}
            return proof.reply()

    def publish(self, draft_id):
        with open_db(self.server.db_path) as db, transaction(db):
            return publish_edition(db, draft_id).reply()

    def prepare(self, lecture, request_id, chapters):
        draft = self.draft(lecture, request_id, chapters)
        self.proof(draft['draft_id'])
        return self.publish(draft['draft_id'])

    def edition(self, edition_id):
        with open_db(self.server.db_path) as db:
            edition = get_edition(db, edition_id)
            if edition is None:
                raise Problem('unknown_edition', edition_id=edition_id)
            return edition.reply()

    def current_edition(self, lecture):
        with open_db(self.server.db_path) as db:
            return get_current_edition(db, lecture).reply()

    def record(self, edition_id, chapter, request_id, samples):
        with open_db(self.server.db_path) as db:
            with transaction(db):
                result = record_piece(db, edition_id, chapter, request_id, samples)
            if result['status'] != 'slot_busy':
                return result
            confirmation = self.confirm(result['piece_id'])
            if confirmation['status'] not in {'released', 'stale'}:
                return result
            with transaction(db):
                return record_piece(db, edition_id, chapter, request_id, samples)

    def record_request(self, request_id):
        with open_db(self.server.db_path) as db:
            return saved_reply(get_record_request(db, request_id), request_id)

    def slot(self):
        with open_db(self.server.db_path) as db, transaction(db, write=False):
            slot = get_slot(db)
            if slot is None:
                return {'status': 'empty'}
            origin = get_origin(db, slot.piece_id)
            return self._sample_reply('occupied', origin, slot, releasable=slot.releasable)

    def sample(self, piece_id):
        with open_db(self.server.db_path) as db, transaction(db, write=False):
            origin = get_origin(db, piece_id)
            if origin is None:
                return {'status': 'unknown_piece', 'piece_id': piece_id}
            slot = get_slot(db)
            if slot is None or slot.piece_id != piece_id:
                return {'status': 'source_gone', 'piece_id': piece_id}
            return self._sample_reply('stored', origin, slot)

    @staticmethod
    def _sample_reply(status, origin, slot, **extra):
        return {
            'status': status,
            'origin': origin.as_dict(),
            'samples': decode_samples(slot.sample_bytes),
            'sample_json': slot.sample_bytes.decode('utf-8'),
            **extra,
        }

    def origin(self, piece_id):
        with open_db(self.server.db_path) as db:
            origin = get_origin(db, piece_id)
            if origin is None:
                raise Problem('unknown_piece', piece_id=piece_id)
            return {'status': 'found', 'origin': origin.as_dict()}

    def recordings(self, lecture):
        with open_db(self.server.db_path) as db:
            return {'status': 'recordings', 'items': [entry.as_dict() for entry in list_recordings(db, lecture)]}

    def confirm(self, piece_id, request_id=None):
        require_key(piece_id, 'piece_id')
        parameters = {'piece_id': piece_id}
        if request_id is not None:
            parameters['request_id'] = require_key(request_id, 'request_id')
        with open_db(self.server.db_path) as db:
            if get_origin(db, piece_id) is None:
                raise Problem('unknown_piece', piece_id=piece_id)
            try:
                facts = self.peer_request('/release-facts', body=parameters)
            except PeerUnavailable:
                return {'status': 'pending', **parameters}
            if facts['status'] == 'request_conflict':
                return facts
            with transaction(db):
                evidence = evaluate_release(db, piece_id, facts, request_id)
                if evidence is None:
                    return {'status': 'pending', **parameters}
                return apply_release(db, evidence)

    def seal(self, lecture, request_id):
        with open_db(self.server.db_path) as db:
            return seal_lecture(db, lecture, request_id, self._close_snapshot)

    def _close_snapshot(self, piece_ids):
        return self.peer_request('/close-snapshot', body={'piece_ids': piece_ids})

    def seal_request(self, request_id):
        with open_db(self.server.db_path) as db:
            return saved_reply(get_seal_request(db, request_id), request_id)

    def archive(self, archive_id):
        with open_db(self.server.db_path) as db:
            return read_archive(db, archive_id).reply()

    def quote_publish(self, quote_id):
        require_key(quote_id, 'quote_id')
        with open_db(self.server.db_path) as db:
            with transaction(db):
                decision = get_quote_decision(db, quote_id)
                if decision is not None:
                    return decision
            try:
                facts = self.peer_request('/quote-facts', body={'quote_id': quote_id})
            except PeerUnavailable:
                return {'status': 'pending', 'quote_id': quote_id}
            with transaction(db):
                reply = apply_quote_facts(db, quote_id, facts)
                if reply is not None:
                    return reply
                issuable = (
                    facts.get('status') == 'approved'
                    and certificate_from_facts(db, quote_id, facts) is not None
                )
            if not issuable:
                return {'status': 'pending', 'quote_id': quote_id}
            try:
                decision_facts = self.peer_request('/quote-issue', body={'quote_id': quote_id})
            except PeerUnavailable:
                return {'status': 'pending', 'quote_id': quote_id}
            with transaction(db):
                reply = apply_quote_facts(db, quote_id, decision_facts)
                if reply is not None:
                    return reply
            return {'status': 'pending', 'quote_id': quote_id}

    def quote_detail(self, quote_id):
        require_key(quote_id, 'quote_id')
        with open_db(self.server.db_path) as db:
            with transaction(db):
                decision = get_quote_decision(db, quote_id)
                if decision is not None:
                    return decision
            try:
                facts = self.peer_request('/quote-facts', body={'quote_id': quote_id})
            except PeerUnavailable:
                return {'status': 'pending', 'quote_id': quote_id}
            with transaction(db):
                reply = apply_quote_facts(db, quote_id, facts)
                if reply is not None:
                    return reply
            return {'status': 'pending', 'quote_id': quote_id}


def create_source(db_path, port, peer_port, handler=SourceHandler):
    initialize_source(db_path)
    return JsonServer(port, handler, db_path, peer_port)


def run_source(db_path, port, peer_port):
    with create_source(db_path, port, peer_port) as server:
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description='Run the loopback recording service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--peer-port', type=int, required=True)
    args = parser.parse_args()
    try:
        run_source(args.db, args.port, args.peer_port)
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
