from concurrent.futures import ThreadPoolExecutor

from common import PeerUnavailable
from tests.fixture import F_SAMPLES, G_SAMPLES, LECTURE, LectureTestCase, scenario


class HandoffTests(LectureTestCase):
    def test_before_commit_loss_preserves_f(self):
        self.prepare()
        origin = self.record_f()
        piece = origin['piece_id']
        first = self.claim(piece, 'A', 'cA')
        second = self.claim(piece, 'B', 'cB')
        with ThreadPoolExecutor(max_workers=1) as worker:
            with self.pair.hold_response('source', '/sample', drop=True) as checkpoint:
                delivery = worker.submit(self.receive, piece, 'hF')
                self.assertTrue(checkpoint.arrived.wait(4), 'source sample response did not reach the checkpoint')
                self.assertEqual(self.withdraw(first, 'A', 'wA')['status'], 'withdrawn')
                self.assertEqual(self.pair.listener('/claim-status', token=second)['status'], 'active')
                self.assertEqual(self.pair.listener('/receive-request', request_id='hF')['status'], 'pending')
                early_g = self.record_g()
                self.assertEqual(early_g['status'], 'slot_busy', 'V5_PENDING_COMMIT_PRESERVES_F')
                self.assertEqual(early_g['piece_id'], piece)
                slot = self.pair.source('/slot')
                self.assertEqual(slot['origin'], origin)
                self.assertEqual(slot['sample_json'], '[11,-7]')
                self.assertFalse(slot['releasable'])
                self.assertEqual(self.pair.source('/recordings', lecture=LECTURE)['items'], [origin])
                self.assertEqual(self.pair.source('/record-request', request_id='rG')['status'], 'pending')
                first_status = self.play(first)['status']
                second_status = self.play(second)['status']
                self.assertEqual((first_status, second_status), ('withdrawn', 'awaiting_delivery'))
            self.assertEqual(delivery.result(timeout=12)['status'], 'pending')
        self.pair.restart('listener')
        self.assertEqual(self.pair.listener('/receive-request', request_id='hF')['status'], 'pending')
        self.assertEqual(self.receive('another-piece', 'hF')['status'], 'request_conflict')
        self.assertEqual(self.record('rG', '示范', [20, 0, 4])['status'], 'request_conflict')
        receipt = self.receive(piece, 'hF')
        self.assertEqual(receipt['status'], 'received')
        self.assertEqual(self.pair.source('/confirm', {'piece_id': piece, 'request_id': 'hF'})['status'], 'released')
        next_recording = self.record_g()
        self.assertEqual(next_recording['status'], 'recorded')
        self.assertNotEqual(next_recording['origin']['piece_id'], piece)
        self.assertEqual(next_recording['origin']['capture_order'], 2)
        self.assertEqual(self.pair.source('/slot')['samples'], G_SAMPLES)
        playback = self.play(second)
        self.assert_played(playback, origin, F_SAMPLES, '[11,-7]')
        scenario('v5.pending_commit', {'F': F_SAMPLES, 'G': G_SAMPLES, 'withdrawn': 'A', 'held': 'F sample response'},
                 {'record_g': 'slot_busy', 'slot': 'piece:rF', 'seat_a': 'withdrawn', 'seat_b': 'awaiting_delivery'},
                 {'record_g': early_g['status'], 'slot': slot['origin']['piece_id'], 'seat_a': first_status, 'seat_b': second_status},
                 {'record_g': 'recorded', 'playback_json': '[11,-7]'},
                 {'record_g': next_recording['status'], 'playback_json': playback['sample_json']},
                 ['listen/receive.py', 'claims/withdraw.py', 'record/release.py', 'record/capture.py'],
                 'Before a custody commit, the only F bytes are in the source slot and B still holds F. After the commit, B must read the two literal F samples.')

    def test_lost_ack_reopens_and_plays_without_source(self):
        self.prepare()
        origin = self.record_f()
        piece = origin['piece_id']
        first = self.claim(piece, 'A', 'cA')
        second = self.claim(piece, 'B', 'cB')
        self.assertEqual(self.withdraw(first, 'A', 'wA')['status'], 'withdrawn')
        with ThreadPoolExecutor(max_workers=1) as worker:
            with self.pair.hold_response('listener', '/receive', drop=True) as checkpoint:
                delivery = worker.submit(self.receive, piece, 'hF')
                self.assertTrue(checkpoint.arrived.wait(4), 'listener response did not reach the checkpoint')
                self.assertEqual(self.pair.source('/slot')['origin'], origin)
                self.assertFalse(self.pair.source('/slot')['releasable'])
            with self.assertRaises(PeerUnavailable):
                delivery.result(timeout=12)
        self.pair.stop('listener')
        pending = self.pair.source('/confirm', {'piece_id': piece, 'request_id': 'hF'})
        self.assertEqual(pending['status'], 'pending')
        self.assertEqual(self.record_g()['status'], 'slot_busy')
        self.assertEqual(self.pair.source('/slot')['origin'], origin)
        self.pair.restart('source')
        self.assertEqual(self.pair.source('/slot')['origin'], origin)
        self.assertEqual(self.pair.source('/current-edition', lecture=LECTURE)['edition_id'], self.edition_id)
        self.pair.start('listener')
        receipt = self.pair.listener('/receive-request', request_id='hF')
        self.assertEqual(receipt['status'], 'received')
        self.assertEqual(receipt['piece_id'], piece)
        self.assertEqual(self.receive(piece, 'hF'), receipt)
        self.assertEqual(self.receive('another-piece', 'hF')['status'], 'request_conflict')
        result = self.pair.source('/confirm', {'piece_id': piece, 'request_id': 'hF'})
        self.assertEqual(result, {'status': 'released', 'piece_id': piece, 'basis': 'custody'})
        self.assertEqual(self.pair.source('/slot')['origin'], origin)
        new = self.record_g()
        self.assertEqual(new['status'], 'recorded')
        g_origin = new['origin']
        self.claim(g_origin['piece_id'], 'B', 'cBG')
        self.assertEqual(self.record('rF', '开场', F_SAMPLES), {'status': 'recorded', 'origin': origin})
        self.assertEqual(self.pair.source('/slot')['origin'], g_origin)
        self.assertEqual(self.pair.source('/recordings', lecture=LECTURE)['items'], [origin, g_origin])
        self.assertEqual(self.pair.source('/sample', piece_id=piece)['status'], 'source_gone')
        self.pair.stop('source')
        self.pair.restart('listener')
        with self.assertRaises(PeerUnavailable):
            self.pair.source('/slot')
        self.assertEqual(self.pair.listener('/receive-request', request_id='hF'), receipt)
        self.assertEqual(self.play(first)['status'], 'withdrawn')
        playback = self.play(second)
        self.assert_played(playback, origin, F_SAMPLES, '[11,-7]')
        self.assertEqual(self.play(second), playback)
        scenario('v6.source_offline', {'F': F_SAMPLES, 'G': G_SAMPLES, 'ack': 'dropped after receive', 'source': 'stopped'},
                 {'receipt': 'received', 'piece': 'piece:rF'}, {'receipt': receipt['status'], 'piece': receipt['piece_id']},
                 {'bytes': '[11,-7]', 'span': [0, 2], 'capture_order': 1},
                 {'bytes': playback['sample_json'], 'span': [playback['origin']['start'], playback['origin']['end']],
                  'capture_order': playback['origin']['capture_order']},
                 ['listen/receive.py', 'record/release.py', 'listen/custody.py', 'listen/playback.py'],
                 'G contains [20,0,-4]. The old B credential must return literal F bytes and the original first recording span while source HTTP is unavailable.')

    def test_old_confirmation_does_not_release_reused_slot(self):
        self.prepare()
        first = self.record_f()
        piece = first['piece_id']
        self.claim(piece, 'A', 'cA')
        receipt = self.receive(piece, 'hF')
        self.assertEqual(receipt['status'], 'received')
        self.assertEqual(self.pair.source('/confirm', {'piece_id': piece, 'request_id': 'hF'})['status'], 'released')
        new = self.record_g()
        self.assertEqual(new['status'], 'recorded')
        self.claim(new['origin']['piece_id'], 'B', 'gB')
        g_slot = self.pair.source('/slot')
        self.assertEqual(g_slot['sample_json'], '[20,0,-4]')
        self.assertFalse(g_slot['releasable'])
        stale = self.pair.source('/confirm', {'piece_id': piece, 'request_id': 'hF'})
        self.assertEqual(stale, {'status': 'stale', 'piece_id': piece})
        self.assertEqual(self.pair.source('/slot'), g_slot)
        self.assertEqual(self.record('third', '开场', F_SAMPLES)['status'], 'slot_busy')
        self.assertEqual(self.pair.listener('/receive-request', request_id='hF'), receipt)

    def test_both_withdrawals_release_without_copy(self):
        self.prepare()
        first = self.record_f()
        piece = first['piece_id']
        a = self.claim(piece, 'A', 'cA')
        b = self.claim(piece, 'B', 'cB')
        self.assertEqual(self.withdraw(a, 'A', 'wA')['status'], 'withdrawn')
        self.assertEqual(self.withdraw(b, 'B', 'wB')['status'], 'withdrawn')
        self.assertEqual(self.pair.source('/confirm', {'piece_id': piece}), {
            'status': 'released', 'piece_id': piece, 'basis': 'no_remaining',
        })
        next_recording = self.record_g()
        self.assertEqual(next_recording['status'], 'recorded')
        self.assertEqual(self.pair.source('/sample', piece_id=piece)['status'], 'source_gone')
        self.assertEqual(self.play(a)['status'], 'withdrawn')
        self.assertEqual(self.play(b)['status'], 'withdrawn')
        self.assertEqual(self.claim(piece, 'B', 'cB'), b)
        self.assertEqual(self.receive(piece, 'after-reuse')['status'], 'source_gone')

    def test_no_copy_release_closes_new_admission_before_physical_reuse(self):
        self.prepare()
        origin = self.record_f()
        piece = origin['piece_id']
        first = self.claim(piece, 'A', 'cA')
        self.assertEqual(self.withdraw(first, 'A', 'wA')['status'], 'withdrawn')
        self.assertEqual(self.pair.source('/confirm', {'piece_id': piece})['basis'], 'no_remaining')
        self.assertEqual(self.pair.source('/slot')['origin'], origin)
        self.assertEqual(self.pair.listener('/claim', {'piece_id': piece, 'seat': 'B', 'request_id': 'late'})['status'],
                         'admission_closed')
        self.assertEqual(self.record_g()['status'], 'recorded')
        self.pair.restart('listener')
        self.assertEqual(self.pair.listener('/claim', {'piece_id': piece, 'seat': 'B', 'request_id': 'late'})['status'],
                         'admission_closed')
        self.assertEqual(self.claim(piece, 'A', 'cA'), first)
