from speech.common import list_common_receipts
from speech.receipts import list_receipts


def _origins_from_source(source):
    return {
        'edition': source['edition'], 'path': list(source['path']),
        'section': source['section'], 'step': source['step'], 'cue': source['cue'],
    }


def build_transcript(db, session, side=None):
    rows = [(receipt.spoken_at, 0, receipt.as_result()) for receipt in list_receipts(db, session)]
    if side is not None:
        for receipt in list_common_receipts(db, session):
            rows.append((receipt.spoken_at, 1, {
                **receipt.as_result(),
                'selected_origin': _origins_from_source(receipt.origins[side]),
            }))
    rows.sort(key=lambda item: (item[0], item[1]))
    return [row for _, _, row in rows]
