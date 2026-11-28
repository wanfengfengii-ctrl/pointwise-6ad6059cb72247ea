from tests import ServiceCase, call, cue, draft


class SpeechTests(ServiceCase):
    def start_repeated(self):
        edition = self.publication(draft(M=[call('a', 'X'), call('b', 'X')], X=[cue('q', 'Q', ' 旧单\n原话 ')]))
        opened = self.open_route(edition)
        self.advance(opened['session'], 'enter')
        return edition, opened['session']

    def test_receipt_and_repeated_invocation(self):
        edition, session = self.start_repeated()
        first = self.claim(session)
        self.assertEqual(self.state(session)['pending'], [first])
        first_receipt = self.speak(session, first)
        self.assertEqual((first_receipt['edition'], first_receipt['text']), (edition, ' 旧单\n原话 '))
        self.assertEqual(self.speak(session, first), first_receipt)
        self.advance(session, 'return')
        later = self.advance(session, 'enter')['entered']
        second = self.claim(session, later)
        second_receipt = self.speak(session, second)
        self.assertNotEqual(first['invocation'], later)
        self.assertNotEqual(first['claim'], second['claim'])
        self.assertLess(first_receipt['spoken_at'], second_receipt['spoken_at'])
        self.assertEqual([item['cue'] for item in self.state(session)['spoken']], ['Q', 'Q'])
        self.assertEqual(self.speak(session, first), first_receipt)

    def test_claim_replay(self):
        _, session = self.start_repeated()
        original = self.claim(session, request='reserve')
        before = self.state(session)
        self.assertEqual(self.claim(session, request='reserve'), original)
        self.rejected('claim_unavailable', 'claim', session=session, invocation=original['invocation'], request='new')
        root = before['chain'][0]['invocation']
        self.rejected('request_conflict', 'claim', session=session, invocation=root, request='reserve')
        self.assertEqual(self.state(session), before)

    def test_cross_session(self):
        edition, first_session = self.start_repeated()
        claim = self.claim(first_session)
        second_session = self.open_route(edition, request='second')['session']
        first_before, second_before = self.state(first_session), self.state(second_session)
        self.rejected('unknown_claim', 'speak', session=second_session, claim=claim['claim'])
        self.assertEqual(self.state(first_session), first_before)
        self.assertEqual(self.state(second_session), second_before)
        receipt = self.speak(first_session, claim)
        self.rejected('unknown_claim', 'speak', session=second_session, claim=receipt['claim'])

    def test_suspended_claim_can_be_spoken_after_its_child_returns(self):
        edition = self.publication(draft(M=[call('a', 'X')], X=[cue('q', 'Q', '甲'), call('y', 'Y')], Y=[]))
        session = self.open_route(edition)['session']
        self.advance(session, 'enter')
        claim = self.claim(session)
        self.advance(session, 'enter')
        self.rejected('claim_not_current', 'speak', session=session, claim=claim['claim'])
        self.assertEqual(self.state(session)['pending'], [claim])
        self.assertEqual(self.state(session)['spoken'], [])
        self.advance(session, 'return')
        self.assertEqual(self.speak(session, claim)['invocation'], claim['invocation'])
