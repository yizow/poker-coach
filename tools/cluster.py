#!/usr/bin/env python3
"""Cluster reviews by tag.

  .venv/bin/python -I tools/cluster.py
  .venv/bin/python -I tools/cluster.py --session session_2026-12-11
"""
import argparse
import collections
import glob
import os
import re
import sys
import tomllib


def front_matter(path):
    text = open(path).read()
    m = re.match(r"\+\+\+\s*\n(.*?)\n\+\+\+", text, re.S)
    return tomllib.loads(m.group(1)) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="sessions")
    ap.add_argument("--session")
    a = ap.parse_args()

    by_tag = collections.defaultdict(lambda: {"pri": 0, "sec": 0, "ev": 0.0, "hands": set(), "street": collections.Counter()})
    by_combo = collections.defaultdict(lambda: {"n": 0, "ev": 0.0, "hands": set()})
    positives = collections.Counter()
    positive_hands = collections.defaultdict(set)
    untagged_ev = 0.0
    n_untagged = 0
    total_ev = 0.0
    n_hand_files = 0
    n_decisions = 0

    pattern = os.path.join(a.root, a.session or "session_*", "reviews", "*.md")
    for f in sorted(glob.glob(pattern, recursive=True)):
        fm = front_matter(f)
        if not fm:
            continue
        n_hand_files += 1
        hand = fm.get("hand", os.path.basename(f).replace(".md", ""))
        for i, d in enumerate(fm.get("decision", []), 1):
            n_decisions += 1
            ev = float(d.get("ev_lost_bb", 0))
            total_ev += ev
            tags = list(d.get("tags", []))
            for k, t in enumerate(tags):
                # EV belongs to the decision, so only the primary tag is charged
                # with it. Secondaries are counted, never charged. Otherwise a
                # two-tag decision would contribute its loss twice.
                primary = k == 0
                by_tag[t]["pri" if primary else "sec"] += 1
                if primary:
                    by_tag[t]["ev"] += ev
                by_tag[t]["hands"].add(hand)
                by_tag[t]["street"][d.get("street", "?")] += 1
            if tags:
                ck = tuple(sorted(tags))
                by_combo[ck]["n"] += 1
                by_combo[ck]["ev"] += ev
                by_combo[ck]["hands"].add(hand)
            elif ev > 0:
                # A priced decision the reviewer judged not an error: no tag.
                untagged_ev += ev
                n_untagged += 1
            for p in d.get("positive", []):
                positives[p] += 1
                positive_hands[p].add(hand)

    print(f"{n_hand_files} reviews, {n_decisions} decisions, {total_ev:.1f}bb total EV lost\n")
    print("BY TAG  (EV charged to the primary tag only, so the column sums to the total)")
    print(f"{'tag':<16}{'primary':>8}{'second':>7}{'EV':>9}  streets")
    for t, v in sorted(by_tag.items(), key=lambda x: (-x[1]["ev"], -x[1]["pri"])):
        st = ", ".join(f"{k}:{c}" for k, c in v["street"].most_common())
        print(f"{t:<16}{v['pri']:>8}{v['sec']:>7}{v['ev']:>9.1f}  {st}")
    if n_untagged:
        print(f"{'(no tag — fine)':<16}{0:>8}{0:>7}{untagged_ev:>9.1f}  {'':}")
        print(f"\n  charged {total_ev - untagged_ev:.1f}bb to primary tags "
              f"+ {untagged_ev:.1f}bb untagged = {total_ev:.1f}bb total")

    print("\nRECURRING COMBINATIONS (2+ decisions)")
    for ck, v in sorted(by_combo.items(), key=lambda x: (-x[1]["n"], -x[1]["ev"])):
        if v["n"] >= 2:
            print(f"  {'+'.join(ck):<40} n={v['n']:<3} EV={v['ev']:.1f}  hands={len(v['hands'])}")

    print("\nPOSITIVES")
    for p, c in positives.most_common():
        print(f"  {p:<18}{c:>3}   {len(positive_hands[p])} hands")


if __name__ == "__main__":
    main()
