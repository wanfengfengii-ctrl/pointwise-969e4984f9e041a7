import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from common import loopback_url, request_json, serving
from listen.service import create_listener
from record.service import create_source


def expect(actual, expected):
    if actual != expected:
        raise AssertionError(f'expected {expected!r}, received {actual!r}')


def run_demo(directory):
    schedule = json.loads(Path(__file__).with_name('lecture.json').read_text(encoding='utf-8'))
    lecture = schedule['lecture']
    with create_source(directory / 'source.sqlite3', 0, 0) as source:
        with create_listener(directory / 'listener.sqlite3', 0, source.server_port) as listener:
            source.peer = loopback_url(listener.server_port)
            with serving(source), serving(listener):
                run_day(loopback_url(source.server_port), loopback_url(listener.server_port), schedule, lecture)


def run_day(source, listener, schedule, lecture):
    edition = request_json(source, '/prepare', body={
        'lecture': lecture, 'request_id': 'demo-draft', 'chapters': schedule['chapters'],
    })
    expect(edition['status'], 'published')
    spans = [{'name': '开场', 'start': 0, 'end': 2}, {'name': '示范', 'start': 2, 'end': 5}]
    expect(edition['chapters'], spans)
    first = request_json(source, '/record', body={
        'edition_id': edition['edition_id'], 'request_id': 'demo-rF', 'chapter': '开场',
        'samples': schedule['samples']['开场'],
    })
    expect(first['status'], 'recorded')
    origin = first['origin']
    piece_id = origin['piece_id']
    tokens = {}
    for seat in ('A', 'B'):
        claim = request_json(listener, '/claim', body={'piece_id': piece_id, 'seat': seat, 'request_id': f'demo-c{seat}'})
        expect(claim['status'], 'claimed')
        tokens[seat] = claim['token']
    withdrawal = request_json(listener, '/withdraw', body={
        'token': tokens['A'], 'seat': 'A', 'request_id': 'demo-wA',
    })
    expect(withdrawal['status'], 'withdrawn')
    receipt = request_json(listener, '/receive', body={'piece_id': piece_id, 'request_id': 'demo-hF'})
    expect(receipt['status'], 'received')
    expect(request_json(listener, '/receive-request', query={'request_id': 'demo-hF'}), receipt)
    second = request_json(source, '/record', body={
        'edition_id': edition['edition_id'], 'request_id': 'demo-rG', 'chapter': '示范',
        'samples': schedule['samples']['示范'],
    })
    expect(second['status'], 'recorded')
    slot = request_json(source, '/slot')
    expect(slot['origin'], second['origin'])
    expect(slot['sample_json'], '[20,0,-4]')
    a = request_json(listener, '/play', body={'token': tokens['A']})
    b = request_json(listener, '/play', body={'token': tokens['B']})
    expect(a['status'], 'withdrawn')
    expect(b['status'], 'played')
    expect(b['origin'], origin)
    expect(b['sample_json'], '[11,-7]')
    expect(b['samples'], [11, -7])
    sealed = request_json(source, '/seal', body={'lecture': lecture, 'request_id': 'demo-close'})
    expect(sealed['status'], 'sealed')
    archive = sealed['archive']
    expect(request_json(source, '/archive', query={'archive_id': archive['archive_id']}), sealed)
    entries = archive['entries']
    expect([item['origin'] for item in entries], [origin, second['origin']])
    expect([item['origin']['capture_order'] for item in entries], [1, 2])
    expect([seat['status'] for seat in entries[0]['seats']], ['withdrawn', 'played'])
    expect([seat['status'] for seat in entries[1]['seats']], ['unclaimed', 'unclaimed'])
    print(json.dumps({'edition': edition, 'recordings': [first, second], 'custody': receipt,
                      'playback': b, 'archive': archive}, ensure_ascii=False, indent=2))
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': 'v8',
        'input': schedule,
        'expected': {'spans': spans, 'F': '[11,-7]', 'G': '[20,0,-4]'},
        'actual': {'spans': edition['chapters'], 'F': b['sample_json'], 'G': slot['sample_json']},
        'downstream_expected': {'order': [1, 2], 'seats': [['withdrawn', 'played'], ['unclaimed', 'unclaimed']]},
        'downstream_actual': {'order': [entry['origin']['capture_order'] for entry in entries],
                              'seats': [[seat['status'] for seat in entry['seats']] for entry in entries]},
        'code_paths': ['program/timing.py', 'record/capture.py', 'listen/receive.py', 'listen/playback.py', 'close/seal.py'],
        'oracle': 'Add the two chapter lengths by hand. Compare the two literal sample arrays. A withdraws, B plays F, and nobody claims G.',
    }, ensure_ascii=True, separators=(',', ':')))
    run_quotes(source, listener, tokens['B'], origin)


def run_quotes(source, listener, token, origin):
    preview = request_json(listener, '/quote-preview', body={
        'quote_id': 'demo-quote', 'token': token, 'start': 0, 'end': 1,
    })
    expect(preview, {'status': 'previewed', 'quote_id': 'demo-quote', 'preview_id': 'preview:demo-quote',
                     'origin': origin, 'start': 0, 'end': 1, 'samples': [11]})
    approved = request_json(listener, '/quote-approve', body={
        'quote_id': 'demo-quote', 'token': token, 'preview_id': preview['preview_id'],
    })
    expect(approved, {'status': 'approved', 'quote_id': 'demo-quote'})
    issued = request_json(source, '/quote-publish', body={'quote_id': 'demo-quote'})
    expect(issued, {'status': 'issued', 'quote_id': 'demo-quote', 'preview_id': preview['preview_id'],
                    'origin': origin, 'start': 0, 'end': 1, 'samples': [11]})
    expect(request_json(source, '/quote', query={'quote_id': 'demo-quote'}), issued)
    late_veto = request_json(listener, '/quote-veto', body={'quote_id': 'demo-quote', 'token': token})
    expect(late_veto['status'], 'already_issued')
    second = request_json(listener, '/quote-preview', body={
        'quote_id': 'demo-quote-2', 'token': token, 'start': 1, 'end': 2,
    })
    expect(second['samples'], [-7])
    expect(request_json(listener, '/quote-approve', body={
        'quote_id': 'demo-quote-2', 'token': token, 'preview_id': second['preview_id'],
    })['status'], 'approved')
    veto = request_json(listener, '/quote-veto', body={'quote_id': 'demo-quote-2', 'token': token})
    expect(veto, {'status': 'vetoed', 'quote_id': 'demo-quote-2'})
    blocked = request_json(source, '/quote-publish', body={'quote_id': 'demo-quote-2'})
    expect(blocked, {'status': 'vetoed', 'quote_id': 'demo-quote-2'})
    expect(request_json(source, '/quote', query={'quote_id': 'demo-quote-2'}), blocked)
    print(json.dumps({'quote_issued': issued, 'quote_vetoed': blocked}, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description='Exercise the lecture workflow through loopback HTTP')
    parser.add_argument('--state-dir', type=Path)
    arguments = parser.parse_args()
    if arguments.state_dir is not None:
        arguments.state_dir.mkdir(parents=True, exist_ok=True)
        run_demo(arguments.state_dir)
    else:
        with TemporaryDirectory(prefix='lecture-demo-') as directory:
            run_demo(Path(directory))


if __name__ == '__main__':
    main()
