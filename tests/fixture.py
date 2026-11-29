import json
import socket
import tempfile
import unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from threading import Event

from common import loopback_url, request_json, serving
from listen.service import ListenHandler, create_listener
from record.service import SourceHandler, create_source


LECTURE = '河湾公益讲堂'
CHAPTERS = [{'name': '开场', 'beats': 2}, {'name': '示范', 'beats': 3}]
F_SAMPLES = [11, -7]
G_SAMPLES = [20, 0, -4]


class ResponseCheckpoint:
    def __init__(self, drop):
        self.arrived = Event()
        self.resume = Event()
        self.drop = drop

    def intercept(self, handler):
        self.arrived.set()
        if self.resume.wait(15) and not self.drop:
            return False
        handler.close_connection = True
        try:
            handler.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        return True


class CheckpointResponses:
    def respond(self, path, result):
        checkpoint = self.server.checkpoints.get(path)
        if checkpoint is None or not checkpoint.intercept(self):
            super().respond(path, result)


class CheckpointSource(CheckpointResponses, SourceHandler):
    pass


class CheckpointListener(CheckpointResponses, ListenHandler):
    pass


class ServicePair:
    def __init__(self, directory):
        self.paths = {side: Path(directory) / f'{side}.sqlite3' for side in ('source', 'listener')}
        self.ports = {'source': 0, 'listener': 0}
        self.servers = {}
        self.running = {}

    def start(self, side):
        if side == 'source':
            server = create_source(self.paths[side], self.ports[side], self.ports['listener'], CheckpointSource)
        else:
            server = create_listener(self.paths[side], self.ports[side], self.ports['source'], CheckpointListener)
        self.ports[side] = server.server_port
        server.checkpoints = {}
        lifetime = ExitStack()
        lifetime.enter_context(serving(server))
        self.servers[side] = server
        self.running[side] = lifetime
        if 'source' in self.servers and 'listener' in self.servers:
            self.servers['source'].peer = loopback_url(self.ports['listener'])
            self.servers['listener'].peer = loopback_url(self.ports['source'])

    def stop(self, side):
        lifetime = self.running.pop(side, None)
        if lifetime is not None:
            lifetime.close()
            del self.servers[side]

    def restart(self, side):
        self.stop(side)
        self.start(side)

    def call(self, side, path, body=None, **query):
        return request_json(loopback_url(self.ports[side]), path, body=body, query=query or None)

    def source(self, path, body=None, **query):
        return self.call('source', path, body, **query)

    def listener(self, path, body=None, **query):
        return self.call('listener', path, body, **query)

    @contextmanager
    def hold_response(self, side, path, *, drop=False):
        gates = self.servers[side].checkpoints
        gate = ResponseCheckpoint(drop)
        gates[path] = gate
        try:
            yield gate
        finally:
            del gates[path]
            gate.resume.set()


class LectureTestCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.pair = ServicePair(directory)
        self.pair.start('source')
        self.addCleanup(self.pair.stop, 'source')
        self.pair.start('listener')
        self.addCleanup(self.pair.stop, 'listener')

    def prepare(self):
        result = self.pair.source('/prepare', {'lecture': LECTURE, 'request_id': 'draft-day', 'chapters': CHAPTERS})
        self.assertEqual(result['status'], 'published')
        self.edition_id = result['edition_id']
        return result

    def record(self, request_id, chapter, samples):
        return self.pair.source('/record', {
            'edition_id': self.edition_id, 'request_id': request_id, 'chapter': chapter, 'samples': samples,
        })

    def record_f(self):
        result = self.record('rF', '开场', F_SAMPLES)
        self.assertEqual(result['status'], 'recorded')
        return result['origin']

    def record_g(self):
        return self.record('rG', '示范', G_SAMPLES)

    def claim(self, piece_id, seat, request_id):
        result = self.pair.listener('/claim', {'piece_id': piece_id, 'seat': seat, 'request_id': request_id})
        self.assertEqual(result['status'], 'claimed')
        self.assertEqual((result['piece_id'], result['seat']), (piece_id, seat))
        return result['token']

    def withdraw(self, token, seat, request_id):
        return self.pair.listener('/withdraw', {'token': token, 'seat': seat, 'request_id': request_id})

    def receive(self, piece_id, request_id):
        return self.pair.listener('/receive', {'piece_id': piece_id, 'request_id': request_id})

    def play(self, token):
        return self.pair.listener('/play', {'token': token})

    def assert_played(self, result, origin, samples, sample_json):
        self.assertEqual(result['status'], 'played')
        self.assertEqual(result['origin'], origin)
        self.assertEqual(result['samples'], samples)
        self.assertEqual(result['sample_json'], sample_json)


def scenario(case_id, input_value, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id,
        'input': input_value,
        'expected': expected,
        'actual': actual,
        'downstream_expected': downstream_expected,
        'downstream_actual': downstream_actual,
        'code_paths': code_paths,
        'oracle': oracle,
    }, ensure_ascii=True, separators=(',', ':')), flush=True)
