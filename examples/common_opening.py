import argparse
import json
import tempfile
import unittest
from pathlib import Path

from tests import call, cue, draft
from tests.test_http import Client, running_server


CHECK = unittest.TestCase()
LINE = "请看水纹。"
PAIR_LOCATIONS = [
    {"A": {"path": [], "step": "a1"}, "B": {"path": ["b"], "step": "b1"}},
    {"A": {"path": ["x"], "step": "a2"}, "B": {"path": ["b", "y"], "step": "b2"}},
]


def publish(client, document):
    revision = client.post("edit", **document)["revision"]
    return client.post("freeze", revision=revision)["edition"]


def quay(second=LINE):
    return draft(M=[call("b", "Y")],
                 Y=[cue("b1", "Q", LINE), call("y", "Z"), cue("r", "R", "沿堤向前。")],
                 Z=[cue("b2", "Q", second), cue("b3", "Q", LINE)])


def sample_editions(client):
    return {
        "A": publish(client, draft(M=[cue("a1", "Q", LINE), call("x", "X")],
                                   X=[cue("a2", "Q", LINE), cue("a3", "Q", LINE)])),
        "B": publish(client, quay()),
    }


def baseline_case(client):
    editions = sample_editions(client)
    for side, expected in {"A": [([], "a1"), (["x"], "a2"), (["x"], "a3")],
                           "B": [(["b"], "b1"), (["b", "y"], "b2"),
                                 (["b", "y"], "b3"), (["b"], "r")]}.items():
        trial = client.post("preview", edition=editions[side])
        observed = [(action["path"], action["step"]) for action in trial["actions"]
                    if action["action"] == "claim"]
        CHECK.assertEqual(observed, expected)
    opened = client.post("open", edition=editions["A"], request="v1-early")
    session, root = opened["session"], opened["invocation"]
    first = client.speak(session, client.claim(session, root))
    switched = client.post("switch", session=session, edition=editions["B"], request="early")
    CHECK.assertEqual(switched["next"]["step"], "b")
    child = client.advance(session, root, "enter")["entered"]
    new_claim = client.claim(session, child)
    CHECK.assertEqual((new_claim["step"], new_claim["text"]), ("b1", first["text"]))
    CHECK.assertNotEqual(new_claim["claim"], first["claim"])

    opened = client.post("open", edition=editions["A"], request="v1-late")
    session, root = opened["session"], opened["invocation"]
    client.speak(session, client.claim(session, root))
    child = client.advance(session, root, "enter")["entered"]
    pending = client.claim(session, child)
    old = client.post("state", session=session)
    client.reject("switch", 409, "unsafe_switch", session=session, edition=editions["B"], request="late")
    CHECK.assertEqual(client.post("state", session=session), old)
    CHECK.assertEqual(old["pending"], [pending])
    CHECK.assertEqual([item["section"] for item in old["chain"]], ["M", "X"])
    return {"v1_early_next_claim": new_claim, "v1_late_pending": pending, "v1_late_chain": old["chain"]}


def blocked(client, operation, **fields):
    status, body = client._request(operation, fields)
    CHECK.assertEqual((status, body.get("ok")), (409, False), body)


def common_claim(client, session, request):
    return client.post("claim", session=session, request=request)


def check_origins(receipt, index, editions):
    for side, section in zip(("A", "B"), (("M", "Y"), ("X", "Z"))[index]):
        expected = {**PAIR_LOCATIONS[index][side], "edition": editions[side], "section": section, "cue": "Q"}
        CHECK.assertEqual(receipt["origins"][side], expected)


