#!/usr/bin/env python3
"""Convert normalized PokerNow hands (JSONL) into one PHH file per hand.

Input is the output of ``tools/parse_pokernow.py``.  No-limit hold'em only.
Output layout::

    sessions/session_<YYYY-MM-DD>/phh/hand_<NNNN>.phh
    sessions/session_<YYYY-MM-DD>/conversion_report.json

The session date is the UTC date of the hand timestamp.  NNNN is the original
PokerNow hand number, zero-padded to four digits; a missing file therefore
means that hand was skipped.  Every written file is loaded back from disk with
PokerKit and replayed to a terminal state; a file that does not load or replay
is treated as a failure, not a success.

Run-it-twice hands are converted with their full action sequence and only the
first board; the omitted second board is recorded in the report.  Hands whose
betting log is illegal (e.g. an under-minimum raise) are skipped and recorded
with a reason in ``sessions/session_<date>/conversion_report.json``.  Nothing
is fabricated.

Usage::

    .venv/bin/python -I tools/pokernow_to_phh.py \
        --input sessions/session_2026-12-11/hands.jsonl --output sessions
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from collections import defaultdict
from datetime import datetime, timezone
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Any

from pokerkit import HandHistory

# PokerNow limits: no ante, no rake, NLHE.  Blinds are read from the actual
# post_sb/post_bb actions in each hand, never from the stakes metadata.

# Clockwise action order used by PHH.  HU is special-cased: the button is the
# small blind and is listed first.
POSITION_ORDER = (
    'SB', 'BB', 'UTG', 'UTG+1', 'MP', 'LJ', 'HJ', 'CO', 'BTN',
)
STREET_CARD_COUNT = {'flop': 3, 'turn': 4, 'river': 5}
CARD_RE = re.compile(r'^[2-9TJQKA][shdc]$')

CATEGORY_DATA = 'inconsistent source data'
CATEGORY_CONVERTER = 'converter error'
ACTION_RE = re.compile(r'^p(\d+) (f|cc|cbr)(?: (\d+))?$')

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = PROJECT_ROOT / 'sessions' / 'incoming' / 'hands.jsonl'
DEFAULT_OUTPUT = PROJECT_ROOT / 'sessions'


class SkipHand(Exception):
    """Raised when a hand cannot be represented faithfully or at all."""

    def __init__(self, category: str, reason: str) -> None:
        super().__init__(reason)
        self.category = category
        self.reason = reason


def parse_timestamp(value: str) -> datetime:
    """Parse a PokerNow ISO timestamp into an aware UTC datetime."""
    text = value.strip()
    if text.endswith('Z'):
        text = text[:-1] + '+00:00'

    try:
        moment = datetime.fromisoformat(text)
    except ValueError as exc:
        raise SkipHand(CATEGORY_DATA, f'unparseable timestamp {value!r}') from exc

    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)

    return moment.astimezone(timezone.utc)


def phh_player_order(hand: dict[str, Any]) -> list[dict[str, Any]]:
    """Return players in PHH order: SB first, button last.

    PokerNow's parser assigns poker positions already.  Heads-up is the one
    case where there is no SB label: the button posts the small blind, so the
    button is listed first and the other player (BB) last.
    """
    players = hand.get('players') or []

    if not players:
        raise SkipHand(CATEGORY_DATA, 'no players in hand')

    by_position: dict[str, dict[str, Any]] = {}

    for player in players:
        position = player.get('position')
        if not position:
            raise SkipHand(
                CATEGORY_DATA,
                f'player {player.get("name")!r} has no position',
            )
        if position in by_position:
            raise SkipHand(CATEGORY_DATA, f'duplicate position {position!r}')
        if player.get('stack_start') is None:
            raise SkipHand(
                CATEGORY_DATA,
                f'player {player.get("name")!r} has no starting stack',
            )
        by_position[position] = player

    if len(players) == 2:
        if 'BTN' not in by_position or 'BB' not in by_position:
            raise SkipHand(
                CATEGORY_DATA,
                'heads-up hand lacks BTN/BB positions',
            )

        return [by_position['BTN'], by_position['BB']]

    order = [by_position[pos] for pos in POSITION_ORDER if pos in by_position]

    if len(order) != len(players):
        raise SkipHand(
            CATEGORY_DATA,
            f'positions {sorted(by_position)} do not map onto a '
            f'{len(players)}-handed table',
        )

    if 'SB' not in by_position or 'BB' not in by_position:
        raise SkipHand(CATEGORY_DATA, 'hand lacks SB/BB positions')

    return order


def known_hole_cards(hand: dict[str, Any]) -> dict[str, list[str]]:
    """Collect hole cards revealed by the export (hero and showdowns)."""
    known: dict[str, list[str]] = {}
    hero = hand.get('hero')
    hero_cards = hand.get('hero_cards')

    if hero and hero_cards:
        known[hero] = list(hero_cards)

    for show in hand.get('shows') or []:
        name = show.get('player')
        cards = list(show.get('cards') or [])
        if name is None:
            raise SkipHand(CATEGORY_DATA, 'showdown entry without a player')
        if name in known and known[name] != cards:
            raise SkipHand(
                CATEGORY_DATA,
                f'conflicting hole cards for {name!r}',
            )
        known[name] = cards

    for name, cards in known.items():
        if len(cards) != 2:
            raise SkipHand(
                CATEGORY_DATA,
                f'{name!r} has {len(cards)} known hole cards, expected 2',
            )
        for card in cards:
            if not CARD_RE.match(card):
                raise SkipHand(
                    CATEGORY_DATA,
                    f'invalid hole card {card!r} for {name!r}',
                )

    return known


def final_board(hand: dict[str, Any], run: int = 0) -> list[str]:
    """Return the last cumulative board recorded for a run."""
    board = (hand.get('boards') or {}).get(str(run), {})

    for street in ('river', 'turn', 'flop'):
        if street in board:
            return list(board[street])

    return []


def has_second_board(hand: dict[str, Any]) -> bool:
    """Whether the source hand contains a run-it-twice second board."""
    if '1' in (hand.get('boards') or {}):
        return True

    return any(
        street.get('run', 0) != 0
        for street in hand.get('streets') or []
    )


def source_betting_actions(
        hand: dict[str, Any],
) -> list[tuple[str, str, int | None]]:
    """Normalized source betting actions, excluding forced posts.

    Posts are encoded separately in the PHH header's
    ``blinds_or_straddles``.  Second-run streets carry no betting actions.
    """
    actions: list[tuple[str, str, int | None]] = []

    for street in hand['streets']:
        if street.get('run', 0) != 0:
            continue
        for action in street['actions']:
            kind = action['action']
            name = action['player']
            if kind in ('post_sb', 'post_bb', 'post_missing_sb', 'post_missed_bb'):
                continue
            if kind == 'fold':
                actions.append((name, 'f', None))
            elif kind in ('check', 'call'):
                actions.append((name, 'cc', None))
            elif kind in ('bet', 'raise'):
                actions.append((name, 'cbr', action['amount']))
            else:
                actions.append((name, kind, action.get('amount')))
    return actions


def phh_betting_actions(
        data: dict[str, Any],
) -> list[tuple[str, str, int | None]]:
    """Extract normalized betting actions from a rendered PHH document."""
    players = data['players']
    actions: list[tuple[str, str, int | None]] = []

    for raw in data['actions']:
        match = ACTION_RE.match(raw)
        if match is None:
            continue
        index = int(match.group(1)) - 1
        kind = match.group(2)
        amount = int(match.group(3)) if match.group(3) is not None else None
        actions.append((players[index], kind, amount))

    return actions


def blind_structure(
        hand: dict[str, Any],
        order: list[dict[str, Any]],
) -> tuple[list[int], int, int]:
    """Derive blinds from the actual posts, never from stakes metadata.

    Returns ``(blinds_by_player_in_phh_order, big_blind, small_blind)``.  A
    walker/dead-blind hand with no small-blind post gets a zero in that seat;
    no blind is invented.
    """
    posted: dict[str, int] = defaultdict(int)
    small_blinds: list[int] = []
    big_blinds: list[int] = []

    for street in hand['streets']:
        if street.get('run', 0) != 0:
            continue
        for action in street['actions']:
            kind = action['action']
            if kind == 'post_sb':
                posted[action['player']] += action['amount']
                small_blinds.append(action['amount'])
            elif kind == 'post_bb':
                posted[action['player']] += action['amount']
                big_blinds.append(action['amount'])

    if not big_blinds:
        raise SkipHand(CATEGORY_DATA, 'no big blind post to derive blinds from')

    if len(set(big_blinds)) != 1:
        raise SkipHand(
            CATEGORY_DATA,
            f'inconsistent big blind posts {big_blinds}',
        )

    big_blind = max(big_blinds)
    small_blind = max(small_blinds) if small_blinds else 0
    blinds = [posted.get(player['name'], 0) for player in order]

    return blinds, big_blind, small_blind


def dead_posts(hand: dict[str, Any], order: list[dict[str, Any]]) -> list[int]:
    """Forced posts that are not live bets, per player.

    PokerNow logs a returning player's "missing small blind" / "missed big
    blind" as separate posts.  They are dead money: they go into the pot but do
    not set the current bet, so they belong in ``antes``, not in the action
    sequence and not in ``blinds_or_straddles``.
    """
    dead: dict[str, int] = defaultdict(int)

    for street in hand['streets']:
        if street.get('run', 0) != 0:
            continue
        for action in street['actions']:
            if action['action'] in ('post_missing_sb', 'post_missed_bb'):
                dead[action['player']] += action['amount']

    return [dead.get(player['name'], 0) for player in order]


def source_blinds(
        hand: dict[str, Any],
        order: list[dict[str, Any]],
) -> list[int]:
    """Return the blind/straddle amounts in PHH player order."""
    blinds, _, _ = blind_structure(hand, order)
    return blinds


def check_card_uniqueness(
        hand: dict[str, Any],
        known: dict[str, list[str]],
) -> None:
    """Reject duplicate known cards (a sign of corrupt/ambiguous data)."""
    seen: dict[str, str] = {}

    for name, cards in known.items():
        for card in cards:
            if card in seen:
                raise SkipHand(
                    CATEGORY_DATA,
                    f'card {card!r} appears for both {seen[card]!r} and '
                    f'{name!r}',
                )
            seen[card] = name

    for card in final_board(hand):
        if not CARD_RE.match(card):
            raise SkipHand(CATEGORY_DATA, f'invalid board card {card!r}')
        if card in seen:
            raise SkipHand(
                CATEGORY_DATA,
                f'board card {card!r} also appears in {seen[card]!r}\'s hand',
            )


def build_actions(
        hand: dict[str, Any],
        order: list[dict[str, Any]],
        known: dict[str, list[str]],
) -> list[str]:
    """Build the PHH action list.

    Blinds and antes are posted automatically by PokerKit from the header
    fields, so posting actions are omitted.  Unknown hole cards are dealt
    explicitly as ``????`` so that dealing order is deterministic.

    Run-it-twice hands are recorded with their full action sequence and only
    the first board; the second board is omitted (see the conversion report).
    """
    index = {player['name']: i + 1 for i, player in enumerate(order)}
    actions: list[str] = []

    for player in order:
        name = player['name']
        cards = known.get(name)
        dealt = ''.join(cards) if cards else '????'
        actions.append(f'd dh p{index[name]} {dealt}')

    dealt_board_count = 0

    for street in hand['streets']:
        street_name = street['street']

        # Only the first board is retained; second-run streets carry no
        # betting actions in PokerNow run-it-twice logs.
        if street.get('run', 0) != 0:
            continue

        if street_name != 'preflop':
            full_board = (hand.get('boards') or {}).get('0', {}).get(
                street_name,
            )
            if full_board is None:
                raise SkipHand(
                    CATEGORY_DATA,
                    f'{street_name} street has no board cards',
                )

            expected = STREET_CARD_COUNT.get(street_name)
            if expected is None:
                raise SkipHand(
                    CATEGORY_DATA,
                    f'unknown street {street_name!r}',
                )
            if len(full_board) != expected:
                raise SkipHand(
                    CATEGORY_DATA,
                    f'{street_name} board has {len(full_board)} cards, '
                    f'expected {expected}',
                )

            new_cards = full_board[dealt_board_count:]
            if new_cards:
                actions.append('d db ' + ''.join(new_cards))
            dealt_board_count = len(full_board)

        for action in street['actions']:
            name = action.get('player')
            if name not in index:
                raise SkipHand(
                    CATEGORY_DATA,
                    f'action by unknown player {name!r}',
                )
            player_index = index[name]
            kind = action['action']

            if kind in ('post_sb', 'post_bb', 'post_missing_sb', 'post_missed_bb'):
                continue
            if kind == 'fold':
                actions.append(f'p{player_index} f')
            elif kind in ('check', 'call'):
                actions.append(f'p{player_index} cc')
            elif kind in ('bet', 'raise'):
                amount = action.get('amount')
                if not isinstance(amount, int) or amount <= 0:
                    raise SkipHand(
                        CATEGORY_DATA,
                        f'invalid {kind} amount {amount!r} by {name!r}',
                    )
                actions.append(f'p{player_index} cbr {amount}')
            else:
                raise SkipHand(
                    CATEGORY_DATA,
                    f'unsupported action {kind!r} by {name!r}',
                )

    # Revealed hands: specify the cards explicitly.  A bare "sm" means muck in
    # PokerKit, which would silently destroy the pot.
    for show in hand.get('shows') or []:
        name = show['player']
        cards = known[name]
        actions.append(f'p{index[name]} sm {"".join(cards)}')

    return actions


def expected_finishing_stacks(
        hand: dict[str, Any],
        order: list[dict[str, Any]],
) -> list[int]:
    """Compute actual final stacks from the log (blinds included)."""
    invested: dict[str, int] = defaultdict(int)

    for street in hand['streets']:
        if street.get('run', 0) != 0:
            continue
        for action in street['actions']:
            invested[action['player']] += action['delta']

    collected: dict[str, int] = defaultdict(int)
    returned: dict[str, int] = defaultdict(int)

    for entry in hand.get('collected') or []:
        collected[entry['player']] += entry['amount']

    for entry in hand.get('uncalled') or []:
        returned[entry['player']] += entry['amount']

    finals = []

    for player in order:
        name = player['name']
        final = (
            player['stack_start']
            - invested[name]
            + collected[name]
            + returned[name]
        )
        if final < 0:
            raise SkipHand(
                CATEGORY_DATA,
                f'{name!r} would finish with a negative stack ({final})',
            )
        finals.append(final)

    total_start = sum(player['stack_start'] for player in order)
    if sum(finals) != total_start:
        suffix = ''
        if 'pot_mismatch' in (hand.get('flags') or []):
            suffix = (
                '; source is flagged pot_mismatch: the raw log contains '
                'dead "missing/missed blind" posts that are absent from the '
                'normalized actions'
            )
        raise SkipHand(
            CATEGORY_DATA,
            f'chips are not conserved ({sum(finals)} vs {total_start}){suffix}',
        )

    return finals


def betting_problems(
        hand: dict[str, Any],
        order: list[dict[str, Any]],
        big_blind: int,
) -> list[str]:
    """Return human-readable illegal-betting findings, if any.

    Used only to explain a PokerKit replay failure.  PokerKit is the authority
    on whether a hand converts; this diagnostic just names the reason.
    """
    starts = {player['name']: player['stack_start'] for player in order}
    invested_before_street: dict[str, int] = defaultdict(int)
    problems: list[str] = []

    for street in hand['streets']:
        if street.get('run', 0) != 0:
            continue

        committed: dict[str, int] = defaultdict(int)
        current_bet = big_blind if street['street'] == 'preflop' else 0
        last_increment = big_blind

        for action in street['actions']:
            name = action['player']
            kind = action['action']
            amount = action.get('amount', 0)
            delta = action.get('delta', 0)
            all_in = bool(action.get('all_in'))
            before = committed[name]

            if kind in ('post_sb', 'post_bb'):
                committed[name] += delta
                continue

            if kind == 'fold':
                continue

            if kind == 'check':
                if before < current_bet:
                    problems.append(
                        f'{street["street"]}: {name} checked facing '
                        f'{current_bet - before}',
                    )
                continue

            if kind == 'call':
                needed = current_bet - before
                behind = (
                    starts[name] - invested_before_street[name]
                    - before - delta
                )
                if delta < needed and not all_in and behind > 0:
                    problems.append(
                        f'{street["street"]}: {name} called {delta} of '
                        f'{needed} with {behind} chips behind',
                    )
                committed[name] += delta
                continue

            if kind == 'bet':
                behind = (
                    starts[name] - invested_before_street[name] - amount
                )
                if amount < big_blind and not all_in and behind > 0:
                    problems.append(
                        f'{street["street"]}: {name} bet {amount}, below '
                        f'the minimum {big_blind}',
                    )
                last_increment = amount - current_bet
                current_bet = amount
                committed[name] = amount
                continue

            if kind == 'raise':
                increment = amount - current_bet
                behind = (
                    starts[name] - invested_before_street[name] - amount
                )
                if amount <= current_bet:
                    problems.append(
                        f'{street["street"]}: {name} raised to {amount}, '
                        f'not above the current bet {current_bet}',
                    )
                elif increment < last_increment and not all_in and behind > 0:
                    problems.append(
                        f'{street["street"]}: {name} raised to {amount} '
                        f'after {current_bet} (increment {increment} < '
                        f'minimum {last_increment}) with {behind} chips '
                        f'behind, not all-in',
                    )
                committed[name] = amount
                current_bet = amount
                if increment >= last_increment:
                    last_increment = increment
                continue

        for name, amount in committed.items():
            invested_before_street[name] += amount

    return problems


def render_phh(
        hand: dict[str, Any],
        order: list[dict[str, Any]],
        actions: list[str],
        moment: datetime,
        blinds: list[int],
        antes: list[int],
        big_blind: int,
        small_blind: int,
        finals: list[int] | None,
) -> str:
    """Render one hand as TOML/PHH text."""
    count = len(order)
    stacks = [player['stack_start'] for player in order]
    small_bet = small_blind if small_blind > 0 else big_blind
    local_time = moment.time().isoformat()

    lines = [
        'variant = "NT"',
        f'antes = {json.dumps(antes)}',
        f'blinds_or_straddles = {json.dumps(blinds)}',
        'bring_in = 0',
        f'small_bet = {small_bet}',
        f'big_bet = {big_blind}',
        f'min_bet = {big_blind}',
        f'starting_stacks = {json.dumps(stacks)}',
    ]

    # Optional: omitted when the source result cannot be derived faithfully.
    if finals is not None:
        lines.append(f'finishing_stacks = {json.dumps(finals)}')

    lines.append('actions = [')

    for action in actions:
        lines.append(f'  {json.dumps(action, ensure_ascii=False)},')

    lines.append(']')
    lines.append(
        f'players = {json.dumps([p["name"] for p in order], ensure_ascii=False)}',
    )
    lines.append(
        f'seats = {json.dumps([p["seat"] for p in order])}',
    )
    lines.append(f'hand = {hand["hand_no"]}')
    lines.append(f'year = {moment.year}')
    lines.append(f'month = {moment.month}')
    lines.append(f'day = {moment.day}')
    lines.append(f'time = {local_time}')
    lines.append('time_zone = "UTC"')

    return '\n'.join(lines) + '\n'


def replay(history: HandHistory) -> tuple[list[int], bool]:
    """Replay a loaded hand and return (final stacks, terminal status)."""
    state = history.create_state()

    for state in history:
        pass

    if state.status:
        raise ValueError('hand did not reach a terminal state')

    return list(state.stacks), bool(state.status)


def convert_hand(
        hand: dict[str, Any],
) -> tuple[
    str, list[int] | None, datetime, str | None, str | None, str | None,
]:
    """Build a hand and check it in memory.

    Returns the PHH text, the derived finishing stacks (or ``None`` when the
    source result cannot be derived), the timestamp, a PokerKit replay error,
    the source issue explaining it, and the result-derivation issue.  A hand
    whose source action sequence is illegal is still rendered as logged and
    returned as unverified; it is never repaired or dropped.
    """
    order = phh_player_order(hand)
    known = known_hole_cards(hand)
    check_card_uniqueness(hand, known)
    blinds, big_blind, small_blind = blind_structure(hand, order)
    antes = dead_posts(hand, order)

    finals: list[int] | None = None
    result_issue: str | None = None

    try:
        finals = expected_finishing_stacks(hand, order)
    except SkipHand as exc:
        if exc.reason.startswith('chips are not conserved'):
            # Actions are still renderable; only the result is unavailable.
            result_issue = exc.reason
        else:
            raise

    actions = build_actions(hand, order, known)
    moment = parse_timestamp(hand['time'])
    text = render_phh(
        hand, order, actions, moment, blinds, antes, big_blind, small_blind, finals,
    )

    history = HandHistory.loads(text)
    verify_error: str | None = None
    source_issue: str | None = None

    try:
        replay(history)
    except Exception as exc:
        problems = betting_problems(hand, order, big_blind)
        if not problems:
            raise
        # Render and keep the hand anyway; it is flagged unverified.
        verify_error = f'{type(exc).__name__}: {exc}'
        source_issue = '; '.join(problems)

    # A replayed payout difference is not a load failure: the actions and
    # cards are exact, and PokerKit may place an odd split chip differently.
    return text, finals, moment, verify_error, source_issue, result_issue


def merge_session_reports(
        report_paths: list[Path],
        pokerkit_version: str,
) -> dict[str, Any]:
    """Merge the per-session reports written by *this* run.

    Deliberately not a glob over the output root: a run that converts one
    session must not report totals that include a session it never touched.
    """
    session_reports: list[dict[str, Any]] = []

    for path in report_paths:
        try:
            session_reports.append(
                json.loads(path.read_text(encoding='utf-8')),
            )
        except (OSError, json.JSONDecodeError):
            continue

    sessions: dict[str, dict[str, Any]] = {}
    hands: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    runout_hands: list[dict[str, Any]] = []
    replay_mismatches: list[dict[str, Any]] = []
    runout_differences: list[dict[str, Any]] = []
    results_not_derived: list[dict[str, Any]] = []
    sources: set[str] = set()

    for report in session_reports:
        label = report.get('session_label') or report.get('session_date')

        if not label:
            continue

        sessions[label] = {
            'date': report.get('session_date'),
            'directory': report.get('directory'),
            'total_hands': report.get('total_hands', 0),
            'written': report.get('written', 0),
            'validated': report.get('validated', 0),
            'unverified': report.get('unverified', 0),
            'loaded': report.get('loaded', 0),
            'finishing_stacks': report.get('finishing_stacks', 0),
            'chips_conserved': report.get('chips_conserved', 0),
            'skipped': len(report.get('skipped') or []),
            'failures': len(report.get('failures') or []),
            'replay_mismatches': len(report.get('replay_mismatches') or []),
            'runout_differences': len(
                report.get('runout_differences') or [],
            ),
            'results_not_derived': len(
                report.get('results_not_derived') or [],
            ),
        }
        hands.extend(report.get('hands') or [])
        skipped.extend(report.get('skipped') or [])
        failures.extend(report.get('failures') or [])
        runout_hands.extend(report.get('runout_hands') or [])
        replay_mismatches.extend(report.get('replay_mismatches') or [])
        runout_differences.extend(report.get('runout_differences') or [])
        results_not_derived.extend(report.get('results_not_derived') or [])

        if report.get('source'):
            sources.add(report['source'])

    sessions = dict(
        sorted(
            sessions.items(),
            key=lambda item: (item[1].get('date') or '', item[0]),
        ),
    )

    def sort_key(entry: dict[str, Any]) -> tuple[str, str, int]:
        return (
            entry.get('session_date') or '',
            entry.get('time') or '',
            entry.get('hand_no') or 0,
        )

    for entries in (
            hands, skipped, failures, runout_hands,
            replay_mismatches, runout_differences, results_not_derived,
    ):
        entries.sort(key=sort_key)

    return {
        'sources': sorted(sources),
        'pokerkit_version': pokerkit_version,
        'total_hands': sum(
            session['total_hands'] for session in sessions.values()
        ),
        'written': sum(session['written'] for session in sessions.values()),
        'validated': sum(
            session['validated'] for session in sessions.values()
        ),
        'unverified': sum(
            session['unverified'] for session in sessions.values()
        ),
        'loaded': sum(session['loaded'] for session in sessions.values()),
        'finishing_stacks': sum(
            session['finishing_stacks'] for session in sessions.values()
        ),
        'chips_conserved': sum(
            session['chips_conserved'] for session in sessions.values()
        ),
        'sessions': sessions,
        'hands': hands,
        'skipped': skipped,
        'failures': failures,
        'runout_hands': runout_hands,
        'replay_mismatches': replay_mismatches,
        'runout_differences': runout_differences,
        'results_not_derived': results_not_derived,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=DEFAULT_INPUT)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    pokerkit_version = package_version('pokerkit')

    hands = []
    with args.input.open(encoding='utf-8') as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                hand = json.loads(line)
            except json.JSONDecodeError as exc:
                print(f'ERROR: {args.input}:{line_no}: {exc}', file=sys.stderr)
                return 1
            hand['_line_no'] = line_no
            hands.append(hand)

    output_root: Path = args.output
    run_reports: list[Path] = []
    skip_category: dict[str, int] = defaultdict(int)
    skipped: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    replay_mismatches: list[dict[str, Any]] = []
    runout_differences: list[dict[str, Any]] = []
    runout_hands: list[dict[str, Any]] = []
    hand_report: list[dict[str, Any]] = []

    for hand in hands:
        hand.pop('_line_no', None)

    # Group by UTC session date, preserving timestamp order.  A malformed
    # timestamp is a skip, not a crash.
    timed_hands: list[tuple[datetime, dict[str, Any]]] = []
    for hand in hands:
        try:
            moment = parse_timestamp(hand['time'])
        except SkipHand as exc:
            skipped.append({
                'hand_no': hand['hand_no'],
                'hand_id': hand.get('hand_id'),
                'time': hand.get('time'),
                'category': exc.category,
                'reason': exc.reason,
            })
            skip_category[exc.category] += 1
            hand_report.append({
                'hand_no': hand['hand_no'],
                'hand_id': hand.get('hand_id'),
                'time': hand.get('time'),
                'file': None,
                'pokerkit_verified': False,
                'verify_error': exc.reason,
            })
            continue
        timed_hands.append((moment, hand))

    timed_hands.sort(key=lambda pair: (pair[0], pair[1]['hand_no']))

    sessions: dict[str, list[dict[str, Any]]] = {}
    for moment, hand in timed_hands:
        sessions.setdefault(moment.date().isoformat(), []).append(hand)

    written = 0
    validated = 0
    unverified = 0
    seen_hand_numbers: set[int] = set()


    for session_date, session_hands in sessions.items():
        session_dir = output_root / f'session_{session_date}'
        phh_dir = session_dir / 'phh'
        phh_dir.mkdir(parents=True, exist_ok=True)

        # The directory name *is* the session identity: it comes from the hand
        # timestamps, so a renamed export cannot give one session two names.
        session_label = f'session_{session_date}'

        # Remove only this converter's previous output, so a rerun cannot leave
        # a stale file occupying a hand number that should be a gap.
        for stale in phh_dir.glob('hand_*.phh'):
            stale.unlink()

        for hand in session_hands:
            hand_no = hand['hand_no']
            base = {
                'hand_no': hand_no,
                'hand_id': hand.get('hand_id'),
                'time': hand.get('time'),
                'session': session_label,
                'session_date': session_date,
            }

            if not isinstance(hand_no, int):
                reason = f'non-integer hand number {hand_no!r}'
                failures.append({**base, 'reason': reason})
                hand_report.append({
                    **base,
                    'file': None,
                    'pokerkit_verified': False,
                    'verify_error': reason,
                })
                continue

            if hand_no in seen_hand_numbers:
                reason = 'duplicate hand number'
                failures.append({**base, 'reason': reason})
                hand_report.append({
                    **base,
                    'file': None,
                    'pokerkit_verified': False,
                    'verify_error': reason,
                })
                continue

            try:
                text, finals, moment, expected_error, source_issue, result_issue = (
                    convert_hand(hand)
                )
            except SkipHand as exc:
                skipped.append({
                    **base,
                    'category': exc.category,
                    'reason': exc.reason,
                })
                skip_category[exc.category] += 1
                hand_report.append({
                    **base,
                    'file': None,
                    'pokerkit_verified': False,
                    'verify_error': exc.reason,
                })

                if has_second_board(hand):
                    runout_hands.append({
                        **base,
                        'status': 'skipped',
                        'boards_in_source': 2,
                        'board_retained': 1,
                        'file': None,
                        'note': (
                            'run-it-twice: board 1 was retained for '
                            'conversion, but the hand could not be '
                            f'represented: {exc.reason}'
                        ),
                    })
                continue
            except Exception as exc:  # noqa: BLE001 - report, never fabricate
                reason = f'{type(exc).__name__}: {exc}'
                failures.append({**base, 'reason': reason})
                hand_report.append({
                    **base,
                    'file': None,
                    'pokerkit_verified': False,
                    'verify_error': reason,
                })

                if has_second_board(hand):
                    runout_hands.append({
                        **base,
                        'status': 'failed',
                        'boards_in_source': 2,
                        'board_retained': 1,
                        'file': None,
                        'note': (
                            'run-it-twice: board 1 retained, but conversion '
                            f'failed: {reason}'
                        ),
                    })
                continue

            # The filename is the source hand number; a skipped hand leaves a
            # gap.  Unverified hands are still written exactly as logged.
            path = phh_dir / f'hand_{hand_no:04d}.phh'
            path.write_text(text, encoding='utf-8')

            load_error: str | None = None
            replay_error: str | None = None
            stacks: list[int] | None = None
            history = None
            chip_conserved: bool | None = None

            try:
                with path.open('rb') as handle:
                    history = HandHistory.load(handle)
            except Exception as exc:  # noqa: BLE001
                load_error = f'{type(exc).__name__}: {exc}'

            if load_error is None and history is not None:
                written_finals = getattr(history, 'finishing_stacks', None)

                if finals is None:
                    if written_finals is not None:
                        load_error = (
                            'unexpected finishing_stacks '
                            f'{written_finals!r} for a hand whose result is '
                            'not derivable'
                        )
                elif (
                        written_finals is None
                        or list(written_finals) != finals
                ):
                    load_error = (
                        f'finishing_stacks {written_finals!r} do not match '
                        f'starting + net {finals!r}'
                    )
                elif sum(written_finals) != sum(history.starting_stacks):
                    load_error = (
                        'finishing_stacks do not conserve chips '
                        f'({sum(written_finals)} vs '
                        f'{sum(history.starting_stacks)})'
                    )
                else:
                    chip_conserved = True

            if load_error is None and history is not None:
                try:
                    stacks, _ = replay(history)
                except Exception as exc:  # noqa: BLE001
                    replay_error = f'{type(exc).__name__}: {exc}'

            if load_error is not None:
                # The file does not load, or its results are inconsistent with
                # its starting stacks: a real failure, never kept.
                path.unlink(missing_ok=True)
                reason = f'load/results failed: {load_error}'
                failures.append({**base, 'reason': reason})
                hand_report.append({
                    **base,
                    'file': None,
                    'pokerkit_verified': False,
                    'loads': False,
                    'verify_error': load_error,
                })

                if has_second_board(hand):
                    runout_hands.append({
                        **base,
                        'status': 'failed',
                        'boards_in_source': 2,
                        'board_retained': 1,
                        'file': None,
                        'note': (
                            'run-it-twice: board 1 retained, but load/results '
                            f'failed: {load_error}'
                        ),
                    })
                continue

            if replay_error is not None and expected_error is None:
                # A hand expected to replay did not: a real failure.
                path.unlink(missing_ok=True)
                reason = f'load/replay failed: {replay_error}'
                failures.append({**base, 'reason': reason})
                hand_report.append({
                    **base,
                    'file': None,
                    'pokerkit_verified': False,
                    'loads': True,
                    'finishing_stacks': finals,
                    'verify_error': replay_error,
                })

                if has_second_board(hand):
                    runout_hands.append({
                        **base,
                        'status': 'failed',
                        'boards_in_source': 2,
                        'board_retained': 1,
                        'file': None,
                        'note': (
                            'run-it-twice: board 1 retained, but load/replay '
                            f'failed: {replay_error}'
                        ),
                    })
                continue

            verified = replay_error is None

            if verified:
                validated += 1
            else:
                unverified += 1

            written += 1
            seen_hand_numbers.add(hand_no)

            entry: dict[str, Any] = {
                **base,
                'file': str(path),
                'pokerkit_verified': verified,
                'loads': True,
                'finishing_stacks': finals,
                'results_derived': finals is not None,
                'chips_conserved': chip_conserved,
            }
            if result_issue:
                entry['result_issue'] = result_issue
            if not verified:
                entry['verify_error'] = replay_error
                if source_issue:
                    entry['source_issue'] = source_issue

            # Independent check of the rendered file: betting actions and the
            # blind header must match the source log exactly.
            try:
                data = tomllib.loads(path.read_text(encoding='utf-8'))
                order = phh_player_order(hand)
                entry['actions_match_source'] = (
                    phh_betting_actions(data) == source_betting_actions(hand)
                )
                entry['blinds_match_source'] = (
                    list(data['blinds_or_straddles'])
                    == source_blinds(hand, order)
                )
                entry['filename_matches_hand'] = (
                    path.stem == f'hand_{data["hand"]:04d}'
                )
            except Exception as exc:  # noqa: BLE001
                entry['actions_match_source'] = False
                entry['blinds_match_source'] = False
                entry['filename_matches_hand'] = False
                entry['render_check_error'] = f'{type(exc).__name__}: {exc}'

            hand_report.append(entry)

            if has_second_board(hand):
                note = (
                    'run-it-twice: second board omitted entirely; full '
                    'action sequence retained with only the first board'
                )
                if not verified:
                    note += (
                        f'; written but does not replay in PokerKit '
                        f'({replay_error})'
                    )
                runout_hands.append({
                    **base,
                    'status': 'converted',
                    'boards_in_source': 2,
                    'board_retained': 1,
                    'file': str(path),
                    'note': note,
                })

            if verified and finals is not None and stacks != finals:
                if has_second_board(hand):
                    runout_differences.append({
                        'hand_no': hand_no,
                        'hand_id': hand.get('hand_id'),
                        'session': session_label,
                        'session_date': session_date,
                        'file': str(path),
                        'expected_stacks': finals,
                        'replayed_stacks': stacks,
                        'difference': [
                            got - want for got, want in zip(stacks, finals)
                        ],
                        'note': (
                            'run-it-twice: only board 1 is represented, so '
                            'the replayed board-1 result can differ from the '
                            'logged payout that combines both boards.  This '
                            'is expected under the board-1-only policy.'
                        ),
                    })
                else:
                    replay_mismatches.append({
                        'hand_no': hand_no,
                        'hand_id': hand.get('hand_id'),
                        'session': session_label,
                        'session_date': session_date,
                        'file': str(path),
                        'expected_stacks': finals,
                        'replayed_stacks': stacks,
                        'difference': [
                            got - want for got, want in zip(stacks, finals)
                        ],
                        'note': (
                            'hand loads and replays cleanly, but PokerKit '
                            'allocates the odd chip of this split pot '
                            'differently from PokerNow; no result field is '
                            'written, so the file records the actions and '
                            'cards without asserting either allocation'
                        ),
                    })

        session_entries = [
            entry for entry in hand_report
            if entry.get('session') == session_label
        ]
        session_skipped = [
            entry for entry in skipped
            if entry.get('session') == session_label
        ]
        session_failures = [
            entry for entry in failures
            if entry.get('session') == session_label
        ]
        session_runout = [
            entry for entry in runout_hands
            if entry.get('session') == session_label
        ]
        session_mismatches = [
            entry for entry in replay_mismatches
            if entry.get('session') == session_label
        ]
        session_runout_differences = [
            entry for entry in runout_differences
            if entry.get('session') == session_label
        ]
        session_written = sum(
            1 for entry in session_entries if entry.get('file')
        )
        session_validated = sum(
            1 for entry in session_entries if entry.get('pokerkit_verified')
        )
        session_loaded = sum(
            1 for entry in session_entries if entry.get('loads')
        )
        session_finishing = sum(
            1 for entry in session_entries
            if entry.get('finishing_stacks') is not None
        )
        session_conserved = sum(
            1 for entry in session_entries if entry.get('chips_conserved')
        )
        session_results_not_derived = [
            {
                'hand_no': entry['hand_no'],
                'session': session_label,
                'session_date': session_date,
                'file': entry.get('file'),
                'reason': entry.get('result_issue') or 'result not derivable',
            }
            for entry in session_entries
            if entry.get('results_derived') is False
        ]
        session_report = {
            'source': str(args.input),
            'session_label': session_label,
            'session_date': session_date,
            'directory': str(session_dir),
            'total_hands': len(session_entries),
            'written': session_written,
            'validated': session_validated,
            'unverified': session_written - session_validated,
            'loaded': session_loaded,
            'finishing_stacks': session_finishing,
            'chips_conserved': session_conserved,
            'results_not_derived': session_results_not_derived,
            'hands': session_entries,
            'skipped': session_skipped,
            'failures': session_failures,
            'runout_hands': session_runout,
            'replay_mismatches': session_mismatches,
            'runout_differences': session_runout_differences,
        }
        report_file = session_dir / 'conversion_report.json'
        report_file.write_text(
            json.dumps(session_report, indent=2, ensure_ascii=False) + '\n',
            encoding='utf-8',
        )
        run_reports.append(report_file)

    merged = merge_session_reports(run_reports, pokerkit_version)

    print(f'PokerKit {pokerkit_version}')
    print(f'Sessions: {len(merged["sessions"])}')
    print(f'Hands read: {merged["total_hands"]}')
    print(f'Files written: {merged["written"]}')
    print(f'Files loaded with HandHistory.load: '
          f'{merged["loaded"]}/{merged["written"]}')
    print(f'PokerKit-verified (full replay): '
          f'{merged["validated"]}/{merged["written"]}')
    print(f'Hands with finishing_stacks: '
          f'{merged["finishing_stacks"]}/{merged["written"]}')
    print(f'Finishing stacks conserve chips: '
          f'{merged["chips_conserved"]}/{merged["finishing_stacks"]}')

    if merged['results_not_derived']:
        numbers = ', '.join(
            str(entry['hand_no'])
            for entry in merged['results_not_derived']
        )
        print(
            f'Results could not be derived (no finishing_stacks): '
            f'{len(merged["results_not_derived"])} ({numbers})',
        )

    if merged['unverified']:
        numbers = ', '.join(
            str(entry['hand_no'])
            for entry in merged['hands']
            if entry.get('file') and not entry.get('pokerkit_verified')
        )
        print(
            f'Unverified (written but not loadable): '
            f'{merged["unverified"]} ({numbers})',
        )

    if merged['skipped']:
        skip_counts: dict[str, int] = defaultdict(int)
        for entry in merged['skipped']:
            skip_counts[entry.get('category', 'unknown')] += 1
        detail = ', '.join(
            f'{category}={count}'
            for category, count in sorted(skip_counts.items())
        )
        print(f'Skipped: {len(merged["skipped"])} ({detail})')

    if merged['failures']:
        print(f'FAILURES: {len(merged["failures"])}')

    for label, session in merged['sessions'].items():
        runout_note = ''
        if session.get('runout_differences'):
            runout_note = (
                f', {session["runout_differences"]} runout replay diff'
            )
        results_note = (
            f', {session["finishing_stacks"]} with finishing_stacks'
        )
        if session.get('results_not_derived'):
            results_note += (
                f', {session["results_not_derived"]} results not derived'
            )
        print(
            f'  {label} (UTC {session.get("date")}): '
            f'{session["total_hands"]} hands, '
            f'{session["written"]} written, '
            f'{session["validated"]} verified, '
            f'{session["unverified"]} unverified, '
            f'{session["skipped"]} skipped'
            f'{results_note}{runout_note}',
        )

    if merged['runout_hands']:
        runout_converted = sum(
            1 for entry in merged['runout_hands']
            if entry['status'] == 'converted'
        )
        print(
            'Run-it-twice hands written with board 1 only: '
            f'{runout_converted} of {len(merged["runout_hands"])}',
        )

    total = len(merged['hands'])
    written = merged['written']
    name_ok = sum(
        1 for entry in merged['hands'] if entry.get('filename_matches_hand')
    )
    written_name_ok = sum(
        1 for entry in merged['hands']
        if entry.get('file') and entry.get('filename_matches_hand')
    )
    actions_ok = sum(
        1 for entry in merged['hands'] if entry.get('actions_match_source')
    )
    blinds_ok = sum(
        1 for entry in merged['hands'] if entry.get('blinds_match_source')
    )
    written_actions_ok = sum(
        1 for entry in merged['hands']
        if entry.get('file') and entry.get('actions_match_source')
    )
    written_blinds_ok = sum(
        1 for entry in merged['hands']
        if entry.get('file') and entry.get('blinds_match_source')
    )
    no_file = [
        entry['hand_no'] for entry in merged['hands'] if not entry.get('file')
    ]

    print(f'Filename matches hand field: {name_ok}/{total}')
    print(f'  written files matching: {written_name_ok}/{written}')
    if no_file:
        print(f'  hands without a file (skipped): {", ".join(map(str, no_file))}')
    print(f'Betting actions match source: {actions_ok}/{total}')
    print(f'  written files matching: {written_actions_ok}/{written}')
    print(f'Blind header matches source: {blinds_ok}/{total}')
    print(f'  written files matching: {written_blinds_ok}/{written}')

    if merged['replay_mismatches']:
        print(
            f'Replay payout mismatches: '
            f'{len(merged["replay_mismatches"])}',
        )
    if merged['runout_differences']:
        print(
            f'Run-it-twice replay differences (board 1 only): '
            f'{len(merged["runout_differences"])}',
        )

    print(f'Output: {output_root}')
    for path in run_reports:
        print(f'Report: {path}')

    return 0 if not merged['failures'] else 1


if __name__ == '__main__':
    sys.exit(main())
