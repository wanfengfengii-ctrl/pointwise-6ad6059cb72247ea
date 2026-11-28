from handover.closeout import load_closeout
from handover.local_runtime import text_field


def lookup_closeout(db, *, album):
    return load_closeout(db, text_field(album, 'album'))
