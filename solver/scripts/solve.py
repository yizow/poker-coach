#!/usr/bin/env python3
"""Run a postflop solve with TexasSolver and emit a normalized JSON contract.

Usage:
    python3 solver/scripts/solve.py solver/configs/<spot>.json
    python3 solver/scripts/solve.py <spot>.json --dry-run
    python3 solver/scripts/solve.py <spot>.json --timeout 900 --keep-raw

The config is a JSON object; see solver/configs/*.json and solver/README.md.
The solver itself is TexasSolver v0.2.0 (console build), patched to dump
per-action EVs.  It is HEADS-UP and CPU-only; the output records that caveat.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SCHEMA_VERSION = "1.0"
RANKS = "23456789TJQKA"
SUITS = "cdhs"

SOLVER_ROOT = Path(__file__).resolve().parent.parent      # .../solver
PROJECT_ROOT = SOLVER_ROOT.parent                          # .../poker

# The solver toolchain lives outside this repository: it is a vendored
# third-party build (85M of lookup tables plus a 146M source tree) that dwarfs
# the coaching system. One env var relocates it.
SOLVER_HOME = Path(os.environ.get("POKER_SOLVER_HOME", Path.home() / "poker-solver"))


# --------------------------------------------------------------------------- #
# Config / paths
# --------------------------------------------------------------------------- #
def die(msg: str, code: int = 2) -> "NoReturn":
    print(f"error: {msg}", file=sys.stderr)
    raise SystemExit(code)


def load_config(path: Path) -> dict:
    try:
        cfg = json.loads(path.read_text())
    except FileNotFoundError:
        die(f"config not found: {path}")
    except json.JSONDecodeError as e:
        die(f"invalid JSON in {path}: {e}")
    for key in ("name", "spot", "ranges", "tree"):
        if key not in cfg:
            die(f"config {path} missing required key '{key}'")
    return cfg


def resolve_path(spec: str, config_path: Path) -> Path:
    p = Path(os.path.expanduser(spec))
    if p.is_absolute():
        return p
    candidates = [config_path.parent / p, SOLVER_ROOT / p, PROJECT_ROOT / p]
    for c in candidates:
        if c.exists():
            return c.resolve()
    return (PROJECT_ROOT / p).resolve()


def read_range_file(spec: str, config_path: Path) -> str:
    path = resolve_path(spec, config_path)
    if not path.exists():
        die(f"range file not found: {path}")
    out = []
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out.append(line)
    if not out:
        die(f"range file is empty: {path}")
    return ",".join(out)


# --------------------------------------------------------------------------- #
# Range handling (weights + combo counts)
# --------------------------------------------------------------------------- #
def board_cards(board: str) -> list[str]:
    cards = [c.strip() for c in board.split(",") if c.strip()]
    for c in cards:
        if len(c) != 2 or c[1].lower() not in SUITS or c[0].upper() not in RANKS:
            die(f"bad board card '{c}' (expected e.g. Kd,Qc,6h)")
    return [c[0].upper() + c[1].lower() for c in cards]


def _card(rank: str, suit: str) -> str:
    return rank.upper() + suit.lower()


def expand_hand(token: str, blocked: set[str]) -> list[tuple[tuple[str, str], ...]]:
    """Return specific combos for one range token, as tuples of two card strings."""
    token = token.strip()
    if not token:
        return []
    # Specific combo, e.g. KcQs
    if len(token) == 4 and token[1].lower() in SUITS and token[3].lower() in SUITS:
        c1 = _card(token[0], token[1])
        c2 = _card(token[2], token[3])
        if c1 == c2 or c1 in blocked or c2 in blocked:
            return []
        return [(c1, c2)]

    if len(token) < 2:
        die(f"bad range token '{token}'")
    r1, r2 = token[0].upper(), token[1].upper()
    if r1 not in RANKS or r2 not in RANKS:
        die(f"bad range token '{token}'")

    # Pair
    if r1 == r2:
        live = [s for s in SUITS if _card(r1, s) not in blocked]
        out = []
        for i in range(len(live)):
            for j in range(i + 1, len(live)):
                out.append((_card(r1, live[i]), _card(r1, live[j])))
        return out

    # Ensure high card first for consistency
    if RANKS.index(r2) > RANKS.index(r1):
        r1, r2 = r2, r1

    suffix = token[2:].lower() if len(token) > 2 else ""
    suited = suffix == "s"
    offsuit = suffix == "o"
    if suffix and not (suited or offsuit):
        die(f"bad range token '{token}' (suffix must be s or o)")

    out = []
    if suited or not suffix:
        for s in SUITS:
            c1, c2 = _card(r1, s), _card(r2, s)
            if c1 not in blocked and c2 not in blocked:
                out.append((c1, c2))
    if offsuit or not suffix:
        for s1 in SUITS:
            for s2 in SUITS:
                if s1 == s2:
                    continue
                c1, c2 = _card(r1, s1), _card(r2, s2)
                if c1 not in blocked and c2 not in blocked:
                    out.append((c1, c2))
    return out


def parse_range(range_str: str, board: str) -> dict[frozenset, float]:
    """Map frozenset({card1, card2}) -> weight for every combo in the range."""
    blocked = set(board_cards(board))
    weights: dict[frozenset, float] = {}
    for raw in range_str.split(","):
        raw = raw.strip()
        if not raw:
            continue
        hand, sep, w = raw.partition(":")
        weight = float(w) if sep else 1.0
        if weight <= 0:
            continue
        for combo in expand_hand(hand, blocked):
            key = frozenset(combo)
            weights[key] = max(weights.get(key, 0.0), weight)
    if not weights:
        die("range has no combos after removing board blockers")
    return weights


# --------------------------------------------------------------------------- #
# Render TexasSolver input
# --------------------------------------------------------------------------- #
def render_input(cfg: dict, config_path: Path, raw_json_path: Path) -> tuple[str, str, str]:
    spot = cfg["spot"]
    board = spot["board"]
    board_cards(board)  # validate

    pot = float(spot["pot_bb"])
    eff = float(spot["effective_stack_bb"])
    stack_param = eff - pot / 2.0
    if stack_param <= 0:
        die(f"effective_stack_bb ({eff}) must exceed pot_bb/2 ({pot/2})")

    range_ip = read_range_file(cfg["ranges"]["ip"], config_path)
    range_oop = read_range_file(cfg["ranges"]["oop"], config_path)

    btype = cfg["tree"].get("bet_sizes", {})
    lines = [
        f"set_pot {pot:g}",
        f"set_effective_stack {stack_param:g}",
        f"set_board {board}",
        f"set_range_ip {range_ip}",
        f"set_range_oop {range_oop}",
    ]
    for player in ("oop", "ip"):
        for street in ("flop", "turn", "river"):
            spec = btype.get(player, {}).get(street, {})
            for kind in ("bet", "raise", "donk"):
                sizes = spec.get(kind)
                if sizes:
                    vals = ",".join(f"{float(x):g}" for x in sizes)
                    lines.append(f"set_bet_sizes {player},{street},{kind},{vals}")
            if spec.get("allin", False):
                lines.append(f"set_bet_sizes {player},{street},allin")

    lines.append(f"set_allin_threshold {float(cfg['tree'].get('allin_threshold', 0.67)):g}")
    lines.append("build_tree")

    sv = cfg.get("solver", {})
    lines += [
        f"set_thread_num {int(sv.get('threads', 16))}",
        f"set_accuracy {float(sv.get('accuracy', 1.0)):g}",
        f"set_max_iteration {int(sv.get('max_iteration', 100))}",
        f"set_print_interval {int(sv.get('print_interval', 20))}",
        f"set_use_isomorphism {int(sv.get('use_isomorphism', 1))}",
        "start_solve",
        f"set_dump_rounds {int(sv.get('dump_rounds', 2))}",
        f"dump_result {raw_json_path}",
    ]
    return "\n".join(lines) + "\n", range_ip, range_oop


# --------------------------------------------------------------------------- #
# Node navigation / extraction
# --------------------------------------------------------------------------- #
def find_action(node: dict, token: str) -> str:
    actions = node.get("actions", [])
    exact = [a for a in actions if a == token]
    if len(exact) == 1:
        return exact[0]
    pref = [a for a in actions if a.upper().startswith(token.upper())]
    if len(pref) == 1:
        return pref[0]
    die(f"action '{token}' ambiguous or absent at node; available: {actions}")


def _apply_action(commits: dict[int, float], player: int, action: str) -> None:
    """Update each player's total postflop commitment for one action."""
    parts = action.split()
    kind = parts[0].upper()
    amount = None
    if len(parts) > 1:
        try:
            amount = float(parts[1])
        except ValueError:
            amount = None
    if kind in ("BET", "ALLIN") and amount is not None:
        commits[player] += amount                      # bet is an increment
    elif kind == "RAISE" and amount is not None:
        commits[player] = amount                       # raise amount is the new total
    elif kind == "CALL":
        commits[player] = commits[1 - player]


