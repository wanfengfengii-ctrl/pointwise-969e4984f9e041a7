from tests.fixture import F_SAMPLES, LECTURE, LectureTestCase, scenario


class CloseTests(LectureTestCase):
    def test_unsettled_claim_blocks_seal_and_original_request_can_continue(self):
        self.prepare()
        origin = self.record_f()
        a = self.claim(origin['piece_id'], 'A', 'cA')
        b = self.claim(origin['piece_id'], 'B', 'cB')
        withdrawal = self.withdraw(a, 'A', 'wA')
        self.assertEqual(withdrawal['status'], 'withdrawn')
        request = {'lecture': LECTURE, 'request_id': 'seal-day'}
        early = self.pair.source('/seal', request)
        self.assertEqual(early, {'status': 'unsettled', 'request_id': 'seal-day', 'pending_tokens': [b]})
        self.assertEqual(self.pair.source('/archive', archive_id='archive:seal-day')['status'], 'unknown_archive')
        self.assertEqual(self.pair.source('/seal-request', request_id='seal-day')['status'], 'pending')
        self.assertEqual(self.pair.source('/seal', {'lecture': 'other', 'request_id': 'seal-day'})['status'], 'request_conflict')
        self.assertEqual(self.record_g()['status'], 'lecture_closed')
        self.assertEqual(self.receive(origin['piece_id'], 'hF')['status'], 'received')
        self.assert_played(self.play(b), origin, F_SAMPLES, '[11,-7]')
        sealed = self.pair.source('/seal', request)
        self.assertEqual(sealed['status'], 'sealed')
        self.assertEqual(sealed['archive']['entries'], [{'origin': origin, 'seats': [
            {'seat': 'A', 'token': a, 'claim_request_id': 'cA', 'status': 'withdrawn', 'played': False, 'withdrawal': withdrawal},
            {'seat': 'B', 'token': b, 'claim_request_id': 'cB', 'status': 'played', 'played': True, 'withdrawal': None},
        ]}])
        self.assertEqual(self.pair.source('/seal', request), sealed)
        self.assertEqual(self.pair.source('/seal-request', request_id='seal-day'), sealed)

    def test_capture_order_and_seat_history_stay_fixed_after_reopen(self):
        self.prepare()
        later_span = self.record_g()
        self.assertEqual(later_span['status'], 'recorded')
        g = later_span['origin']
        a = self.claim(g['piece_id'], 'A', 'cAG')
        receipt = self.receive(g['piece_id'], 'hG')
        self.assertEqual(receipt['status'], 'received')
        self.assert_played(self.play(a), g, [20, 0, -4], '[20,0,-4]')
        withdrawal = self.withdraw(a, 'A', 'wAG')
        self.assertEqual(withdrawal['status'], 'withdrawn')
        f = self.record_f()
        b = self.claim(f['piece_id'], 'B', 'cBF')
        self.assertEqual(self.receive(f['piece_id'], 'hF')['status'], 'received')
        self.assert_played(self.play(b), f, F_SAMPLES, '[11,-7]')
        sealed = self.pair.source('/seal', {'lecture': LECTURE, 'request_id': 'reverse'})
        self.assertEqual(sealed['status'], 'sealed')
        entries = sealed['archive']['entries']
        self.assertEqual([entry['origin'] for entry in entries], [g, f])
        self.assertEqual([entry['origin']['capture_order'] for entry in entries], [1, 2])
        self.assertEqual([entry['origin']['start'] for entry in entries], [2, 0])
        self.assertEqual(entries[0]['seats'][0], {
            'seat': 'A', 'token': a, 'claim_request_id': 'cAG', 'status': 'withdrawn', 'played': True, 'withdrawal': withdrawal,
        })
        self.assertEqual(entries[0]['seats'][1], {'seat': 'B', 'status': 'unclaimed'})
        self.assertEqual(entries[1]['seats'][0], {'seat': 'A', 'status': 'unclaimed'})
        self.assertEqual(entries[1]['seats'][1]['token'], b)
        self.assertEqual(entries[1]['seats'][1]['status'], 'played')
        self.assertEqual(self.withdraw(b, 'B', 'after-seal')['status'], 'withdrawn')
        self.assertEqual(self.pair.listener('/claim', {
            'piece_id': f['piece_id'], 'seat': 'A', 'request_id': 'after-seal-claim',
        })['status'], 'admission_closed')
        self.pair.restart('source')
        self.pair.restart('listener')
        reopened = self.pair.source('/archive', archive_id=sealed['archive']['archive_id'])
        self.assertEqual(reopened, sealed)
        self.assertEqual(self.pair.source('/seal', {'lecture': LECTURE, 'request_id': 'reverse'}), sealed)
        self.assertEqual(self.pair.source('/seal', {'lecture': LECTURE, 'request_id': 'copy'}), sealed)
        self.assertEqual(self.pair.source('/record-request', request_id='rG'), later_span)
        self.assertEqual(self.pair.listener('/receive-request', request_id='hG'), receipt)
        self.assertEqual(self.pair.listener('/withdraw-request', request_id='wAG'), withdrawal)
        self.assertEqual(self.pair.listener('/claim-status', token=b)['status'], 'withdrawn')
        scenario('v8.capture_order', {'submitted_chapters': ['示范', '开场'], 'draft_chapters': ['开场', '示范']},
                 ['示范', '开场'], [item['origin']['chapter'] for item in entries],
                 {'captured_order': [1, 2], 'B_at_seal': 'played'},
                 {'captured_order': [item['origin']['capture_order'] for item in reopened['archive']['entries']],
                  'B_at_seal': reopened['archive']['entries'][1]['seats'][1]['status']},
                 ['record/journal.py', 'listen/service.py', 'close/ordering.py', 'close/seal.py', 'close/archive.py'],
                 'The test submits 示范 before 开场. A later withdrawal must not change the already sealed B outcome.')
