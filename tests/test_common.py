from tests import ServiceCase, call, cue, draft

LINE = '同一句\n原话 '


class CommonOpeningTests(ServiceCase):
    def paired(self):
        a = self.publication(draft(M=[cue('a1', 'Q', LINE), call('a', 'X')],
                                   X=[cue('a2', 'Q', LINE), cue('a3', 'Q', LINE)]))
        b = self.publication(draft(M=[cue('b1', 'Q', LINE), call('b', 'Y')],
                                   Y=[cue('b2', 'Q', LINE), call('y', 'Z'), cue('r', 'R', '归返句')],
                                   Z=[cue('b3', 'Q', LINE)]))
        locations = [
            {'A': {'path': [], 'step': 'a1'}, 'B': {'path': [], 'step': 'b1'}},
            {'A': {'path': ['a'], 'step': 'a2'}, 'B': {'path': ['b'], 'step': 'b2'}},
            {'A': {'path': ['a'], 'step': 'a3'}, 'B': {'path': ['b', 'y'], 'step': 'b3'}},
        ]
        pair = self.request('pair', editions={'A': a, 'B': b}, pairs=locations)
        return a, b, pair

    def test_pair_rejects_out_of_order_and_different_text(self):
        a, b, _ = self.paired()
        other = self.publication(draft(M=[cue('b1', 'Q', '异文'), call('b', 'Y')],
                                       Y=[cue('b2', 'Q', LINE), cue('r', 'R', '归返句')]))
        before = self.count('editions')
        self.rejected('invalid_pair', 'pair', editions={'A': a, 'B': b}, pairs=[
            {'A': {'path': ['a'], 'step': 'a2'}, 'B': {'path': ['b'], 'step': 'b2'}},
        ])
        self.rejected('invalid_pair', 'pair', editions={'A': a, 'B': other}, pairs=[
            {'A': {'path': [], 'step': 'a1'}, 'B': {'path': [], 'step': 'b1'}},
        ])
        self.assertEqual(self.count('editions'), before)

    def test_choose_before_any_claim_starts_at_first_sentence(self):
        _, b, pair = self.paired()
        session = self.request('open', pair=pair['pair'], request='open')['session']
        state = self.state(session)
        self.assertEqual((state['pair'], state['side'], state['edition'], state['current']), (pair['pair'], None, None, None))
        self.assertEqual(state['chain'], [])
        self.assertEqual(state['next'], {'action': 'claim'})
        self.request('choose', session=session, request='choose', side='B')
        state = self.state(session)
        self.assertEqual((state['side'], state['edition']), ('B', b))
        self.assertEqual([frame['section'] for frame in state['chain']], ['M'])
        self.assertEqual(state['next']['step'], 'b1')

    def test_choose_resumes_at_pending_claim_and_refuses_change(self):
        _, b, pair = self.paired()
        session = self.request('open', pair=pair['pair'], request='open')['session']
        first = self.request('claim', session=session, request='one')
        self.speak(session, first)
        second = self.request('claim', session=session, request='two')
        self.rejected('claim_unavailable', 'claim', session=session, request='too-soon')
        chosen = self.request('choose', session=session, request='pick', side='B')
        self.assertEqual(chosen['side'], 'B')
        state = self.state(session)
        self.assertEqual([frame['section'] for frame in state['chain']], ['M', 'Y'])
        self.assertEqual(state['pending'], [second])
        self.assertEqual(state['next']['action'], 'settle')
        self.assertEqual(self.request('choose', session=session, request='pick', side='B'), chosen)
        self.rejected('request_conflict', 'choose', session=session, request='pick', side='A')
        self.rejected('invalid_action', 'switch', session=session, edition=b, request='switch')

    def test_walk_after_choice_skips_spoken_common_positions(self):
        a, b, pair = self.paired()
        session = self.request('open', pair=pair['pair'], request='open')['session']
        first = self.request('claim', session=session, request='one')
        self.speak(session, first)
        second = self.request('claim', session=session, request='two')
        self.request('choose', session=session, request='pick', side='B')
        self.speak(session, second)
        y = self.state(session)['current']
        z = self.advance(session, 'enter', y)['entered']
        third = self.claim(session, z)
        self.assertEqual(third['step'], 'b3')
        self.speak(session, third)
        returned = self.advance(session, 'return', z)
        self.assertEqual(returned['next']['step'], 'r')
        r = self.speak(session, self.claim(session, returned['invocation']))
        self.advance(session, 'return', returned['invocation'])
        album = self.request('close', session=session)
        self.assertEqual([row['claim'] for row in album['transcript']],
                         [first['claim'], second['claim'], third['claim'], r['claim']])
        self.assertEqual([row['selected_origin']['step'] for row in album['transcript'][:2]],
                         ['b1', 'b2'])
        self.assertNotIn('selected_origin', album['transcript'][2])
        self.assertNotIn('selected_origin', album['transcript'][3])
        self.assertEqual(self.request('lookup', album=album['album']), album)

    def test_close_requires_chosen_side_and_settled_claims(self):
        _, _, pair = self.paired()
        session = self.request('open', pair=pair['pair'], request='open')['session']
        self.rejected('not_ready_to_close', 'close', session=session)
        for number in (1, 2, 3):
            self.speak(session, self.request('claim', session=session, request=f'c{number}'))
        self.assertEqual(self.state(session)['next'], {'action': 'choose'})
        self.rejected('not_ready_to_close', 'close', session=session)


class CommonHelperTests(ServiceCase):
    def test_common_claim_replays_by_request_after_choice(self):
        a = self.publication(draft(M=[cue('a1', 'Q', LINE)]))
        b = self.publication(draft(M=[cue('b1', 'Q', LINE)]))
        pair = self.request('pair', editions={'A': a, 'B': b},
                            pairs=[{'A': {'path': [], 'step': 'a1'}, 'B': {'path': [], 'step': 'b1'}}])
        session = self.request('open', pair=pair['pair'], request='open')['session']
        reserved = self.request('claim', session=session, request='keep')
        self.request('choose', session=session, request='pick', side='A')
        self.assertEqual(self.request('claim', session=session, request='keep'), reserved)
        self.assertEqual(self.request('open', pair=pair['pair'], request='open')['session'], session)