def navigate(root: dict, path: list[str], pot: float) -> tuple[dict, dict[int, float]]:
    node = root
    commits = {0: pot / 2.0, 1: pot / 2.0}
    for token in path:
        if "childrens" not in node:
            die(f"cannot descend through '{token}': node has no children")
        player = int(node.get("player", 0))
        action = find_action(node, token)
        _apply_action(commits, player, action)
        node = node["childrens"][action]
    return node, commits


def combo_key_from_dump(key: str) -> frozenset:
    if len(key) != 4:
        return frozenset({key})
    return frozenset({key[0:2], key[2:4]})


def action_info(action: str, pot: float) -> dict:
    parts = action.split()
    kind = parts[0].upper()
    info = {"action": kind, "raw": action}
    if len(parts) > 1:
        try:
            amt = float(parts[1])
            info["amount_bb"] = round(amt, 2)
            info["size_pct_pot"] = round(100.0 * amt / pot, 1) if pot else None
        except ValueError:
            info["amount_text"] = parts[1]
    return info


def hero_rows(node: dict, hero_hand: str, board: str, weights: dict[frozenset, float],
              ev_offset_bb: float = 0.0) -> dict:
    strat = node.get("strategy")
    if not strat or "strategy" not in strat:
        die("node has no strategy dump (increase dump_rounds?)")
    table = strat["strategy"]
    actions = strat["actions"]
    ev_table = (node.get("evs") or {}).get("evs")

    blocked = set(board_cards(board))
    exact = len(hero_hand) == 4 and hero_hand[1].lower() in SUITS
    matches: list[tuple[str, float]] = []   # (dump key, weight)
    if exact:
        target = frozenset({_card(hero_hand[0], hero_hand[1]),
                            _card(hero_hand[2], hero_hand[3])})
        for k in table:
            if combo_key_from_dump(k) == target:
                matches.append((k, 1.0))
        if not matches:
            die(f"hero hand {hero_hand} is not in the IP range at this node")
    else:
        for combo in expand_hand(hero_hand, blocked):
            target = frozenset(combo)
            for k in table:
                if combo_key_from_dump(k) == target:
                    matches.append((k, 1.0))
                    break
        if not matches:
            die(f"hero hand class {hero_hand} has no combos in the IP range")

    n = len(matches)
    freqs = [0.0] * len(actions)
    evs = [0.0] * len(actions)
    ev_valid = [True] * len(actions)
    for k, _ in matches:
        row = table[k]
        for i in range(len(actions)):
            freqs[i] += float(row[i]) / n
            if ev_table and k in ev_table:
                evs[i] += float(ev_table[k][i]) / n
            else:
                ev_valid[i] = False

    strategy_ev = 0.0
    for i in range(len(actions)):
        strategy_ev += freqs[i] * evs[i]

    def node_ev(i: int):
        if not ev_valid[i]:
            return None
        return round(evs[i] + ev_offset_bb, 3)

    return {
        "hand": hero_hand,
        "matched_combos": [k for k, _ in matches],
        "ev_basis": "big blinds, measured at this decision node (pot is winnable); "
                    f"solver net EV + {ev_offset_bb:.2f}bb committed",
        "actions": [
            {**action_info(actions[i], float(node.get("pot", 0) or 0)),
             "frequency": round(freqs[i], 4),
             "ev_bb": node_ev(i),
             "net_ev_bb": round(evs[i], 3) if ev_valid[i] else None}
            for i in range(len(actions))
        ],
        "strategy_ev_bb": round(strategy_ev + ev_offset_bb, 3) if all(ev_valid) else None,
    }


