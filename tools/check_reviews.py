#!/usr/bin/env python3
"""Validate review files: TOML front matter parses, schema is respected.

  .venv/bin/python -I tools/check_reviews.py
  .venv/bin/python -I tools/check_reviews.py --session sessions/session_2026-12-11 --quiet
"""
import argparse
import glob
import os
import re
import sys
import tomllib

VERDICTS = {"best", "fine", "mistake", "blunder"}
OVERALL = {"best", "mixed", "mistake", "blunder"}
CONF = {"high", "med", "low"}
ERROR_TAGS = {"hand-selection", "domination", "price", "initiative", "range-rank",
              "sizing-target", "board-change", "commitment", "fold-equity",
              "bluff-catcher", "arithmetic"}
POSITIVE_TAGS = {"pot-control", "correct-fold", "value-sizing", "semi-bluff", "check-back"}
FLAGS = {"defensible-deviation", "uncertain", "hard", "reviewer-missed", "fits-none", "solver-request"}


def front_matter(text):
    m = re.match(r"\+\+\+\s*\n(.*?)\n\+\+\+", text, re.S)
    if not m:
        return None
    return tomllib.loads(m.group(1))


def check_text(text):
    """Validate one review document held in memory.

    The single source of truth for the review schema: check() is the file
    wrapper, and review_session.py validates the model's reply with this
    before it writes anything to disk.
    """
    errs = []
    try:
        fm = front_matter(text)
    except tomllib.TOMLDecodeError as exc:
        return [f"invalid TOML front matter: {exc}"]
    if fm is None:
        return ["no +++ TOML front matter"]
    if "hand" not in fm:
        errs.append("missing hand")
    if fm.get("overall") not in OVERALL:
        errs.append(f"bad overall {fm.get('overall')!r}")
    for f in fm.get("flags", []):
        if f not in FLAGS:
            errs.append(f"unknown flag {f!r}")
    decs = fm.get("decision", [])
    if not decs:
        errs.append("no [[decision]] blocks")
    for i, d in enumerate(decs, 1):
        if d.get("verdict") not in VERDICTS:
            errs.append(f"decision {i}: bad verdict {d.get('verdict')!r}")
        if d.get("confidence") not in CONF:
            errs.append(f"decision {i}: bad confidence {d.get('confidence')!r}")
        ev = d.get("ev_lost_bb")
        if not isinstance(ev, (int, float)) or ev < 0:
            errs.append(f"decision {i}: ev_lost_bb must be a non-negative number")
        for t in d.get("tags", []):
            if t not in ERROR_TAGS:
                errs.append(f"decision {i}: unknown tag {t!r}")
        for p in d.get("positive", []):
            if p != "NONE" and p not in POSITIVE_TAGS:
                errs.append(f"decision {i}: unknown positive {p!r}")
    if "key_cue" not in fm:
        errs.append("missing key_cue")
    return errs


def check(path):
    return check_text(open(path).read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="sessions")
    ap.add_argument("--session")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if a.session:
        files = sorted(glob.glob(os.path.join(a.session, "reviews", "*.md")))
    else:
        files = sorted(glob.glob(os.path.join(a.root, "session_*", "reviews", "*.md")))
    bad = 0
    for f in files:
        e = check(f)
        if e:
            bad += 1
            print(f"FAIL {f}")
            for x in e:
                print(f"   - {x}")
        elif not a.quiet:
            print(f"ok   {f}")
    print(f"\n{len(files)} reviews, {bad} failed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
