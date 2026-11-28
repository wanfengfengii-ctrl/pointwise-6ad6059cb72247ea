from handover.local_runtime import text_field
from scripts.draft_store import insert_revision
from scripts.sections import parse_sections


def edit_revision(db, seq, *, script, entry, sections):
    text_field(script, 'script')
    parsed = parse_sections(entry, sections)
    revision = insert_revision(db, seq, script, entry, parsed)
    return {'script': script, 'revision': revision}
