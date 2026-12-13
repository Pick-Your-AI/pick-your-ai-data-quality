"""Replay a manually prepared single-PR transcript. Emit advisory JSON to stdout."""
import argparse
import json
import re
from collections import Counter
from pathlib import Path


COMMAND = re.compile(r"/tribunal ai=(yes|no|partial) read=(yes|no)")
LABELS = {"yes": "AI-generated", "partial": "AI-assisted", "no": "human-authored"}


def required_text(record, key):
    value = record[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"expected nonempty string for {key}")
    return value


def tally(transcript):
    author = required_text(transcript, "author").strip().casefold()
    writers = transcript["eligible_humans"]
    if not isinstance(writers, list) or not all(isinstance(w, str) and w.strip() for w in writers):
        raise ValueError("expected eligible_humans list of logins")
    eligible = {w.strip().casefold() for w in writers} - {author}
    events = transcript["events"]
    if not isinstance(events, list):
        raise ValueError("expected events list")

    head = None
    ballots = {}
    comment_state = {}
    for event in events:
        kind = required_text(event, "type")
        if kind == "head":
            head = required_text(event, "sha")
            if not re.fullmatch(r"[0-9a-f]{40}", head):
                raise ValueError("expected full head SHA")
            ballots.clear()
            continue
        if head is None:
            raise ValueError("first event must establish the head")
        cid = required_text(event, "id")
        if kind in {"edited", "deleted"}:
            if cid not in comment_state:
                raise ValueError("missing original comment")
            if comment_state[cid] == "deleted":
                raise ValueError("comment already deleted")
            comment_state[cid] = kind
            ballots = {login: ballot for login, ballot in ballots.items() if ballot[0] != cid}
            continue
        if kind != "created" or cid in comment_state:
            raise ValueError("unexpected event or duplicate comment")
        comment_state[cid] = kind
        login = required_text(event, "login").strip().casefold()
        body = event["body"]
        if not isinstance(body, str):
            raise ValueError("expected comment body string")
        command = COMMAND.fullmatch(body.strip())
        if login in eligible and command:
            ballots[login] = (cid, *command.groups())

    if head is None:
        raise ValueError("missing head")
    reads = Counter(ai for _, ai, read in ballots.values() if read == "yes")
    readers = sum(reads.values())
    majority = next((LABELS[ai] for ai, n in reads.items() if 2 * n > readers), None)
    return {"head": head, "readers": readers, "quorum_met": readers >= 3,
            "advisory_label": majority if readers >= 3 else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcript", type=Path)
    args = parser.parse_args()
    try:
        report = tally(json.loads(args.transcript.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(f"invalid transcript: {exc}")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