def range_ev(node: dict, weights: dict[frozenset, float], ev_offset_bb: float = 0.0) -> dict:
    strat = node.get("strategy", {})
    table = strat.get("strategy", {})
    ev_table = (node.get("evs") or {}).get("evs", {})
    if not ev_table:
        return {"ev_bb": None, "method": "unavailable (no EV table)"}
    num = den = 0.0
    used = 0
    for key, row in table.items():
        w = weights.get(combo_key_from_dump(key))
        if w is None or key not in ev_table:
            continue
        combo_ev = sum(float(row[i]) * float(ev_table[key][i]) for i in range(len(row)))
        num += w * (combo_ev + ev_offset_bb)
        den += w
        used += 1
    return {
        "ev_bb": round(num / den, 3) if den else None,
        "combos_used": used,
        "method": "strategy EV averaged over the hero range at this node; weighted by range weight x combo count (card-removal aware), measured at the decision node",
    }


# --------------------------------------------------------------------------- #
# Readout
# --------------------------------------------------------------------------- #
def pretty_cards(board: str) -> str:
    sym = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}
    return " ".join(c[0].upper() + sym[c[1].lower()] for c in board.split(","))


def pretty_hand(hand: str) -> str:
    if len(hand) == 4:
        sym = {"c": "♣", "d": "♦", "h": "♥", "s": "♠"}
        return hand[0].upper() + sym[hand[1].lower()] + hand[2].upper() + sym[hand[3].lower()]
    return hand


