from tests.fixture import F_SAMPLES, LectureTestCase


class ListenTests(LectureTestCase):
    def test_single_seat_gets_exact_samples_and_recorded_origin(self):
        self.prepare()
        origin = self.record_f()
        piece = origin['piece_id']
        token = self.claim(piece, 'A', 'cA')
        self.assertEqual(self.play(token)['status'], 'awaiting_delivery')
        receipt = self.receive(piece, 'hF')
        self.assertEqual(receipt, {
            'status': 'received', 'piece_id': piece, 'request_id': 'hF', 'sample_sha256': origin['sample_sha256'],
        })
        self.assertEqual(self.pair.listener('/receive-request', request_id='hF'), receipt)
        playback = self.play(token)
        self.assert_played(playback, origin, F_SAMPLES, '[11,-7]')
        self.assertEqual(self.play(token), playback)
        self.assertEqual(playback['seat'], 'A')

    def test_claim_replay_identity_and_conflict(self):
        self.prepare()
        origin = self.record_f()
        token = self.claim(origin['piece_id'], 'A', 'cA')
        self.assertEqual(self.claim(origin['piece_id'], 'A', 'cA'), token)
        self.assertEqual(self.claim(origin['piece_id'], 'A', 'cA-new'), token)
        self.assertEqual(self.pair.listener('/claim-request', request_id='cA')['token'], token)
        self.assertEqual(self.pair.listener('/claim', {
            'piece_id': origin['piece_id'], 'seat': 'B', 'request_id': 'cA',
        })['status'], 'request_conflict')
        self.assertEqual(self.pair.listener('/claim', {
            'piece_id': 'missing', 'seat': 'B', 'request_id': 'unknown',
        })['status'], 'unknown_piece')
        self.assertEqual(self.pair.listener('/claim-status', token=token)['status'], 'active')

    def test_receive_rejects_changed_original_request(self):
        self.prepare()
        origin = self.record_f()
        self.claim(origin['piece_id'], 'B', 'cB')
        receipt = self.receive(origin['piece_id'], 'hF')
        next_recording = self.record_g()
        self.assertEqual(next_recording['status'], 'recorded')
        self.assertEqual(self.receive(next_recording['origin']['piece_id'], 'hF')['status'], 'request_conflict')
        self.assertEqual(self.pair.listener('/receive-request', request_id='hF'), receipt)
        self.assertEqual(self.receive(origin['piece_id'], 'hF'), receipt)

    def test_only_withdrawing_seat_loses_eligibility_and_peer_gets_custody(self):
        self.prepare()
        origin = self.record_f()
        piece = origin['piece_id']
        first = self.claim(piece, 'A', 'cA')
        second = self.claim(piece, 'B', 'cB')
        self.assertNotEqual(first, second)
        self.assertEqual(self.withdraw(first, 'B', 'wrong-seat')['status'], 'wrong_seat')
        withdrawal = self.withdraw(first, 'A', 'wA')
        self.assertEqual(withdrawal['status'], 'withdrawn')
        self.assertEqual(self.withdraw(first, 'A', 'wA'), withdrawal)
        self.assertEqual(self.pair.listener('/withdraw-request', request_id='wA'), withdrawal)
        self.assertEqual(self.withdraw(second, 'B', 'wA')['status'], 'request_conflict')
        self.assertEqual(self.play(first)['status'], 'withdrawn')
        self.assertEqual(self.pair.listener('/claim-status', token=second)['status'], 'active')
        self.assertEqual(self.play(second)['status'], 'awaiting_delivery')
        self.assertEqual(self.receive(piece, 'hF')['status'], 'received')
        self.assertEqual(self.pair.listener('/receive-request', request_id='hF')['status'], 'received')
        self.assert_played(self.play(second), origin, F_SAMPLES, '[11,-7]')
        self.assertEqual(self.play(first)['status'], 'withdrawn')
