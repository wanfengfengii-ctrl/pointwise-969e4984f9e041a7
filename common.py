import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from inspect import signature
from threading import Thread
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


REQUEST_SCHEMA = '''
CREATE TABLE IF NOT EXISTS requests (
    operation TEXT NOT NULL,
    request_id TEXT NOT NULL,
    parameters TEXT NOT NULL,
    result TEXT,
    PRIMARY KEY (operation, request_id)
);
'''


class Problem(Exception):
    def __init__(self, status, **details):
        super().__init__(status)
        self.body = {'status': status, **details}


class PeerUnavailable(Exception):
    pass


def require_key(value, field):
    if not isinstance(value, str) or not value.strip():
        raise Problem('invalid_request', field=field)
    return value


def encode_json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def _reject_non_json_number(value):
    raise ValueError(f'invalid JSON number: {value}')


def decode_json(data):
    return json.loads(data, parse_constant=_reject_non_json_number)


@contextmanager
def open_db(path):
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        yield db
    finally:
        db.close()


@contextmanager
def transaction(db, *, write=True):
    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def initialize(path, *schemas):
    with open_db(path) as db:
        db.execute('PRAGMA journal_mode = WAL')
        script = '\n'.join((REQUEST_SCHEMA, *schemas))
        db.executescript('BEGIN IMMEDIATE;\n' + script + '\nCOMMIT;')


@dataclass(frozen=True)
class SavedRequest:
    parameters: str
    result: dict | None


def get_request(db, operation, request_id):
    row = db.execute(
        'SELECT parameters, result FROM requests WHERE operation = ? AND request_id = ?',
        (operation, request_id),
    ).fetchone()
    if row is None:
        return None
    return SavedRequest(row['parameters'], json.loads(row['result']) if row['result'] is not None else None)


def reserve_request(db, operation, request_id, parameters):
    require_key(request_id, 'request_id')
    encoded = encode_json(parameters).decode('utf-8')
    saved = get_request(db, operation, request_id)
    if saved is not None:
        if saved.parameters != encoded:
            raise Problem('request_conflict', request_id=request_id)
        return saved
    db.execute(
        'INSERT INTO requests (operation, request_id, parameters) VALUES (?, ?, ?)',
        (operation, request_id, encoded),
    )
    return SavedRequest(encoded, None)


def finish_request(db, operation, request_id, result):
    changed = db.execute(
        'UPDATE requests SET result = ? WHERE operation = ? AND request_id = ? AND result IS NULL',
        (encode_json(result).decode('utf-8'), operation, request_id),
    )
    if changed.rowcount != 1:
        raise RuntimeError(f'cannot finish request {operation}/{request_id}')
    return result


def saved_reply(saved, request_id):
    if saved is not None and saved.result is not None:
        return saved.result
    return {'status': 'pending', 'request_id': request_id}


def loopback_url(port):
    return f'http://127.0.0.1:{port}'


def request_json(base, path, *, query=None, body=None, timeout=12):
    url = base + path
    if query is not None:
        url += '?' + urlencode(query)
    request = Request(url, data=None if body is None else encode_json(body))
    if body is not None:
        request.add_header('Content-Type', 'application/json')
    try:
        opener = build_opener(ProxyHandler({}))
        with opener.open(request, timeout=timeout) as response:
            result = decode_json(response.read())
    except (OSError, HTTPException, ValueError) as error:
        raise PeerUnavailable(path) from error
    if not isinstance(result, dict) or not isinstance(result.get('status'), str):
        raise PeerUnavailable(path)
    return result


class JsonServer(ThreadingHTTPServer):
    def __init__(self, port, handler, db_path, peer_port):
        self.db_path = db_path
        self.peer = loopback_url(peer_port)
        super().__init__(('127.0.0.1', port), handler)


class JsonHandler(BaseHTTPRequestHandler):
    routes = {}

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        self._serve('GET')

    def do_POST(self):
        self._serve('POST')

    def _serve(self, method):
        target = urlsplit(self.path)
        try:
            action_name = self.routes.get((method, target.path))
            if action_name is None:
                raise Problem('unknown_route')
            action = getattr(self, action_name)
            parameters = self._parameters(method, target.query)
            try:
                signature(action).bind(**parameters)
            except TypeError as error:
                raise Problem('invalid_request') from error
            result = action(**parameters)
        except Problem as error:
            result = error.body
        try:
            self.respond(target.path, result)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _parameters(self, method, query):
        if method == 'GET':
            fields = parse_qs(query, keep_blank_values=True)
            if any(len(values) != 1 for values in fields.values()):
                raise Problem('invalid_request')
            return {key: values[0] for key, values in fields.items()}
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length <= 0 or query:
                raise ValueError('expected JSON body')
            parameters = decode_json(self.rfile.read(length))
        except (ValueError, RecursionError) as error:
            raise Problem('invalid_request') from error
        if not isinstance(parameters, dict):
            raise Problem('invalid_request')
        return parameters

    def respond(self, path, result):
        data = encode_json(result)
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def peer_request(self, path, *, query=None, body=None):
        return request_json(self.server.peer, path, query=query, body=body, timeout=8)


@contextmanager
def serving(server):
    with server:
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        worker.start()
        try:
            yield server
        finally:
            server.shutdown()
            worker.join()
