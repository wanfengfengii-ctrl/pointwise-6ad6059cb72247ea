from tests import ServiceCase, call, cue, draft


class WalkTests(ServiceCase):
    def start_nested(self):
        edition = self.publication(draft(M=[call('a', 'X'), cue('n', 'N', '主讲后续')],
                                         X=[call('y', 'Y'), cue('r', 'R', '附讲后续')], Y=[]))
        return edition, self.open_route(edition)

    def test_nested_returns(self):
        _, opened = self.start_nested()
        session = opened['session']
        x = self.advance(session, 'enter')['entered']
        y = self.advance(session, 'enter')['entered']
        self.assertEqual([frame['section'] for frame in self.state(session)['chain']], ['M', 'X', 'Y'])
        returned_y = self.advance(session, 'return', y)
        self.assertEqual((returned_y['returned'], returned_y['invocation'], returned_y['next']['step']), (y, x, 'r'))
        self.speak(session, self.claim(session, x))
        returned_x = self.advance(session, 'return', x)
        self.assertEqual((returned_x['returned'], returned_x['invocation'], returned_x['next']['step']),
                         (x, opened['invocation'], 'n'))

    def test_completed_call_cannot_return_twice(self):
        edition = self.publication(draft(M=[call('a', 'X'), cue('n', 'N', '继续')], X=[]))
        session = self.open_route(edition)['session']
        x = self.advance(session, 'enter')['entered']
        first = self.advance(session, 'return', x)
        self.speak(session, self.claim(session))
        before = self.state(session)
        self.rejected('invalid_action', 'advance', session=session, invocation=x, request='second-return', action='return')
        self.assertEqual(self.state(session), before)
        self.assertEqual(first['next']['step'], 'n')
        self.assertEqual(before['next']['action'], 'done')

    def test_open_replay(self):
        edition, opened = self.start_nested()
        session = opened['session']
        x = self.advance(session, 'enter')['entered']
        y = self.advance(session, 'enter')['entered']
        before = self.state(session)
        self.restart()
        self.assertEqual(self.open_route(edition), opened)
        self.assertEqual(self.state(session), before)
        self.assertEqual(self.advance(session, 'return', y)['invocation'], x)
        self.rejected('unknown_edition', 'open', edition='e-missing', request='missing')
        self.assertEqual(self.count('sessions'), 1)

    def test_action_replay(self):
        _, opened = self.start_nested()
        session, m = opened['session'], opened['invocation']
        into_x = self.advance(session, 'enter', m, request='into-x')
        x = into_x['entered']
        y = self.advance(session, 'enter', x)['entered']
        before = self.state(session)
        self.assertEqual(self.advance(session, 'enter', m, request='into-x'), into_x)
        self.assertEqual(self.state(session), before)
        out_y = self.advance(session, 'return', y, request='out-y')
        self.speak(session, self.claim(session))
        before = self.state(session)
        self.assertEqual(self.advance(session, 'return', y, request='out-y'), out_y)
        self.rejected('request_conflict', 'advance', session=session, invocation=x, request='out-y', action='return')
        self.assertEqual(self.state(session), before)

    def test_suspended_parent(self):
        _, opened = self.start_nested()
        session = opened['session']
        x = self.advance(session, 'enter')['entered']
        self.advance(session, 'enter')
        before = self.state(session)
        self.rejected('invalid_action', 'advance', session=session, invocation=x, request='wrong-parent', action='return')
        self.assertEqual(self.state(session), before)
