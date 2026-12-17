#!/usr/bin/env python3
"""Audit the pipeline end to end. Non-zero exit means something is wrong.

  .venv/bin/python -I tools/audit.py
"""
import glob
import json
import os
import re
import sys
import tomllib

sys.path.insert(0, os.path.dirname(__file__))
from check_reviews import check as check_review  # noqa: E402

FAIL = []


def fail(msg):
    FAIL.append(msg)
    print(f"FAIL  {msg}")


def ok(msg):
    print(f"ok    {msg}")


def session_of(path):
    """sessions/<session>/<kind>/<file> -> <session>"""
    return os.path.basename(os.path.dirname(os.path.dirname(path)))


def main():
    sessions = sorted(d for d in glob.glob("sessions/session_*") if os.path.isdir(d))

    # 1. PHH, and the per-session conversion reports that describe it
    phh = sorted(glob.glob("sessions/session_*/phh/*.phh"))
    vmap = {}
    for report in sorted(glob.glob("sessions/session_*/conversion_report.json")):
        sess = os.path.basename(os.path.dirname(report))
        for h in json.load(open(report)).get("hands", []):
            vmap[(sess, h["hand_no"])] = h.get("pokerkit_verified", True)
    ok(f"{len(phh)} PHH files across {len(sessions)} sessions")

    # 2. packets
    packets = sorted(glob.glob("sessions/session_*/packets/*.md"))
    ok(f"{len(packets)} packets")

    # 3. reviews parse and respect the schema
    reviews = sorted(glob.glob("sessions/session_*/reviews/*.md"))
    bad = 0
    for f in reviews:
        e = check_review(f)
        if e:
            bad += 1
            fail(f"{f}: {'; '.join(e)}")
    ok(f"{len(reviews)} reviews, {bad} schema failures")

    # 4. every review has a packet in the same session
    pkt = {(session_of(p), os.path.basename(p)) for p in packets}
    for r in reviews:
        if (session_of(r), os.path.basename(r)) not in pkt:
            fail(f"review {r} has no packet")

    # 5. packets are blind (at most hero's 2 cards plus a 5-card board) and
    #    every one of them actually contains a decision to review
    CARD = re.compile(r"\b(?:[2-9TJQKA][shdc])\b")
    for f in packets:
        text = open(f).read()
        seen = set(CARD.findall(text))
        if len(seen) > 7:
            fail(f"packet {f} shows {len(seen)} distinct cards (max 2 hero + 5 board): {sorted(seen)}")
        if "## Decision" not in text:
            fail(f"packet {f} contains no decision")

    # 6. unverified hands are flagged in their packets
    for f in packets:
        n = int(re.search(r"(\d+)", os.path.basename(f)).group(1))
        if vmap.get((session_of(f), n)) is False:
            if "NOT PokerKit-verified" not in open(f).read():
                fail(f"packet {f} is unverified but not flagged")

    # 7. stored stats match a fresh recomputation from that session's PHH
    import session_stats
    stored = sorted(glob.glob("sessions/session_*/stats.toml"))
    for f in stored:
        d = tomllib.load(open(f, "rb"))
        src = d.get("source")
        if not src or not os.path.isdir(src):
            fail(f"{f}: source {src!r} missing")
            continue
        counts, _, total, dealt = session_stats.collect(src)
        if (d["hands_total"], d["hands_dealt"]) != (total, dealt):
            fail(f"{f}: hand counts differ from recomputation")
        for m in session_stats.METRICS:
            k, n = counts[m]
            if (d["metric"][m]["k"], d["metric"][m]["n"]) != (k, n):
                fail(f"{f}: metric {m} is stale ({d['metric'][m]} vs {k}/{n})")
    if stored:
        ok(f"{len(stored)} stats files match recomputation")

    print()
    if FAIL:
        print(f"AUDIT FAILED — {len(FAIL)} problem(s)")
        sys.exit(1)
    print("AUDIT PASSED")


if __name__ == "__main__":
    main()