def feature_case(db):
    with running_server(db) as url:
        client = Client(url, "paired-start")
        editions = sample_editions(client)
        crossed = [{"A": first["A"], "B": other["B"]}
                   for first, other in zip(PAIR_LOCATIONS, reversed(PAIR_LOCATIONS))]
        for choices in (crossed, PAIR_LOCATIONS[1:]):
            blocked(client, "pair", editions=editions, pairs=choices)
        wrong_b = publish(client, quay("请看码头。"))
        blocked(client, "pair", editions={**editions, "B": wrong_b}, pairs=PAIR_LOCATIONS)
        published = client.post("pair", editions=editions, pairs=PAIR_LOCATIONS)
        CHECK.assertEqual(published["editions"], editions)
        CHECK.assertEqual(len(published["pairs"]), 2)
        for index, item in enumerate(published["pairs"]):
            check_origins({"origins": item}, index, editions)
        pair = published["pair"]

        empty = client.post("open", pair=pair, request="pick-before-claim")["session"]
        client.post("choose", session=empty, request="choose-a", side="A")
        at_start = client.post("state", session=empty)
        CHECK.assertEqual([frame["section"] for frame in at_start["chain"]], ["M"])
        CHECK.assertEqual(client.claim(empty, at_start["current"])["step"], "a1")

        demo = client.post("open", pair=pair, request="exhaust-prefix")["session"]
        for number in (1, 2):
            client.speak(demo, common_claim(client, demo, f"prefix-{number}"))
        blocked(client, "claim", session=demo, request="third")
        blocked(client, "close", session=demo)

        session = client.post("open", pair=pair, request="pick-with-pending")["session"]
        first = common_claim(client, session, "one")
        blocked(client, "claim", session=session, request="too-soon")
        first_receipt = client.speak(session, first)
        second = common_claim(client, session, "two")
        CHECK.assertEqual(client.post("state", session=session)["chain"], [])
        operation = {"session": session, "request": "choose-b", "side": "B"}
        selected = client.post("choose", **operation)

    with running_server(db) as url:
        client = Client(url, "paired-resume")
        CHECK.assertEqual(client.post("choose", **operation), selected)
        blocked(client, "choose", **{**operation, "side": "A"})
        blocked(client, "choose", **{**operation, "request": "choose-again", "side": "A"})
        state = client.post("state", session=session)
        CHECK.assertEqual((state["pair"], state["side"], state["edition"]), (pair, "B", editions["B"]))
        CHECK.assertEqual([frame["section"] for frame in state["chain"]], ["M", "Y", "Z"])
        CHECK.assertEqual([frame["site"] for frame in state["chain"]], [None, "b", "y"])
        CHECK.assertEqual(state["chain"][-1]["return_to"], {"section": "Y", "step": "r"})
        CHECK.assertEqual(state["pending"], [second])
        CHECK.assertEqual(state["spoken"], [first_receipt])
        CHECK.assertEqual(common_claim(client, session, "two"), second)
        CHECK.assertEqual(client.speak(session, first), first_receipt)
        z = state["current"]
        blocked(client, "claim", session=session, invocation=z, request="skip-pending")
        blocked(client, "advance", session=session, invocation=z, request="early-return", action="return")
        blocked(client, "close", session=session)
        second_receipt = client.speak(session, second)
        CHECK.assertEqual(second_receipt["claim"], second["claim"])
        CHECK.assertLess(first_receipt["spoken_at"], second_receipt["spoken_at"])
        for index, (claim, receipt) in enumerate(((first, first_receipt), (second, second_receipt))):
            check_origins(claim, index, editions)
            check_origins(receipt, index, editions)
            CHECK.assertEqual(receipt["text"], LINE)
        third = client.claim(session, z)
        CHECK.assertEqual((third["step"], third["cue"], third["text"]), ("b3", "Q", LINE))
        third_receipt = client.speak(session, third)
        returned = client.advance(session, z, "return")
        CHECK.assertEqual(returned["next"]["step"], "r")
        fourth_receipt = client.speak(session, client.claim(session, returned["invocation"]))
        client.advance(session, returned["invocation"], "return")
        album = client.post("close", session=session)
        CHECK.assertEqual(album["edition"], editions["B"])
        CHECK.assertEqual([row["claim"] for row in album["transcript"]],
                          [r["claim"] for r in (first_receipt, second_receipt, third_receipt, fourth_receipt)])
        for index, row in enumerate(album["transcript"][:2]):
            check_origins(row, index, editions)
            CHECK.assertEqual(row["selected_origin"], row["origins"]["B"])

    with running_server(db) as url:
        client = Client(url, "paired-readback")
        CHECK.assertEqual(client.post("lookup", album=album["album"]), album)
        CHECK.assertEqual(client.post("close", session=session), album)
        CHECK.assertEqual(client.speak(session, second), second_receipt)
    return {"case_id": "paired-opening", "pair": published, "chosen_chain": state["chain"],
            "pending_at_choice": second, "after_return": returned["next"], "album": album}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("baseline", "feature"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        db = Path(directory) / "guide.sqlite3"
        if args.mode == "baseline":
            with running_server(db) as url:
                result = baseline_case(Client(url, "ordinary-opening"))
        else:
            result = feature_case(db)
    print("POINTWISE_SCENARIO " + json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
