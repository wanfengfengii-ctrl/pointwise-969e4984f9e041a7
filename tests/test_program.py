from tests.fixture import CHAPTERS, F_SAMPLES, LECTURE, LectureTestCase, scenario


class ProgramTests(LectureTestCase):
    def test_exact_cut_and_published_spans(self):
        expected_spans = [{'name': '开场', 'start': 0, 'end': 2}, {'name': '示范', 'start': 2, 'end': 5}]
        draft = self.pair.source('/draft', {'lecture': LECTURE, 'request_id': 'manual', 'chapters': CHAPTERS})
        self.assertEqual(draft['status'], 'registered')
        self.assertEqual(self.pair.source('/draft', draft_id=draft['draft_id'])['chapters'], CHAPTERS)
        self.assertEqual(self.pair.source('/publish', {'draft_id': draft['draft_id']})['status'], 'proof_required')
        proof = self.pair.source('/proof', {'draft_id': draft['draft_id']})
        self.assertEqual(proof['status'], 'proofed')
        self.assertEqual(proof['chapters'], expected_spans)
        self.assertEqual(self.pair.source('/proof', draft_id=draft['draft_id']), proof)
        edition = self.pair.source('/publish', {'draft_id': draft['draft_id']})
        self.assertEqual(edition['status'], 'published')
        self.assertEqual(edition['chapters'], expected_spans)
        self.edition_id = edition['edition_id']
        origin = self.record_f()
        self.assertEqual((origin['start'], origin['end'], origin['capture_order']), (0, 2, 1))
        self.assertEqual((origin['lecture'], origin['chapter'], origin['edition_id']), (LECTURE, '开场', self.edition_id))
        slot = self.pair.source('/slot')
        self.assertEqual(slot['origin'], origin)
        self.assertEqual(slot['samples'], F_SAMPLES)
        self.assertEqual(slot['sample_json'], '[11,-7]')
        scenario('v1.exact_cut', {'chapters': CHAPTERS, 'samples': F_SAMPLES}, expected_spans, edition['chapters'],
                 {'span': [0, 2], 'bytes': '[11,-7]'},
                 {'span': [origin['start'], origin['end']], 'bytes': slot['sample_json']},
                 ['program/timing.py', 'program/proof.py', 'record/cut.py', 'record/capture.py'],
                 'Hand calculation: 0+2=2, 2+3=5. The first interval contains two beats in input order.')

    def test_bad_sample_count_and_types_leave_slot_and_order_intact(self):
        self.prepare()
        cases = [([11], 'sample_count'), ([11, -7, 20], 'sample_count'), ([], 'invalid_samples'),
                 ([True, -7], 'invalid_samples'), ([11, None], 'invalid_samples'),
                 ([11, 1.5], 'invalid_samples'), (None, 'invalid_samples')]
        for index, (samples, status) in enumerate(cases):
            with self.subTest(samples=samples):
                self.assertEqual(self.record(f'bad-{index}', '开场', samples)['status'], status)
                self.assertEqual(self.pair.source('/slot')['status'], 'empty')
        self.assertEqual(self.pair.source('/recordings', lecture=LECTURE)['items'], [])
        origin = self.record_f()
        self.assertEqual(origin['capture_order'], 1)
        self.assertEqual(self.record('long', '示范', [20, 0, -4, 9])['status'], 'sample_count')
        self.assertEqual(self.pair.source('/slot')['origin'], origin)
        self.assertEqual(self.pair.source('/recordings', lecture=LECTURE)['items'], [origin])

    def test_duplicate_chapter_rejects_publish_without_replacing_edition(self):
        edition = self.prepare()
        repeated = [{'name': '开场', 'beats': 2}, {'name': '开场', 'beats': 3}]
        result = self.pair.source('/prepare', {'lecture': LECTURE, 'request_id': 'duplicate', 'chapters': repeated})
        self.assertEqual((result['status'], result['reason']), ('invalid_chapters', 'duplicate_name'))
        self.assertEqual(self.pair.source('/draft', draft_id=result['draft_id'])['chapters'], repeated)
        self.assertEqual(self.pair.source('/publish', {'draft_id': result['draft_id']})['status'], 'proof_required')
        self.assertEqual(self.pair.source('/current-edition', lecture=LECTURE), edition)
        self.assertEqual(self.pair.source('/edition', edition_id=edition['edition_id']), edition)
        self.assertEqual(self.record_f()['edition_id'], edition['edition_id'])

    def test_invalid_beats_and_new_edition_keep_old_spans(self):
        first = self.prepare()
        invalid_tables = [[], [{'name': ' ', 'beats': 1}]]
        invalid_tables.extend([{'name': '示范', 'beats': value}] for value in [0, -1, True, None, 2.5, '2'])
        for index, chapters in enumerate(invalid_tables):
            with self.subTest(chapters=chapters):
                invalid = self.pair.source('/prepare', {'lecture': LECTURE, 'request_id': f'bad-draft-{index}', 'chapters': chapters})
                self.assertEqual(invalid['status'], 'invalid_chapters')
                self.assertEqual(self.pair.source('/publish', {'draft_id': invalid['draft_id']})['status'], 'proof_required')
                self.assertEqual(self.pair.source('/current-edition', lecture=LECTURE), first)
        second = self.pair.source('/prepare', {
            'lecture': LECTURE, 'request_id': 'second', 'chapters': [{'name': '开场', 'beats': 4}],
        })
        self.assertEqual(second['status'], 'published')
        self.assertEqual(second['chapters'], [{'name': '开场', 'start': 0, 'end': 4}])
        self.assertEqual(self.pair.source('/publish', {'draft_id': first['draft_id']}), first)
        self.assertEqual(self.pair.source('/current-edition', lecture=LECTURE), second)
        self.assertEqual(self.pair.source('/edition', edition_id=first['edition_id']), first)
        self.assertEqual(self.record_f()['end'], 2)
