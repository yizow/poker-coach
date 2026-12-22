#!/usr/bin/env python3
"""Replay a PHH hand once, into a trace. Every consumer derives from it.

`trace()` is the only place that parses PHH actions and maintains pot, stacks,
street contributions and the current bet. `analyse()` and the packet renderer
are views over its output, so the arithmetic exists once.

Position convention: distance behind the big blind in preflop action order.
Only BB/SB/BTN/CO are invariant to table size; beyond that the same distance is
a different actual seat at a different table size, so no fixed name is honest.
"""
import re
import tomllib

LABELS = {0: "BB", 1: "SB", 2: "BTN", 3: "CO"}
ACTION_RE = re.compile(r"p(\d+) (f|cc|cbr)(?:\s+(\d+))?$")
DEAL_HOLE_RE = re.compile(r"d dh p(\d+) (\S+)$")
DEAL_BOARD_RE = re.compile(r"d db (\S+)$")

# PokerNow player handles carry a room suffix ("eja @ rFpWZWaS7u"); the local
# part is the player. Callers name the hero explicitly; comparison is
# case-insensitive because the same player registers as "Eja" in some exports
# and "eja" in others.
DEFAULT_HERO = "eja"


def player_name(handle):
    return handle.split(" @")[0].strip()


def find_hero(players, hero_name):
    want = player_name(hero_name).lower()
    return next(
        (i for i, p in enumerate(players) if player_name(p).lower() == want),
        None,
    )


def label(pos):
    return LABELS.get(pos, f"{pos} back")


def load(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def split_cards(s):
    return [s[i:i + 2] for i in range(0, len(s), 2)]


def find_bb(blinds):
    """Index of the big blind poster.

    Normal hands are ordered [SB, BB, ...]; a walker hand posts only the big
    blind, at index 0.
    """
    if len(blinds) > 1 and blinds[1] > 0:
        return 1
    if blinds and blinds[0] > 0:
        return 0
    return None


def position(i, bb, n):
    return (bb - i) % n if bb is not None else None


def trace(path, hero_name=DEFAULT_HERO):
    """Return the full replay: meta plus a list of events.

    Each event carries the state *before* the action is applied.
    """
    h = load(path)
    players = h.get("players", [])
    n = len(players)
    blinds = list(h.get("blinds_or_straddles") or [0] * n)
    antes = list(h.get("antes") or [0] * n)
    if len(antes) < n:
        antes = (antes + [0] * n)[:n]
    starting = list(h.get("starting_stacks", [0] * n))
    bb = find_bb(blinds)
    hero = find_hero(players, hero_name)

    total = [0] * n
    street = [0] * n
    live = [True] * n
    hole = ["????"] * n
    board = []
    street_name = "preflop"
    pot = 0
    raises = 0
    last_raiser = None

    for i in range(n):
        pot += antes[i] + blinds[i]
        total[i] += antes[i] + blinds[i]
        street[i] += blinds[i]
    cur_bet = max(street) if street else 0

    events = []
    for a in h.get("actions", []):
        m = DEAL_HOLE_RE.match(a)
        if m:
            i = int(m.group(1)) - 1
            hole[i] = m.group(2)
            events.append({"type": "deal", "idx": i, "cards": m.group(2)})
            continue

        m = DEAL_BOARD_RE.match(a)
        if m:
            board.extend(split_cards(m.group(1)))
            street = [0] * n
            cur_bet = 0
            street_name = {3: "flop", 4: "turn", 5: "river"}.get(len(board), street_name)
            events.append({
                "type": "board",
                "street": street_name,
                "board": list(board),
                "preflop_aggressor": last_raiser,
            })
            continue

        m = ACTION_RE.match(a)
        if not m:
            continue
        i = int(m.group(1)) - 1
        kind = m.group(2)
        amt = int(m.group(3)) if m.group(3) else None
        to_call = max(0, cur_bet - street[i])

        events.append({
            "type": "action",
            "idx": i,
            "kind": kind,
            "amount": amt,
            "street": street_name,
            "board": list(board),
            "pot_before": pot,
            "to_call": to_call,
            "stack_behind": starting[i] - total[i],
            "live": list(live),
            "hole": list(hole),
            "raises_before": raises,
            "cur_bet": cur_bet,
            "stacks_behind": [starting[j] - total[j] for j in range(n)],
        })

        if kind == "f":
            live[i] = False
        elif kind == "cc":
            total[i] += to_call
            street[i] += to_call
            pot += to_call
        elif kind == "cbr":
            target = amt if amt is not None else cur_bet
            pay = target - street[i]
            total[i] += pay
            street[i] = target
            pot += pay
            cur_bet = max(cur_bet, target)
            raises += 1
            last_raiser = i

    return {
        "file": path,
        "hand": h.get("hand"),
        "players": players,
        "n": n,
        "hero": hero,
        "bb_blind": bb,
        "hero_pos": position(hero, bb, n) if hero is not None else None,
        "events": events,
        "pot": pot,
        "starting": starting,
        "total": total,
        "hole": hole,
        "finished": h.get("finishing_stacks"),
    }


def analyse(tr):
    """Per-hand facts, derived from a trace."""
    hero = tr["hero"]
    out = {
        "file": tr["file"],
        "hand": tr["hand"],
        "n": tr["n"],
        "hero": hero,
        "hero_pos": tr["hero_pos"],
        "hole": tr["hole"][hero] if hero is not None else None,
        "hero_preflop": None,
        "hero_vpip": False,
        "hero_raised_preflop": False,
        "raises_before_hero": 0,
        "hero_preflop_aggressor": False,
        "cbet_opportunity": False,
        "cbet": False,
        "faced_flop_bet": False,
        "folded_to_flop_bet": False,
        "saw_flop": False,
        "reached_river": False,
    }
    if hero is None:
        return out

    seen_preflop = False
    hero_acted_flop = False

    for e in tr["events"]:
        if e["type"] == "board":
            if e["street"] == "flop":
                out["saw_flop"] = True
                out["hero_preflop_aggressor"] = (e["preflop_aggressor"] == hero)
            elif e["street"] == "river":
                out["reached_river"] = True
            continue

        if e["type"] != "action":
            continue
        i, kind = e["idx"], e["kind"]

        if e["street"] == "preflop" and i == hero:
            if not seen_preflop:
                seen_preflop = True
                out["raises_before_hero"] = e["raises_before"]
                out["hero_preflop"] = (
                    "check" if kind == "cc" and e["to_call"] == 0 else
                    "call" if kind == "cc" else
                    "raise" if kind == "cbr" else "fold"
                )
            if kind == "cbr" or (kind == "cc" and e["to_call"] > 0):
                out["hero_vpip"] = True
            if kind == "cbr":
                out["hero_raised_preflop"] = True

        if e["street"] == "flop" and out["saw_flop"]:
            if i == hero:
                if not hero_acted_flop:
                    hero_acted_flop = True
                    if kind == "cbr":
                        out["cbet"] = True
                    if out["hero_preflop_aggressor"] and e["to_call"] == 0:
                        out["cbet_opportunity"] = True
                if kind == "f" and out["faced_flop_bet"]:
                    out["folded_to_flop_bet"] = True
            elif not hero_acted_flop and kind == "cbr" and e["live"][hero]:
                out["faced_flop_bet"] = True

    return out


def analyse_path(path, hero_name=DEFAULT_HERO):
    return analyse(trace(path, hero_name))
