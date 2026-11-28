from tests import ServiceCase, call, cue, draft, sample


class EditionTests(ServiceCase):
    def test_frozen_edition_survives_edit(self):
        original = sample()['A']
        revision = self.request('edit', **original)['revision']
        preview = self.request('preview', revision=revision)
        edition = self.request('freeze', revision=revision)['edition']
        expected = [
            ('enter', ['a'], 'M'), ('enter', ['a', 'y'], 'X'), ('claim', ['a', 'y'], 'Y'),
            ('return', ['a', 'y'], 'Y'), ('claim', ['a'], 'X'), ('return', ['a'], 'X'),
            ('enter', ['b'], 'M'), ('enter', ['b', 'y'], 'X'), ('claim', ['b', 'y'], 'Y'),
            ('return', ['b', 'y'], 'Y'), ('claim', ['b'], 'X'), ('return', ['b'], 'X'),
        ]
        self.assertEqual([(a['action'], a['path'], a['section']) for a in preview['actions']], expected)
        self.assertEqual(
            [a['return_to'] for a in preview['actions'] if a['action'] == 'return'],
            [{'section': 'X', 'step': 'q'}, {'section': 'M', 'step': 'b'},
             {'section': 'X', 'step': 'q'}, {'section': 'M', 'step': None}],
        )
        edited = self.request('edit', **draft(M=[call('later', 'X')], X=[cue('q', 'Q', '改写')]))['revision']
        self.assertNotEqual(revision, edited)
        self.restart()
        frozen = self.request('preview', edition=edition)
        self.assertEqual(frozen, {**preview, 'edition': edition})
        self.assertEqual(frozen['actions'][4]['text'], '旧原话\n请看左岸。 ')
        self.assertEqual(self.request('freeze', revision=revision)['edition'], edition)
        self.assertEqual(self.count('editions'), 1)

    def test_missing_reference(self):
        revision = self.request('edit', **draft(M=[call('a', 'Z')]))['revision']
        for operation in ('preview', 'freeze'):
            with self.subTest(operation=operation):
                self.rejected('missing_reference', operation, revision=revision)
        self.assertEqual(self.count('revisions'), 1)
        self.assertEqual(self.count('editions'), 0)

    def test_invalid_edit(self):
        for invalid in (
            draft(M=[cue('q', 'Q', '一'), cue('q', 'Q', '二')]),
            draft(M=[cue('q', 'Q', None)]),
            draft(M=None),
            {'script': 'river', 'entry': 'M', 'sections': [{'id': 'M', 'steps': []}, {'id': 'M', 'steps': []}]},
        ):
            with self.subTest(invalid=invalid):
                self.rejected('invalid_input', 'edit', **invalid)
        self.assertEqual(self.count('revisions'), 0)

    def test_cycle(self):
        revision = self.request('edit', **draft(M=[call('a', 'X')], X=[call('y', 'Y')], Y=[call('x', 'X')]))['revision']
        self.rejected('reference_cycle', 'preview', revision=revision)
        self.rejected('reference_cycle', 'freeze', revision=revision)
        self.assertEqual(self.count('editions'), 0)

    def test_empty_section_and_empty_main(self):
        edition = self.publication(draft(M=[call('a', 'X')], X=[]))
        route = self.open_route(edition)
        session = route['session']
        child = self.advance(session, 'enter')
        self.assertEqual(child['next']['return_to'], {'section': 'M', 'step': None})
        self.advance(session, 'return')
        self.assertEqual(self.request('close', session=session)['transcript'], [])
        empty = self.open_route(self.publication(draft(M=[])), request='empty')
        self.assertEqual(empty['next']['action'], 'done')
        self.assertEqual(self.request('close', session=empty['session'])['transcript'], [])
