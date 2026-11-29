from concurrent.futures import ThreadPoolExecutor

from tests.fixture import F_SAMPLES, LectureTestCase, scenario


class QuoteTests(LectureTestCase):
    def quote_inputs(self):
        self.prepare()
        f_origin = self.record_f()
        f_token = self.claim(f_origin['piece_id'], 'A', 'cAF')
        self.assertEqual(self.receive(f_origin['piece_id'], 'hF')['status'], 'received')
        g_result = self.record('rG', '示范', [11, 0, -4])
        self.assertEqual(g_result['status'], 'recorded')
        g_origin = g_result['origin']
        g_token = self.claim(g_origin['piece_id'], 'A', 'cAG')
        self.assertEqual(self.receive(g_origin['piece_id'], 'hG')['status'], 'received')
        return {'f_origin': f_origin, 'f_token': f_token, 'g_origin': g_origin, 'g_token': g_token}

    def preview(self, quote_id, token, start, end):
        return self.pair.listener('/quote-preview', {
            'quote_id': quote_id, 'token': token, 'start': start, 'end': end,
        })

    def approve(self, quote_id, token, preview_id):
        return self.pair.listener('/quote-approve', {
            'quote_id': quote_id, 'token': token, 'preview_id': preview_id,
        })

    def veto(self, quote_id, token):
        return self.pair.listener('/quote-veto', {'quote_id': quote_id, 'token': token})

    def publish(self, quote_id):
        return self.pair.source('/quote-publish', {'quote_id': quote_id})

    def quote(self, quote_id):
        return self.pair.source('/quote', quote_id=quote_id)

    def test_issue_only_after_dedicated_preview_approval(self):
        items = self.quote_inputs()
        f_origin, f_token = items['f_origin'], items['f_token']
        g_origin, g_token = items['g_origin'], items['g_token']
        self.assertEqual(self.play(f_token)['status'], 'played')
        preview = self.preview('opening-quote', f_token, 0, 1)
        self.assertEqual(preview, {
            'status': 'previewed', 'quote_id': 'opening-quote', 'preview_id': 'preview:opening-quote',
            'origin': f_origin, 'start': 0, 'end': 1, 'samples': [11],
        })
        self.assertEqual(self.preview('opening-quote', f_token, 0, 1), preview)
        self.assertEqual(self.preview('opening-quote', f_token, 1, 2)['status'], 'request_conflict')
        self.assertEqual(self.preview('opening-quote', g_token, 0, 1)['status'], 'request_conflict')
        same_value = self.preview('g-quote', g_token, 2, 3)
        self.assertEqual(same_value['samples'], [11])
        self.assertNotEqual(same_value['preview_id'], preview['preview_id'])
        other_window = self.preview('other-window', f_token, 1, 2)
        self.assertEqual(other_window['samples'], [-7])
        self.assertEqual(self.publish('opening-quote'), {'status': 'pending', 'quote_id': 'opening-quote'})
        self.assertEqual(self.quote('opening-quote'), {'status': 'pending', 'quote_id': 'opening-quote'})
        for wrong_preview in (same_value['preview_id'], other_window['preview_id']):
            with self.subTest(wrong_preview=wrong_preview):
                self.assertEqual(
                    self.approve('opening-quote', f_token, wrong_preview)['status'], 'preview_mismatch')
                self.assertEqual(self.publish('opening-quote')['status'], 'pending')
        self.assertEqual(self.approve('opening-quote', g_token, preview['preview_id'])['status'], 'wrong_seat')
        approved = self.approve('opening-quote', f_token, preview['preview_id'])
        self.assertEqual(approved, {'status': 'approved', 'quote_id': 'opening-quote'})
        self.assertEqual(self.approve('opening-quote', f_token, preview['preview_id']), approved)
        self.assertEqual(self.approve('opening-quote', f_token, 'preview:other')['status'], 'request_conflict')
        issued = self.publish('opening-quote')
        self.assertEqual(issued, {
            'status': 'issued', 'quote_id': 'opening-quote', 'preview_id': preview['preview_id'],
            'origin': f_origin, 'start': 0, 'end': 1, 'samples': [11],
        })
        self.assertEqual(self.publish('opening-quote'), issued)
        self.assertEqual(self.quote('opening-quote'), issued)
        self.assertEqual(self.veto('opening-quote', f_token)['status'], 'already_issued')
        self.pair.stop('listener')
        self.pair.restart('source')
        self.assertEqual(self.quote('opening-quote'), issued)
        self.assertEqual(self.publish('opening-quote'), issued)
        scenario('v9.quote_issue', {'quote_id': 'opening-quote', 'window': [0, 1], 'F': F_SAMPLES, 'G': [11, 0, -4]},
                 {'preview': '[11]', 'wrong_previews': 'preview_mismatch', 'publish_before_approval': 'pending'},
                 {'preview': preview['samples'], 'wrong_previews': 'preview_mismatch',
                  'publish_before_approval': 'pending'},
                 {'issued': {'window': [0, 1], 'samples': [11], 'veto_after_issue': 'already_issued'}},
                 {'issued': {'window': [issued['start'], issued['end']], 'samples': issued['samples'],
                             'veto_after_issue': 'already_issued'}},
                 ['listen/quotes.py', 'record/quotes.py', 'listen/service.py', 'record/service.py'],
                 'Only the approval naming this slip preview id can issue the certificate; '
                 'equal-valued G samples and other windows cannot substitute.')

    def test_veto_finalizes_while_source_is_down(self):
        items = self.quote_inputs()
        f_token = items['f_token']
        preview = self.preview('veto-quote', f_token, 0, 2)
        self.assertEqual(preview['samples'], F_SAMPLES)
        self.assertEqual(self.approve('veto-quote', f_token, preview['preview_id'])['status'], 'approved')
        self.pair.stop('source')
        veto = self.veto('veto-quote', f_token)
        self.assertEqual(veto, {'status': 'vetoed', 'quote_id': 'veto-quote'})
        self.assertEqual(self.veto('veto-quote', f_token), veto)
        self.assertEqual(self.veto('veto-quote', items['g_token'])['status'], 'request_conflict')
        self.assertEqual(
            self.approve('veto-quote', f_token, preview['preview_id']),
            {'status': 'approved', 'quote_id': 'veto-quote'})
        self.assertEqual(
            self.approve('veto-quote', f_token, 'preview:changed')['status'], 'request_conflict')
        self.pair.start('source')
        blocked = {'status': 'vetoed', 'quote_id': 'veto-quote'}
        self.assertEqual(self.publish('veto-quote'), blocked)
        self.assertEqual(self.quote('veto-quote'), blocked)
        self.assertNotIn('samples', blocked)
        self.pair.restart('source')
        self.assertEqual(self.quote('veto-quote'), blocked)
        scenario('v10.quote_veto', {'quote_id': 'veto-quote', 'window': [0, 2], 'source': 'stopped'},
                 {'veto': 'vetoed', 'republish': 'vetoed'}, {'veto': veto['status'], 'republish': blocked['status']},
                 {'certificate_samples': None}, {'certificate_samples': None},
                 ['listen/quotes.py', 'record/quotes.py', 'record/service.py'],
                 'With no in-flight issuance the seat veto is final while the source is down; '
                 'the recovered publish must report the veto without certificate samples.')

    def test_lost_approval_read_then_veto_wins(self):
        items = self.quote_inputs()
        f_token = items['f_token']
        preview = self.preview('lost-read', f_token, 0, 1)
        self.assertEqual(self.approve('lost-read', f_token, preview['preview_id'])['status'], 'approved')
        with ThreadPoolExecutor(max_workers=1) as worker:
            with self.pair.hold_response('listener', '/quote-facts', drop=True) as checkpoint:
                attempt = worker.submit(self.publish, 'lost-read')
                self.assertTrue(checkpoint.arrived.wait(4), 'quote facts response did not reach the checkpoint')
            self.assertEqual(attempt.result(timeout=12), {'status': 'pending', 'quote_id': 'lost-read'})
        self.assertEqual(self.veto('lost-read', f_token), {'status': 'vetoed', 'quote_id': 'lost-read'})
        self.assertEqual(self.publish('lost-read'), {'status': 'vetoed', 'quote_id': 'lost-read'})
        self.assertEqual(self.quote('lost-read'), {'status': 'vetoed', 'quote_id': 'lost-read'})

    def test_lost_decision_response_reconciles_by_quote_id(self):
        items = self.quote_inputs()
        f_origin, f_token = items['f_origin'], items['f_token']
        preview = self.preview('lost-decision', f_token, 0, 1)
        self.assertEqual(self.approve('lost-decision', f_token, preview['preview_id'])['status'], 'approved')
        with ThreadPoolExecutor(max_workers=1) as worker:
            with self.pair.hold_response('listener', '/quote-issue', drop=True) as checkpoint:
                attempt = worker.submit(self.publish, 'lost-decision')
                self.assertTrue(checkpoint.arrived.wait(4), 'quote issue response did not reach the checkpoint')
            self.assertEqual(attempt.result(timeout=12), {'status': 'pending', 'quote_id': 'lost-decision'})
        self.assertEqual(self.veto('lost-decision', f_token)['status'], 'already_issued')
        issued = self.publish('lost-decision')
        self.assertEqual(issued, {
            'status': 'issued', 'quote_id': 'lost-decision', 'preview_id': preview['preview_id'],
            'origin': f_origin, 'start': 0, 'end': 1, 'samples': [11],
        })
        self.assertEqual(self.quote('lost-decision'), issued)
        scenario('v11.quote_reconcile', {'quote_id': 'lost-decision', 'dropped': 'quote-issue response'},
                 {'first_publish': 'pending', 'veto': 'already_issued'},
                 {'first_publish': 'pending', 'veto': 'already_issued'},
                 {'retry': 'issued', 'samples': [11]}, {'retry': issued['status'], 'samples': issued['samples']},
                 ['listen/quotes.py', 'record/quotes.py', 'record/service.py'],
                 'When the decision reply is lost, the original quote id reveals which side committed; '
                 'here the issuance committed, so the veto fails and the retry reclaims the certificate.')

    def test_publish_waits_for_listener_and_preview_needs_no_source(self):
        items = self.quote_inputs()
        f_token = items['f_token']
        self.pair.stop('source')
        preview = self.preview('offline-quote', f_token, 1, 2)
        self.assertEqual(preview['samples'], [-7])
        self.assertEqual(self.approve('offline-quote', f_token, preview['preview_id'])['status'], 'approved')
        self.pair.start('source')
        self.pair.stop('listener')
        self.assertEqual(self.publish('offline-quote'), {'status': 'pending', 'quote_id': 'offline-quote'})
        self.assertEqual(self.quote('offline-quote'), {'status': 'pending', 'quote_id': 'offline-quote'})
        self.pair.start('listener')
        issued = self.publish('offline-quote')
        self.assertEqual(issued['status'], 'issued')
        self.assertEqual(issued['samples'], [-7])
        self.assertEqual(self.quote('offline-quote'), issued)

    def test_preview_window_and_credential_validation(self):
        self.prepare()
        origin = self.record_f()
        token = self.claim(origin['piece_id'], 'A', 'cA')
        self.assertEqual(self.preview('early', token, 0, 1)['status'], 'awaiting_delivery')
        self.assertEqual(self.receive(origin['piece_id'], 'hF')['status'], 'received')
        for start, end in [(0, 0), (1, 1), (1, 0), (-1, 1), (0, 3), (2, 3), (-2, -1)]:
            with self.subTest(window=(start, end)):
                self.assertEqual(self.preview('bad-window', token, start, end)['status'], 'invalid_window')
        for start, end in [(True, 1), (0, 1.5), ('0', 1), (0, None)]:
            with self.subTest(window=(start, end)):
                self.assertEqual(self.preview('bad-type', token, start, end)['status'], 'invalid_window')
        full = self.preview('bad-window', token, 0, 2)
        self.assertEqual(full['status'], 'previewed')
        self.assertEqual(full['samples'], F_SAMPLES)
        self.assertEqual(self.preview('ghost', 'claim:missing', 0, 1)['status'], 'unknown_claim')
        self.assertEqual(self.withdraw(token, 'A', 'wA')['status'], 'withdrawn')
        self.assertEqual(self.preview('gone', token, 0, 1)['status'], 'withdrawn')

    def test_veto_requires_approved_quote_and_original_seat(self):
        items = self.quote_inputs()
        f_token = items['f_token']
        self.assertEqual(self.publish('missing-quote'), {'status': 'pending', 'quote_id': 'missing-quote'})
        self.assertEqual(self.quote('missing-quote'), {'status': 'pending', 'quote_id': 'missing-quote'})
        preview = self.preview('strict-quote', f_token, 0, 1)
        self.assertEqual(self.veto('strict-quote', f_token)['status'], 'not_approved')
        self.assertEqual(self.veto('missing-quote', f_token)['status'], 'unknown_quote')
        self.assertEqual(self.veto('strict-quote', items['g_token'])['status'], 'wrong_seat')
        self.assertEqual(self.approve('strict-quote', f_token, preview['preview_id'])['status'], 'approved')
        self.assertEqual(self.veto('strict-quote', f_token), {'status': 'vetoed', 'quote_id': 'strict-quote'})
        self.assertEqual(self.publish('strict-quote')['status'], 'vetoed')
