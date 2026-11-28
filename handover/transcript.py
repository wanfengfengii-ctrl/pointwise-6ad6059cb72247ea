from speech.receipts import list_receipts


def build_transcript(db, session):
    return [receipt.as_result() for receipt in list_receipts(db, session)]
