#!/usr/bin/env python3
"""Per-session action frequencies, computed from PHH.

  .venv/bin/python -I tools/session_stats.py                 # write all sessions
  .venv/bin/python -I tools/session_stats.py --session sessions/session_2026-12-11
  .venv/bin/python -I tools/session_stats.py --total         # sum every session file
  .venv/bin/python -I tools/session_stats.py --compare session_2026-12-11 session_2026-12-13

Counts are the primitive: every metric stores {k, n}. Percentages and intervals are
derived at read time and are never stored, so counts compose exactly across sessions
while rates do not.
"""
import argparse
import glob
import math
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import phh_replay  # noqa: E402

METRICS = ["vpip", "pfr", "three_bet", "limp", "cbet", "fold_to_cbet"]


def wilson(k, n, z=1.96):
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - m) / d), min(1.0, (c + m) / d)


def collect(session_dir, hero_name=phh_replay.DEFAULT_HERO):
    counts = {m: [0, 0] for m in METRICS}
    pos = {}
    total = dealt = 0
    for f in sorted(glob.glob(os.path.join(session_dir, "phh", "*.phh"))):
        total += 1
        a = phh_replay.analyse_path(f, hero_name)
        if a["hero"] is None:
            continue
        dealt += 1
        p = a["hero_pos"]
        if p is not None:
            pos.setdefault(p, {"vpip": [0, 0], "pfr": [0, 0]})
            pos[p]["vpip"][1] += 1
            pos[p]["pfr"][1] += 1

        if a["hero_vpip"]:
            counts["vpip"][0] += 1
            if p is not None:
                pos[p]["vpip"][0] += 1
        counts["vpip"][1] += 1

        if a["hero_raised_preflop"]:
            counts["pfr"][0] += 1
            if p is not None:
                pos[p]["pfr"][0] += 1
        counts["pfr"][1] += 1

        if a["raises_before_hero"] >= 1:
            counts["three_bet"][1] += 1
            if a["hero_preflop"] == "raise":
                counts["three_bet"][0] += 1

        if a["hero_preflop"] == "call" and a["raises_before_hero"] == 0:
            counts["limp"][0] += 1
            counts["limp"][1] += 1
        elif a["hero_preflop"] is not None:
            counts["limp"][1] += 1

        if a["cbet_opportunity"]:
            counts["cbet"][1] += 1
            if a["cbet"]:
                counts["cbet"][0] += 1

        if a["faced_flop_bet"]:
            counts["fold_to_cbet"][1] += 1
            if a["folded_to_flop_bet"]:
                counts["fold_to_cbet"][0] += 1

    return counts, pos, total, dealt


def write(session_dir, hero_name=phh_replay.DEFAULT_HERO):
    session_dir = session_dir.rstrip("/")
    date = os.path.basename(session_dir).replace("session_", "")
    counts, pos, total, dealt = collect(session_dir, hero_name)
    path = os.path.join(session_dir, "stats.toml")
    lines = [
        f'session = "{date}"',
        f'source = "{session_dir}"',
        f"hands_total = {total}",
        f"hands_dealt = {dealt}",
        "",
    ]
    for m in METRICS:
        k, n = counts[m]
        lines += [f"[metric.{m}]", f"k = {k}", f"n = {n}", ""]
    for p in sorted(pos):
        vk, vn = pos[p]["vpip"]
        rk, rn = pos[p]["pfr"]
        lines += [
            "[[position]]",
            f"pos = {p}",
            f'label = "{phh_replay.label(p)}"',
            f"vpip_k = {vk}",
            f"vpip_n = {vn}",
            f"pfr_k = {rk}",
            f"pfr_n = {rn}",
            "",
        ]
    open(path, "w").write("\n".join(lines))
    return path, counts, total, dealt


def load_all():
    import tomllib
    return [tomllib.load(open(p, "rb")) for p in sorted(glob.glob("sessions/*/stats.toml"))]


def report(rows, title):
    print(title)
    print(f"{'metric':<14}{'k/n':>10}{'rate':>8}   95% CI")
    for m in METRICS:
        k = sum(r["metric"][m]["k"] for r in rows)
        n = sum(r["metric"][m]["n"] for r in rows)
        lo, hi = wilson(k, n)
        rate = f"{100*k/n:.1f}%" if n else "—"
        print(f"{m:<14}{f'{k}/{n}':>10}{rate:>8}   [{100*lo:.0f}, {100*hi:.0f}]")
    print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session")
    ap.add_argument("--hero", default=phh_replay.DEFAULT_HERO,
                    help="hero's PokerNow handle or local part (default: %(default)s)")
    ap.add_argument("--total", action="store_true")
    ap.add_argument("--compare", nargs=2)
    a = ap.parse_args()

    if a.total:
        report(load_all(), "ALL SESSIONS")
        return
    if a.compare:
        import tomllib
        rows = []
        for s in a.compare:
            p = f"sessions/{s}/stats.toml"
            if not os.path.exists(p):
                raise SystemExit(f"missing {p} — run without flags first")
            rows.append(tomllib.load(open(p, "rb")))
        for r in rows:
            report([r], r["session"])
        return

    dirs = [a.session] if a.session else sorted(glob.glob("sessions/session_*"))
    for d in dirs:
        path, counts, total, dealt = write(d, a.hero)
        print(f"{path}: {total} hands, {dealt} dealt in")
        for m in METRICS:
            k, n = counts[m]
            lo, hi = wilson(k, n)
            print(f"  {m:<14}{k:>4}/{n:<5}{100*k/n if n else 0:>6.1f}%  [{100*lo:.0f}, {100*hi:.0f}]")


if __name__ == "__main__":
    main()
