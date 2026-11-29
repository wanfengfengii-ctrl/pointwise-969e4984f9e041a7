"""Prepare two recordings with equal first samples through the existing HTTP API."""
import json
from tempfile import TemporaryDirectory

from tests.fixture import CHAPTERS, LECTURE, ServicePair


def require_status(result, expected):
    if result.get("status") != expected:
        raise AssertionError(f"expected {expected!r}, received {result!r}")
    return result


def prepare_quote_inputs(pair):
    edition = require_status(pair.source("/prepare", {
        "lecture": LECTURE, "request_id": "quote-demo-draft", "chapters": CHAPTERS,
    }), "published")
    items = {}
    for key, chapter, start, end, samples in (
        ("F", "开场", 0, 2, [11, -7]),
        ("G", "示范", 2, 5, [11, 0, -4]),
    ):
        recorded = require_status(pair.source("/record", {
            "edition_id": edition["edition_id"], "chapter": chapter,
            "request_id": f"quote-demo-{key}", "samples": samples,
        }), "recorded")
        origin = recorded["origin"]
        if (origin["start"], origin["end"]) != (start, end):
            raise AssertionError(f"unexpected recording bounds: {origin!r}")
        piece_id = origin["piece_id"]
        claim = require_status(pair.listener("/claim", {
            "piece_id": piece_id, "seat": "A", "request_id": f"quote-demo-claim-{key}",
        }), "claimed")
        receipt = require_status(pair.listener("/receive", {
            "piece_id": piece_id, "request_id": f"quote-demo-receive-{key}",
        }), "received")
        items[key] = {"origin": origin, "token": claim["token"], "samples": samples, "receipt": receipt}

    first_id = items["F"]["origin"]["piece_id"]
    second_id = items["G"]["origin"]["piece_id"]
    if first_id == second_id:
        raise AssertionError("expected two different recordings")
    require_status(pair.source("/sample", piece_id=first_id), "source_gone")
    previous = require_status(pair.source("/origin", piece_id=first_id), "found")
    if previous["origin"] != items["F"]["origin"]:
        raise AssertionError("the recording log changed after the slot was reused")
    return items


def main():
    with TemporaryDirectory(prefix="lecture-quote-inputs-") as directory:
        pair = ServicePair(directory)
        try:
            pair.start("source")
            pair.start("listener")
            items = prepare_quote_inputs(pair)
            pair.stop("source")
            playback = {}
            for key, item in items.items():
                result = require_status(pair.listener("/play", {"token": item["token"]}), "played")
                if result["origin"] != item["origin"] or result["samples"] != item["samples"]:
                    raise AssertionError(f"ordinary playback disagrees with recording {key}")
                playback[key] = result
        finally:
            pair.stop("listener")
            pair.stop("source")
    print(json.dumps(playback, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
