#!/usr/bin/env python3
"""Render PHH hands into result-blind review packets.

This file is THE BLINDING FILTER. PHH is complete - it carries every revealed card
and finishing stacks - and this is the only place that removes them. A packet
contains the hero's cards, the board, and the action; nothing else.

Usage:
  .venv/bin/python -I tools/render_packet.py --phh sessions/session_2026-12-11/phh/hand_0002.phh
  .venv/bin/python -I tools/render_packet.py --session sessions/session_2026-12-11

Numbers are raw (pot, to call, stack). Pot odds are NOT precomputed; the reviewer
does the arithmetic.
"""
import argparse
import glob
import json
import os
import sys

from treys import Card, Evaluator

sys.path.insert(0, os.path.dirname(__file__))
import phh_replay  # noqa: E402

EV = Evaluator()


def made_hand(board, hero):
    if len(board) < 3 or len(hero) != 2 or any("?" in c for c in hero):
        return None
    try:
        b = [Card.new(c) for c in board]
        hh = [Card.new(c) for c in hero]
        r = EV.evaluate(b, hh)
        return EV.class_to_string(EV.get_rank_class(r))
    except Exception:
        return None


def build(path, hero_name=phh_replay.DEFAULT_HERO):
    """Decisions for the hero, derived from the single replay trace."""
    tr = phh_replay.trace(path, hero_name)
    hero = tr["hero"]
    if hero is None:
        raise SystemExit("no hero in this hand")
    players = [p.split(" @")[0] for p in tr["players"]]
    h = phh_replay.load(path)
    blinds = list(h.get("blinds_or_straddles") or [])
    bb_idx = phh_replay.find_bb(blinds)
    bb_size = (blinds[bb_idx] if bb_idx is not None else 0) or 1

    def b(x):
        return f"{x / bb_size:g}"

    decisions = []
    log = []

    for e in tr["events"]:
        if e["type"] == "deal":
            who = "HERO" if e["idx"] == hero else players[e["idx"]]
            log.append(f"deal to {who}")
            continue

        if e["type"] == "board":
            log.append(f"--- {e['street']}: {' '.join(e['board'])} ---")
            continue

        i = e["idx"]
        kind = e["kind"]
        to_call = e["to_call"]
        name = players[i]

        if i == hero:
            hole = phh_replay.split_cards(e["hole"][hero])
            eff = [s for j, s in enumerate(e["stacks_behind"]) if e["live"][j] and s > 0]
            decisions.append({
                "street": e["street"],
                "board": e["board"],
                "hole": hole,                      # hero only - the blinding filter
                "pot_before": e["pot_before"],
                "to_call": to_call,
                "stack_behind": e["stack_behind"],
                "effective_spr": (min(eff) / e["pot_before"]) if eff and e["pot_before"] else None,
                "live_opponents": sum(1 for j in range(tr["n"]) if j != i and e["live"][j]),
                "raises_so_far": e["cur_bet"],
                "action": (
                    "fold" if kind == "f" else
                    ("check" if to_call == 0 else f"call {b(to_call)}") if kind == "cc" else
                    f"raise to {b(e['amount'])}"
                ),
                "hand": made_hand(e["board"], hole),
                "log": list(log),
            })

        if kind == "f":
            log.append(f"{name} folds")
        elif kind == "cc":
            log.append(f"{name} " + ("checks" if to_call == 0 else f"calls {b(to_call)}"))
        elif kind == "cbr":
            verb = "bets" if e["cur_bet"] == 0 else "raises to"
            log.append(f"{name} {verb} {b(e['amount'])}")

    return {"decisions": decisions, "players": players, "hero": hero,
            "final_pot": tr["pot"], "starting": tr["starting"]}


def verified_map(report_path):
    if not os.path.exists(report_path):
        return {}
    try:
        r = json.load(open(report_path))
    except Exception:
        return {}
    return {(h.get("session"), h["hand_no"]): h.get("pokerkit_verified", True)
            for h in r.get("hands", [])}


