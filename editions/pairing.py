import json
from dataclasses import dataclass

from editions.freeze import load_edition
from handover.local_runtime import Fault, text_field


PAIR_SCHEMA = '''
CREATE TABLE IF NOT EXISTS pairs (
    pair TEXT PRIMARY KEY,
    editions TEXT NOT NULL,
    pairs TEXT NOT NULL,
    texts TEXT NOT NULL,
    accepted INTEGER NOT NULL UNIQUE
);
'''

SIDES = ('A', 'B')


@dataclass(frozen=True)
class Pair:
    pair: str
    editions: dict
    pairs: tuple
    texts: tuple


def _path(value):
    if not isinstance(value, list):
        raise Fault('invalid_input', 'A pair path must be an array.', 400)
    for item in value:
        text_field(item, 'path step')
    return tuple(value)


def _location(value):
    if not isinstance(value, dict) or set(value) != {'path', 'step'}:
        raise Fault('invalid_input', 'A pair location needs path and step.', 400)
    return {'path': _path(value['path']), 'step': text_field(value['step'], 'step')}


def _claim_locations(edition):
    return [
        {'path': list(action['path']), 'section': action['section'],
         'step': action['step'], 'cue': action['cue'], 'text': action['text']}
        for action in edition.preview.actions if action['action'] == 'claim'
    ]


def _source(edition, location):
    return {
        'edition': edition.edition, 'path': list(location['path']),
        'section': location['section'], 'step': location['step'], 'cue': location['cue'],
    }


def pair_editions(db, seq, *, editions, pairs):
    if not isinstance(editions, dict) or set(editions) != set(SIDES):
        raise Fault('invalid_input', 'editions must name the two sides A and B.', 400)
    for side in SIDES:
        text_field(editions[side], f'editions {side}')
    frozen = {side: load_edition(db, editions[side]) for side in SIDES}
    if frozen['A'].script != frozen['B'].script or frozen['A'].revision == frozen['B'].revision:
        raise Fault('invalid_pair', 'The two editions must be different revisions of one script.', 409)

    if not isinstance(pairs, list) or not pairs:
        raise Fault('invalid_input', 'pairs must be a nonempty array.', 400)
    requested = []
    for item in pairs:
        if not isinstance(item, dict) or set(item) != set(SIDES):
            raise Fault('invalid_input', 'Each pair needs an A and a B location.', 400)
        requested.append({side: _location(item[side]) for side in SIDES})

    claims = {side: _claim_locations(frozen[side]) for side in SIDES}
    if any(len(claims[side]) < len(requested) for side in SIDES):
        raise Fault('invalid_pair', 'A pair leaves a required cue position out of order.', 409)
    for index, wanted in enumerate(requested):
        for side in SIDES:
            expected = claims[side][index]
            if wanted[side]['path'] != tuple(expected['path']) or wanted[side]['step'] != expected['step']:
                raise Fault('invalid_pair', 'The pair does not follow this side\'s cue order from the first sentence.', 409)
        if claims['A'][index]['text'] != claims['B'][index]['text']:
            raise Fault('invalid_pair', 'Paired sentences must be identical word for word.', 409)

    sources = [
        {side: _source(frozen[side], claims[side][index]) for side in SIDES}
        for index in range(len(requested))
    ]
    texts = [claims['A'][index]['text'] for index in range(len(requested))]
    number = seq.take()
    pair = f'p{number}'
    db.execute(
        'INSERT INTO pairs (pair, editions, pairs, texts, accepted) VALUES (?, ?, ?, ?, ?)',
        (pair, json.dumps(editions), json.dumps(sources), json.dumps(texts), number),
    )
    return {'pair': pair, 'editions': dict(editions), 'pairs': sources}


def load_pair(db, pair):
    row = db.execute('SELECT * FROM pairs WHERE pair = ?', (pair,)).fetchone()
    if row is None:
        raise Fault('unknown_pair', 'Unknown pair.', 404)
    return Pair(row['pair'], json.loads(row['editions']), tuple(json.loads(row['pairs'])),
                tuple(json.loads(row['texts'])))
