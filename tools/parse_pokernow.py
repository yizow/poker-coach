#!/usr/bin/env python3
"""
Parse a PokerNow game-log CSV export into a normalized, one-record-per-hand
format (JSONL), plus a flat CSV and a summary JSON.

Usage:
  python3 -I parse_pokernow.py RAW.csv --hero "Eja @ rFpWZWaS7u" \
      --jsonl out/hands.jsonl --csv out/hands.csv --summary out/summary.json

Notes:
  * PokerNow logs are reverse-chronological. We sort by the integer `order` column.
  * "calls N" and "raises to N" are TOTAL-TO amounts for the current street
    (verified against pot totals). We convert them to deltas.
  * Run-it-twice hands get two boards and two "collected" lines.
  * "Your hand is ..." is the exporting user's hole cards; pass --hero to name them.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict

SUIT = {'♠': 's', '♥': 'h', '♦': 'd', '♣': 'c'}
CARD_RE = re.compile(r'(10|[2-9TJQKA])([♠♥♦♣])')

START_RE = re.compile(
    r'^-- starting hand #(\d+) \(id: (\w+)\)\s+No Limit Texas Hold\'em \(dealer: "([^"]+)"\) --$'
)
END_RE = re.compile(r'^-- ending hand #(\d+) --$')
STACKS_RE = re.compile(r'#(\d+) "([^"]+)" \((\d+)\)')
YOUR_HAND_RE = re.compile(r'^Your hand is (.+)$')
BOARD_RE = re.compile(r'^(Flop|Turn|River)(\s*\(second run\))?:\s*(.+)$')

ACT = {
    'post_sb': re.compile(r'^"([^"]+)" posts a small blind of (\d+)( and (?:is|go) all in)?$'),
    'post_bb': re.compile(r'^"([^"]+)" posts a big blind of (\d+)( and (?:is|go) all in)?$'),
    # Dead posts: a returning player posts a blind that goes into the pot but is
    # NOT a live bet.  PokerNow logs these separately from the normal blinds.
    'post_missing_sb': re.compile(r'^"([^"]+)" posts a missing small blind of (\d+)( and (?:is|go) all in)?$'),
    'post_missed_bb':  re.compile(r'^"([^"]+)" posts a missed big blind of (\d+)( and (?:is|go) all in)?$'),
    'fold':    re.compile(r'^"([^"]+)" folds$'),
    'check':   re.compile(r'^"([^"]+)" checks$'),
    'call':    re.compile(r'^"([^"]+)" calls (\d+)( and (?:is|go) all in)?$'),
    'bet':     re.compile(r'^"([^"]+)" bets (\d+)( and (?:is|go) all in)?$'),
    'raise':   re.compile(r'^"([^"]+)" raises to (\d+)( and (?:is|go) all in)?$'),
}
SHOWS_RE = re.compile(r'^"([^"]+)" shows a (.+)\.$')
COLLECT_RE = re.compile(r'^"([^"]+)" collected (\d+) from pot(.*)$')
UNCALLED_RE = re.compile(r'^Uncalled bet of (\d+) returned to "([^"]+)"$')

# Positions for the seats between BB and BTN (in action order).
EARLY = {
    0: [],
    1: ['UTG'],
    2: ['UTG', 'CO'],
    3: ['UTG', 'HJ', 'CO'],
    4: ['UTG', 'UTG+1', 'HJ', 'CO'],
    5: ['UTG', 'UTG+1', 'MP', 'HJ', 'CO'],
    6: ['UTG', 'UTG+1', 'MP', 'LJ', 'HJ', 'CO'],
}


def norm_card(rank: str, suit: str) -> str:
    return ('T' if rank == '10' else rank) + SUIT[suit]


def cards_in(s: str) -> list[str]:
    return [norm_card(a, b) for a, b in CARD_RE.findall(s)]


def assign_positions(players: list[dict], dealer: str) -> dict[str, str]:
    """Walk ascending seat order starting at the dealer."""
    names = [p['name'] for p in players]
    if dealer not in names:
        return {}
    n = len(names)
    di = names.index(dealer)
    order = [names[(di + i) % n] for i in range(n)]  # BTN first
    pos = {order[0]: 'BTN'}
    if n == 2:
        pos[order[1]] = 'BB'  # heads-up: BTN is also SB
    elif n >= 3:
        pos[order[1]] = 'SB'
        pos[order[2]] = 'BB'
        early = order[3:]
        labels = EARLY.get(len(early), [f'UTG+{i}' for i in range(len(early))])
        for name, lab in zip(early, labels):
            pos[name] = lab
    return pos


def load_hands(path: str) -> list[dict]:
    with open(path, newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    rows.sort(key=lambda r: int(r['order']))
    hands, cur = [], None
    for r in rows:
        e = r['entry'].strip()
        m = START_RE.match(e)
        if m:
            cur = {'hand_no': int(m.group(1)), 'hand_id': m.group(2),
                   'dealer': m.group(3), 'time': r['at'], 'events': []}
            continue
        if END_RE.match(e):
            if cur:
                hands.append(cur)
            cur = None
            continue
        if cur is not None:
            cur['events'].append(e)
    return hands


def process_hand(h: dict, hero_name: str) -> dict:
    evs = h['events']

    # --- players / starting stacks ---------------------------------------- #
    players: list[dict] = []
    seen: set[str] = set()
    stack_lines = [e for e in evs if e.startswith('Player stacks:')]
    for line in stack_lines[:1]:
        for seat, name, stack in STACKS_RE.findall(line):
            if name not in seen:
                players.append({'seat': int(seat), 'name': name,
                                'stack_start': int(stack)})
                seen.add(name)

    # Fallback: players who acted, if no stack line.
    if not players:
        for e in evs:
            for rx in ACT.values():
                m = rx.match(e)
                if m and m.group(1) not in seen:
                    players.append({'seat': 999, 'name': m.group(1),
                                    'stack_start': None})
                    seen.add(m.group(1))
                    break

    players.sort(key=lambda p: p['seat'])
    pos = assign_positions(players, h['dealer'])
    for p in players:
        p['position'] = pos.get(p['name'])

    # The exporter's handle carries a room suffix ("Eja @ rFp...") that can
    # differ between exports.  Resolve the caller's prefix to the full name in
    # this log, so every sum below is keyed on a name that actually exists.
    for p in players:
        if p['name'] == hero_name or p['name'].startswith(f'{hero_name} '):
            hero_name = p['name']
            break

    # --- hero cards -------------------------------------------------------- #
    hero_cards = None
    for e in evs:
        m = YOUR_HAND_RE.match(e)
        if m:
            hero_cards = cards_in(m.group(1))
            break

    # --- walk events ------------------------------------------------------- #
    streets: list[dict] = []
    total_committed: dict[str, int] = defaultdict(int)
    collected: list[dict] = []
    uncalled: list[dict] = []
    boards: dict[int, dict] = {}
    shows: list[dict] = []
    all_in = False
    run_it_twice = any('run it twice' in e.lower() for e in evs)
    pot = 0
    run = 0
    street_committed: dict[str, int] = defaultdict(int)
    cur_street = None

    def new_street(name: str, r: int, pot_before: int):
        nonlocal cur_street, street_committed
        street_committed = defaultdict(int)
        cur_street = {'run': r, 'street': name, 'pot_before': pot_before,
                      'actions': []}
        streets.append(cur_street)

    new_street('preflop', 0, 0)

    for e in evs:
        bm = BOARD_RE.match(e)
        if bm:
            name = bm.group(1).lower()
            if bm.group(2):
                run = 1
            boards.setdefault(run, {})[name] = cards_in(bm.group(3))
            new_street(name, run, pot)
            continue

        matched = False
        for kind, rx in ACT.items():
            m = rx.match(e)
            if not m:
                continue
            matched = True
            name = m.group(1)
            if kind in ('fold', 'check'):
                amt, delta, ai = 0, 0, False
            else:
                amt = int(m.group(2))
                ai = bool(m.group(3))
                if kind in ('post_sb', 'post_bb', 'post_missing_sb', 'post_missed_bb'):
                    delta = amt
                else:
                    delta = amt - street_committed[name]
                if delta < 0:
                    # should not happen; record but don't let it corrupt the pot
                    cur_street.setdefault('warnings', []).append(
                        f'negative delta for {name} {kind} {amt}')
                    delta = 0
            all_in = all_in or ai
            # Dead posts add to the pot but do not count toward this player's
            # live commitment, so they must not affect the to-call arithmetic.
            if kind not in ('post_missing_sb', 'post_missed_bb'):
                street_committed[name] += delta
            total_committed[name] += delta
            pot += delta
            cur_street['actions'].append({
                'player': name, 'action': kind, 'amount': amt,
                'delta': delta, 'all_in': ai,
            })
            break
        if matched:
            continue

        m = SHOWS_RE.match(e)
        if m:
            shows.append({'player': m.group(1), 'cards': cards_in(m.group(2))})
            continue
        m = COLLECT_RE.match(e)
        if m:
            collected.append({'player': m.group(1), 'amount': int(m.group(2)),
                              'note': m.group(3).strip()})
            continue
        m = UNCALLED_RE.match(e)
        if m:
            uncalled.append({'player': m.group(2), 'amount': int(m.group(1))})
            continue

    # seal pot_end on each street
    running = 0
    for st in streets:
        running += sum(a['delta'] for a in st['actions'])
        st['pot_end'] = running
        st['pot'] = running

    # --- results ----------------------------------------------------------- #
    hero_in = any(p['name'] == hero_name for p in players) or hero_cards is not None
    hero_coll = sum(c['amount'] for c in collected if c['player'] == hero_name)
    hero_unc = sum(u['amount'] for u in uncalled if u['player'] == hero_name)
    hero_invested = total_committed.get(hero_name, 0)
    hero_net = (hero_coll + hero_unc - hero_invested) if hero_in else None
    payout = sum(c['amount'] for c in collected) + sum(u['amount'] for u in uncalled)

    # players seeing the flop = distinct actors on the flop street
    flop_actors = set()
    for st in streets:
        if st['street'] == 'flop' and st['run'] == 0:
            flop_actors |= {a['player'] for a in st['actions']}

    pre = [a for st in streets if st['street'] == 'preflop' for a in st['actions']]
    pre_raisers = [a['player'] for a in pre if a['action'] == 'raise']
    hero_pre = [a for a in pre if a['player'] == hero_name]
    hero_vpip = any(a['action'] in ('call', 'raise') for a in hero_pre)
    hero_pfr = any(a['action'] == 'raise' for a in hero_pre)
    hero_folded_pre = any(a['action'] == 'fold' for a in hero_pre)

    flags = []
    if hero_folded_pre:
        flags.append('hero_folded_preflop')
    if all_in:
        flags.append('all_in')
    if run_it_twice:
        flags.append('run_it_twice')
    if shows:
        flags.append('showdown')
    if len(flop_actors) >= 2:
        flags.append('saw_flop')
    if len(flop_actors) >= 3:
        flags.append('multiway_flop')
    if not pre_raisers:
        flags.append('limped_pot')
    if abs(payout - pot) > 0:
        flags.append('pot_mismatch')

    # hero position
    hero_pos = next((p['position'] for p in players if p['name'] == hero_name), None)

    return {
        'hand_no': h['hand_no'],
        'hand_id': h['hand_id'],
        'time': h['time'],
        'game': 'NLHE',
        'stakes': None,  # filled in main() from the export's blind posts
        'dealer': h['dealer'],
        'players': players,
        'hero': hero_name if hero_in else None,
        'hero_position': hero_pos,
        'hero_cards': hero_cards,
        'boards': boards,
        'streets': streets,
        'shows': shows,
        'collected': collected,
        'uncalled': uncalled,
        'pot': pot,
        'payout': payout,
        'hero_invested': hero_invested if hero_in else None,
        'hero_net': hero_net,
        'hero_vpip': hero_vpip if hero_in else None,
        'hero_pfr': hero_pfr if hero_in else None,
        'n_players': len(players),
        'n_to_flop': len(flop_actors),
        'flags': flags,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('raw')
    ap.add_argument('--hero', default='Eja')
    ap.add_argument('--jsonl', default=None)
    ap.add_argument('--csv', default=None)
    ap.add_argument('--summary', default=None)
    args = ap.parse_args()

    raw_hands = load_hands(args.raw)
    hands = [process_hand(h, args.hero) for h in raw_hands]

    # Stakes come from the export itself, not a hardcoded value. A short stack
    # can post a partial blind, so take the largest post seen for each blind;
    # that is the session's blind level. (pokernow_to_phh.py derives the bb unit
    # from the same posts, so this field is metadata only.)
    def max_post(kind: str):
        amounts = [a['amount'] for h in hands for s in h['streets']
                   if s['street'] == 'preflop'
                   for a in s['actions'] if a['action'] == kind]
        return max(amounts) if amounts else None

    stakes = {'sb': max_post('post_sb'), 'bb': max_post('post_bb')}
    for h in hands:
        h['stakes'] = stakes

    if args.jsonl:
        with open(args.jsonl, 'w', encoding='utf-8') as f:
            for h in hands:
                f.write(json.dumps(h, ensure_ascii=False) + '\n')

    if args.csv:
        cols = ['hand_no', 'hand_id', 'time', 'dealer', 'hero_position',
                'hero_cards', 'n_players', 'n_to_flop', 'pot', 'hero_invested',
                'hero_net', 'flags', 'board']
        with open(args.csv, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for h in hands:
                board = h['boards'].get(0, {})
                w.writerow({
                    'hand_no': h['hand_no'], 'hand_id': h['hand_id'],
                    'time': h['time'], 'dealer': h['dealer'],
                    'hero_position': h['hero_position'],
                    'hero_cards': ''.join(h['hero_cards']) if h['hero_cards'] else '',
                    'n_players': h['n_players'], 'n_to_flop': h['n_to_flop'],
                    'pot': h['pot'], 'hero_invested': h['hero_invested'],
                    'hero_net': h['hero_net'],
                    'flags': '|'.join(h['flags']),
                    'board': ' '.join(board.get('river') or board.get('turn') or
                                      board.get('flop') or []),
                })

    # --- summary ----------------------------------------------------------- #
    hero_hands = [h for h in hands if h['hero'] is not None]
    dealt = [h for h in hero_hands if h['hero_cards']]
    net = sum(h['hero_net'] for h in hero_hands)
    vpip = sum(1 for h in dealt if h.get('hero_vpip'))
    pfr = sum(1 for h in dealt if h.get('hero_pfr'))
    summary = {
        'hands_total': len(hands),
        'hands_with_hero': len(hero_hands),
        'hands_hero_dealt': len(dealt),
        'hero_net_total': net,
        'hero_net_per_hand': round(net / len(hero_hands), 3) if hero_hands else None,
        'hero_vpip_pct': round(100 * vpip / len(dealt), 1) if dealt else None,
        'hero_pfr_pct': round(100 * pfr / len(dealt), 1) if dealt else None,
        'flag_counts_total': dict(Counter(f for h in hands for f in h['flags'])),
        'flag_counts_hero': dict(Counter(f for h in hero_hands for f in h['flags'])),
        'hero_positions': dict(Counter(h['hero_position'] for h in hero_hands)),
        'pot_mismatches': [h['hand_no'] for h in hands if 'pot_mismatch' in h['flags']],
        'hands_missing_stackline': [h['hand_no'] for h in hands if h['n_players'] == 0],
    }
    if args.summary:
        with open(args.summary, 'w', encoding='utf-8') as f:
            json.dump(summary, f, indent=2)

    print(json.dumps(summary, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