def make_readout(cfg: dict, hero: dict, rng: dict, meta: dict) -> str:
    spot = cfg["spot"]
    pos = spot.get("positions", {})
    hero_pos = spot.get("hero", {}).get("position", "IP")
    who = pos.get(hero_pos, hero_pos)
    board = pretty_cards(spot["board"])
    hand = pretty_hand(spot["hero"]["hand"])

    parts = [f"On {board}, {who} ({hero_pos}) with {hand}"]
    path = spot.get("hero", {}).get("node_path", [])
    if path:
        parts.append(" after " + " / ".join(path))
    parts.append(": ")

    bits = []
    for a in hero["actions"]:
        label = a["action"]
        if "size_pct_pot" in a and a["size_pct_pot"] is not None:
            label += f" {a['amount_bb']:.2f}bb ({a['size_pct_pot']:.0f}% pot)"
        ev = f", EV {a['ev_bb']:.2f}bb" if a.get("ev_bb") is not None else ""
        bits.append(f"{label} {a['frequency']*100:.0f}%{ev}")
    parts.append("; ".join(bits) + ".")

    if hero.get("strategy_ev_bb") is not None:
        parts.append(f" Strategy EV for this hand: {hero['strategy_ev_bb']:.2f}bb.")
    if rng.get("ev_bb") is not None:
        parts.append(f" Whole-range EV at this node: {rng['ev_bb']:.2f}bb.")

    ex = meta.get("exploitability_pct")
    if ex is not None:
        parts.append(f" Solve quality: {ex:.2f}% exploitability after {meta.get('iterations_run')} iterations"
                     f" ({meta.get('solve_seconds', 0):.0f}s).")

    parts.append(" HEADS-UP solve only: TexasSolver is not multiway, so treat these "
                 "bet/bluff frequencies as an upper bound in 3-way+ pots. "
                 "Preflop ranges and the bet-size tree are inputs; wrong ranges = wrong output.")
    return "".join(parts)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description="Run a TexasSolver postflop solve and normalize the output.")
    ap.add_argument("config", help="path to spot config (JSON)")
    ap.add_argument("--out", help="normalized output path (default: solver/out/<name>.json)")
    ap.add_argument("--binary", default=os.environ.get("TEXASSOLVER_BIN",
                    str(SOLVER_HOME / "console_solver")))
    ap.add_argument("--resource-dir", default=os.environ.get("TEXASSOLVER_RESOURCES",
                    str(SOLVER_HOME / "resources")))
    ap.add_argument("--timeout", type=int, default=1800, help="seconds before killing the solve")
    ap.add_argument("--dry-run", action="store_true", help="print the solver input and exit")
    ap.add_argument("--keep-raw", action="store_true", help="keep the raw tree JSON")
    args = ap.parse_args()

    config_path = Path(args.config).resolve()
    cfg = load_config(config_path)
    name = cfg["name"]

    binary = Path(args.binary)
    resources = Path(args.resource_dir)
    if not args.dry_run:
        if not binary.exists():
            die(f"solver binary not found: {binary}\nRun: bash solver/scripts/install.sh")
        if not (resources / "compairer" / "card5_dic_sorted.txt").exists():
            die(f"solver resources missing under {resources}\nRun: bash solver/scripts/install.sh")

    work = SOLVER_ROOT / "work" / name
    work.mkdir(parents=True, exist_ok=True)
    raw_path = work / "raw_tree.json"
    inp_path = work / "input.txt"
    log_path = work / "solve.log"

    input_text, ip_range, oop_range = render_input(cfg, config_path, Path("raw_tree.json"))
    inp_path.write_text(input_text)

    if args.dry_run:
        print(input_text)
        return 0

    if raw_path.exists():
        raw_path.unlink()

    t0 = time.time()
    with log_path.open("w") as log:
        proc = subprocess.Popen(
            [str(binary), "--input_file", str(inp_path),
             "--resource_dir", str(resources), "--mode", "holdem"],
            cwd=str(work), stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            rc = proc.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            die(f"solve timed out after {args.timeout}s; see {log_path}")
    elapsed = time.time() - t0
    if rc != 0:
        tail = "\n".join(log_path.read_text(errors="replace").splitlines()[-25:])
        die(f"solver exited {rc}; tail of {log_path}:\n{tail}")
    if not raw_path.exists():
        die(f"solver produced no {raw_path}; see {log_path}")

    raw = json.loads(raw_path.read_text())

    hero_spec = cfg["spot"].get("hero", {})
    hero_pos = hero_spec.get("position", "IP")
    if hero_pos.upper() not in ("IP", "OOP"):
        die("spot.hero.position must be 'IP' or 'OOP'")
    path = hero_spec.get("node_path", [] if hero_pos.upper() == "OOP" else ["CHECK"])
    node, commits = navigate(raw, path, float(cfg["spot"]["pot_bb"]))
    node["pot"] = float(cfg["spot"]["pot_bb"])
    hero_player = 0 if hero_pos.upper() == "IP" else 1
    ev_offset = commits[hero_player]

    # Weight tables for the hero-side range.
    board = cfg["spot"]["board"]
    if hero_pos.upper() == "IP":
        hero_weights = parse_range(ip_range, board)
        opp_weights = parse_range(oop_range, board)
    else:
        hero_weights = parse_range(oop_range, board)
        opp_weights = parse_range(ip_range, board)

    hero = hero_rows(node, hero_spec.get("hand", ""), board, hero_weights, ev_offset)
    rng = range_ev(node, hero_weights, ev_offset)

    log_text = log_path.read_text(errors="replace")
    exploit = None
    for m in re.finditer(r"Total exploitability\s+([0-9.]+)", log_text):
        exploit = float(m.group(1))
    iters = 0
    for m in re.finditer(r"Iter:\s*(\d+)", log_text):
        iters = max(iters, int(m.group(1)))

    meta = {
        "solver": "TexasSolver v0.2.0 console (patched: per-action EV dump)",
        "device": "CPU (OpenMP)",
        "threads": int(cfg.get("solver", {}).get("threads", 16)),
        "iterations_run": iters,
        "exploitability_pct": exploit,
        "solve_seconds": round(elapsed, 1),
        "raw_tree": raw_path.relative_to(SOLVER_ROOT.parent).as_posix(),
    }

    mw = cfg.get("multiway_proxy", {})
    multiway = {
        "is_hu_solve": True,
        "proxy_enabled": bool(mw.get("enabled", False)),
        "villains": 1,
        "warning": mw.get("note") or (
            "This is a heads-up solve. In a 3-way+ pot, bluff and thin-value "
            "frequencies are too high; tighten calls and reduce sizing/aggression."),
    }

    out = {
        "schema_version": SCHEMA_VERSION,
        "spot": cfg["spot"],
        "solver": meta,
        "node": {
            "path": path,
            "position": hero_pos.upper(),
            "actions": node["strategy"]["actions"],
        },
        "hero": hero,
        "range": rng,
        "multiway": multiway,
        "caveats": [
            "Heads-up only: TexasSolver cannot solve multiway pots.",
            "Bet-size tree is fixed before solving; sizes not in the tree are not evaluated.",
            "Preflop ranges are inputs. Replace solver/ranges/*.txt with your charts; wrong ranges = wrong output.",
            f"Opponent range used: {cfg['ranges']['oop' if hero_pos.upper() == 'IP' else 'ip']}",
            "Pot includes dead ante/blind money via set_pot; TexasSolver treats it as symmetric contributions, "
            "so remaining stacks are off by (pot - 2*matched_contribution)/2.",
            "EVs are in big blinds; exploitability is percent of pot.",
        ],
    }
    out["readout"] = make_readout(cfg, hero, rng, meta)

    out_path = Path(args.out) if args.out else SOLVER_ROOT / "out" / f"{name}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2) + "\n")

    if not args.keep_raw:
        # Keep the raw tree only if asked; it is large (tens of MB).
        pass

    print(out["readout"])
    print(f"\nwrote {out_path}")
    print(f"raw tree: {raw_path} ({raw_path.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
