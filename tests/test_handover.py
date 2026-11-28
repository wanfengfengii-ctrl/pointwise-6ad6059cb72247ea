from tests import ServiceCase, call, cue, draft


class HandoverTests(ServiceCase):
    def test_close_with_pending_claim(self):
        edition = self.publication(draft(M=[cue('q', 'Q', '留待确认')]))
        session = self.open_route(edition)['session']
        claim = self.claim(session)
        before = self.state(session)
        self.assertEqual(before['next']['action'], 'settle')
        self.rejected('not_ready_to_close', 'close', session=session)
        self.assertEqual(self.count('closeouts'), 0)
        self.assertEqual(self.state(session), before)
        receipt = self.speak(session, claim)
        album = self.request('close', session=session)
        self.restart()
        self.assertEqual(self.request('lookup', album=album['album']), album)
        self.assertEqual(album['transcript'], [receipt])
        self.assertEqual(self.state(session)['next']['action'], 'closed')

    def test_actual_order(self):
        edition = self.publication(draft(M=[call('a', 'X')], X=[cue('q', 'Q', '先领后讲'), call('y', 'Y')],
                                         Y=[cue('t', 'T', '后领先讲')]))
        session = self.open_route(edition)['session']
        x = self.advance(session, 'enter')['entered']
        q = self.claim(session)
        y = self.advance(session, 'enter')['entered']
        t = self.claim(session)
        self.assertLess(q['reserved_at'], t['reserved_at'])
        t_receipt = self.speak(session, t)
        self.advance(session, 'return')
        q_receipt = self.speak(session, q)
        self.advance(session, 'return')
        closed = self.request('close', session=session)
        self.restart()
        transcript = self.request('lookup', album=closed['album'])['transcript']
        self.assertEqual(transcript, [t_receipt, q_receipt])
        self.assertEqual([(row['cue'], row['invocation'], row['edition'], row['text']) for row in transcript],
                         [('T', y, edition, '后领先讲'), ('Q', x, edition, '先领后讲')])
        self.assertLess(transcript[0]['spoken_at'], transcript[1]['spoken_at'])

    def test_close_replay(self):
        edition = self.publication(draft(M=[cue('q', 'Q', '旧说法')]))
        session = self.open_route(edition)['session']
        claim = self.claim(session)
        receipt = self.speak(session, claim)
        closed = self.request('close', session=session)
        self.publication(draft(M=[cue('q', 'Q', '新说法')]))
        self.restart()
        self.assertEqual(self.request('close', session=session), closed)
        self.assertEqual(self.request('lookup', album=closed['album']), closed)
        self.assertEqual(self.speak(session, claim), receipt)
        self.assertEqual(self.count('closeouts'), 1)
        self.rejected('unknown_album', 'lookup', album='a-unknown')