def render(path, vmap, built=None, hero_name=phh_replay.DEFAULT_HERO):
    h = phh_replay.load(path)
    hand_no = h.get("hand")
    r = built if built is not None else build(path, hero_name)
    # The big blind, not the largest forced post: a straddle is always larger
    # than the blind it straddles, and it is not the unit.
    blinds = list(h.get("blinds_or_straddles") or [])
    bb_idx = phh_replay.find_bb(blinds)
    bb_size = (blinds[bb_idx] if bb_idx is not None else 0) or 1

    def bb(x):
        return f"{x / bb_size:g}"

    out = []
    w = out.append
    w(f"# hand_{hand_no:04d} — review packet")
    w("")
    w("**Result-blind.** Only the hero's cards are shown; every other player is `????`. "
      "No winner, no pot result, no showdown. All amounts in bb.")
    w("")
    if vmap.get((os.path.basename(os.path.dirname(os.path.dirname(path))), hand_no)) is False:
        w("**Provenance: NOT PokerKit-verified.** This hand contains an action PokerKit "
          "rejects. The actions are exactly as logged. Treat findings with extra caution.")
        w("")
    w("## Table")
    w("")
    w("| seat | player | starting stack | position note |")
    w("|---|---|---|---|")
    seats = h.get("seats", ["?"] * len(r["players"]))
    for i, p in enumerate(r["players"]):
        tag = "small blind" if i == 0 else ("big blind" if i == 1 else "")
        if i == r["hero"]:
            tag += (" · " if tag else "") + "**HERO**"
        w(f"| {seats[i]} | {p} | {bb(r['starting'][i])} | {tag} |")
    w("")
    antes = list(h.get("antes") or [])
    w(f"Blinds (bb): {[round(b / bb_size, 2) for b in blinds]}. "
      f"Antes (bb): {[round(a / bb_size, 2) for a in antes]}. "
      f"1 bb = {bb_size} chips.")
    w("")

    for k, d in enumerate(r["decisions"], 1):
        w(f"## Decision {k} — {d['street']}")
        w("")
        w(f"- **Hero:** {' '.join(d['hole'])}" + (f" — {d['hand']}" if d["hand"] else " — no made hand"))
        w(f"- **Board:** {' '.join(d['board']) if d['board'] else '(none)'}")
        w(f"- **Pot before action:** {bb(d['pot_before'])} bb")
        w(f"- **To call:** {bb(d['to_call'])} bb")
        w(f"- **Stack behind:** {bb(d['stack_behind'])} bb")
        w(f"- **Effective SPR:** {d['effective_spr']:.2f}" if d["effective_spr"] is not None
          else "- **Effective SPR:** n/a")
        w(f"- **Live opponents:** {d['live_opponents']}")
        w(f"- **Current bet level this street:** {bb(d['raises_so_far'])} bb")
        w(f"- **Hero's chosen action:** {d['action']}")
        w("")
        w("<details><summary>Action so far</summary>")
        w("")
        for line in d["log"]:
            w(f"- {line}")
        w("")
        w("</details>")
        w("")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phh", help="one PHH file, rendered to stdout")
    ap.add_argument("--session", help="session directory, e.g. sessions/session_2026-12-11")
    ap.add_argument("--hero", default=phh_replay.DEFAULT_HERO,
                    help="hero's PokerNow handle or local part (default: %(default)s)")
    a = ap.parse_args()

    if a.phh:
        session = os.path.dirname(os.path.dirname(os.path.abspath(a.phh)))
        sys.stdout.write(render(a.phh, verified_map(os.path.join(session, "conversion_report.json")),
                                hero_name=a.hero))
        return

    if not a.session:
        raise SystemExit("pass --phh FILE or --session DIR")

    session = os.path.abspath(a.session)
    files = sorted(glob.glob(os.path.join(session, "phh", "*.phh")))
    if not files:
        raise SystemExit(f"no PHH files under {os.path.join(session, 'phh')}")

    vmap = verified_map(os.path.join(session, "conversion_report.json"))
    outdir = os.path.join(session, "packets")
    os.makedirs(outdir, exist_ok=True)
    for stale in glob.glob(os.path.join(outdir, "*.md")):
        os.unlink(stale)

    total, skipped = 0, []
    for f in files:
        name = os.path.basename(f).replace(".phh", ".md")
        try:
            built = build(f, a.hero)
            if not built["decisions"]:
                raise SystemExit("no hero decisions after the blinds")
            txt = render(f, vmap, built)
        except (Exception, SystemExit) as e:
            skipped.append((name, str(e)))
            continue
        with open(os.path.join(outdir, name), "w") as fh:
            fh.write(txt)
        total += 1
    print(f"rendered {total} packets into {outdir}")
    for nm, why in skipped:
        print(f"  skipped {nm}: {why}")


if __name__ == "__main__":
    main()
