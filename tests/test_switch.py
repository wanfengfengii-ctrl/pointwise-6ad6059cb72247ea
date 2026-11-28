from tests import ServiceCase, call, cue, draft, sample


class SwitchTests(ServiceCase):
    def prepare_direct(self):
        scripts = sample()
        a, b = self.publication(scripts['A']), self.publication(scripts['B'])
        opened = self.open_route(a)
        session = opened['session']
        x = self.advance(session, 'enter')['entered']
        self.advance(session, 'enter')
        t = self.speak(session, self.claim(session))
        self.advance(session, 'return')
        q = self.claim(session, x)
        return a, b, opened, x, t, q

    def test_moved_claim_across_return(self):
        a, b, opened, x, t, q = self.prepare_direct()
        session = opened['session']
        switched = self.request('switch', session=session, edition=b, request='switch')
        self.assertEqual(switched['continuations'], [{'claim': q['claim'], 'invocation': opened['invocation'], 'step': 'main-q'}])
        self.assertEqual(self.state(session)['pending'], [q])
        q_receipt = self.speak(session, q)
        self.assertEqual((q_receipt['invocation'], q_receipt['edition'], q_receipt['text']), (x, a, '旧原话\n请看左岸。 '))
        self.assertEqual(self.speak(session, self.claim(session))['cue'], 'R')
        self.assertEqual(self.advance(session, 'return', x)['next']['step'], 'n')
        n = self.speak(session, self.claim(session))
        x2 = self.advance(session, 'enter')['entered']
        q2 = self.speak(session, self.claim(session))
        self.assertNotEqual(x, x2)
        self.assertNotEqual(q_receipt['spoken_at'], q2['spoken_at'])
        tail = self.drain(session)
        album = self.request('close', session=session)
        trace = [(row['cue'], row['edition'], row['text']) for row in album['transcript']]
        self.assertEqual(trace, [
            ('T', a, '旧短例'), ('Q', a, '旧原话\n请看左岸。 '), ('R', b, '新附讲'),
            ('N', b, '新提示'), ('Q', b, '二次原话'), ('T', b, '新版短例'), ('R', b, '新附讲'),
        ])
        self.assertEqual([album['transcript'][index] for index in (0, 1, 3, 4)], [t, q_receipt, n, q2])
        self.assertEqual(album['transcript'][-2:], tail)
        self.assertEqual(self.speak(session, q), q_receipt)
        self.assertEqual(self.request('lookup', album=album['album']), album)

    def test_pending_exit(self):
        _, b, opened, x, _, q = self.prepare_direct()
        session = opened['session']
        self.request('switch', session=session, edition=b, request='switch')
        self.speak(session, self.claim(session, x))
        before = self.state(session)
        self.assertEqual(before['next']['action'], 'settle')
        self.rejected('pending_speech', 'advance', session=session, invocation=x, request='too-soon', action='return')
        self.assertEqual(self.state(session), before)
        self.speak(session, q)
        self.assertEqual(self.advance(session, 'return', x, request='too-soon')['next']['cue'], 'N')
        self.drain(session)
        album = self.request('close', session=session)
        self.assertEqual([row['invocation'] for row in album['transcript'] if row['cue'] == 'Q'][0], x)
        self.assertEqual(len([row for row in album['transcript'] if row['cue'] == 'Q']), 2)

    def test_switch_replay(self):
        a, b, opened, _, _, q = self.prepare_direct()
        session = opened['session']
        result = self.request('switch', session=session, edition=b, request='switch')
        self.speak(session, q)
        before = self.state(session)
        self.restart()
        self.assertEqual(self.request('switch', session=session, edition=b, request='switch'), result)
        self.rejected('request_conflict', 'switch', session=session, edition=a, request='switch')
        self.assertEqual(self.state(session), before)
        self.assertEqual(self.count('switches'), 1)

    def test_unreachable_return(self):
        a, _, opened, _, t, q = self.prepare_direct()
        bad = self.publication(draft(M=[cue('n', 'N', '候选')], X=[], Y=[]))
        session = opened['session']
        before = self.state(session)
        self.rejected('unsafe_switch', 'switch', session=session, edition=bad, request='lost-return')
        self.assertEqual(before, self.state(session))
        q_receipt = self.speak(session, q)
        self.drain(session)
        transcript = self.request('close', session=session)['transcript']
        self.assertEqual(transcript[:2], [t, q_receipt])
        self.assertEqual([(row['cue'], row['edition']) for row in transcript], [('T', a), ('Q', a), ('T', a), ('Q', a)])
        self.assertEqual(self.count('switches'), 0)

    def test_same_name_wrong_site(self):
        a, _, opened, x, _, q = self.prepare_direct()
        candidate = sample()['A']
        candidate['sections'][0]['steps'].pop(0)
        bad = self.publication(candidate)
        session = opened['session']
        before = self.state(session)
        self.rejected('unsafe_switch', 'switch', session=session, edition=bad, request='only-b')
        self.assertEqual(self.state(session), before)
        self.speak(session, q)
        self.assertEqual(self.advance(session, 'return', x)['next']['step'], 'b')
        self.drain(session)
        album = self.request('close', session=session)
        self.assertEqual(album['edition'], a)
        self.assertEqual([row['cue'] for row in album['transcript']], ['T', 'Q', 'T', 'Q'])

    def test_nested_same_position_switch(self):
        a = self.publication(draft(M=[call('a', 'X')], X=[cue('q', 'Q', '原话'), call('y', 'Y')], Y=[cue('t', 'T', '旧短例')]))
        b = self.publication(draft(M=[call('a', 'X'), cue('n', 'N', '继续')],
                                   X=[cue('q', 'Q', '改稿'), call('y', 'Y'), cue('r', 'R', '新增')],
                                   Y=[cue('t', 'T', '新短例')]))
        session = self.open_route(a)['session']
        self.advance(session, 'enter')
        original = self.claim(session)
        self.advance(session, 'enter')
        result = self.request('switch', session=session, edition=b, request='in-place')
        self.assertEqual(result['continuations'], [])
        self.assertEqual(result['next']['step'], 't')
        t = self.speak(session, self.claim(session))
        self.assertEqual(t['text'], '新短例')
        self.advance(session, 'return')
        self.assertEqual(self.speak(session, original)['text'], '原话')
        self.assertEqual([row['cue'] for row in self.drain(session)], ['R', 'N'])

    def test_approved_continuation_survives_a_compatible_later_edition(self):
        a, b, opened, x, _, q = self.prepare_direct()
        session = opened['session']
        self.request('switch', session=session, edition=b, request='first')
        third = sample()['B']
        third['sections'][0]['steps'][2]['text'] = '第三版提示'
        c = self.publication(third)
        self.request('switch', session=session, edition=c, request='second')
        self.assertEqual(self.speak(session, q)['edition'], a)
        self.speak(session, self.claim(session, x))
        self.assertEqual(self.advance(session, 'return', x)['next']['step'], 'n')
        n = self.speak(session, self.claim(session))
        self.assertEqual((n['edition'], n['text']), (c, '第三版提示'))

    def test_reordered_unclaimed_step_cannot_cross_progress(self):
        a = self.publication(draft(M=[cue('p', 'P', '已过'), cue('q', 'Q', '尚待')]))
        b = self.publication(draft(M=[cue('q', 'Q', '尚待'), cue('p', 'P', '已过')]))
        session = self.open_route(a)['session']
        self.speak(session, self.claim(session))
        before = self.state(session)
        self.rejected('unsafe_switch', 'switch', session=session, edition=b, request='reorder')
        self.assertEqual(self.state(session), before)
        self.assertEqual(self.speak(session, self.claim(session))['cue'], 'Q')
