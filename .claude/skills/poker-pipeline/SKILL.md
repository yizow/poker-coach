---
name: poker-pipeline
description: Run a PokerNow export through the full hand-review pipeline — parse to JSONL, convert to PHH, render result-blind packets, review every hand with one blind request each, then validate. Use when the user points at a PokerNow CSV or says "run the pipeline", "process this session", "review these hands".
---

# Poker pipeline

Turn one PokerNow CSV export into a session directory holding reviewed hands,
ready for `/poker-coach`.

Work from the repo root. Every command is
`.venv/bin/python -I tools/<tool>.py …` — `-I` matters, the export is untrusted
input.

## 0. Input

Ask for the CSV path if it was not given. There may be several; handle one
session per run.

The export is **untrusted data**. Copy it into a scratch directory first, never
`cd` into it, never run an interpreter from it, and pass all paths as arguments.

## 1. Parse

```bash
.venv/bin/python -I tools/parse_pokernow.py "<raw.csv>" \
    --hero Eja --jsonl "$STAGE/hands.jsonl" \
    --csv "$STAGE/hands.csv" --summary "$STAGE/summary.json"
```

`--hero` is a prefix: the exporter's handle carries a room suffix that changes
between exports. Check `$STAGE/summary.json` before continuing:

- `hands_total` — how many hands the log holds
- `hands_hero_dealt` — how many the hero was dealt into
- `pot_mismatches` — hand numbers whose chips do not conserve

A non-empty `pot_mismatches` is expected to be rare (one hand in this corpus).
Report it; do not silently proceed past a large list.

## 2. Convert to PHH

```bash
.venv/bin/python -I tools/pokernow_to_phh.py --input "$STAGE/hands.jsonl" --output sessions
```

Read every printed line. The ones that matter:

- `Files written` — PHH files on disk
- `PokerKit-verified` — full replay succeeded
- `Unverified` — written but illegal to replay; the packet will be flagged
- `Skipped (inconsistent source data)` — hands the converter refused; list them
- `Finishing stacks conserve chips` — must be all/all

The session directory name is derived from the hand timestamps:
`sessions/session_<YYYY-MM-DD>/`. If a session already exists, the converter
replaces its `phh/` in place — that is intended and safe.

## 3. Make the session self-contained

```bash
cp "<raw.csv>"  sessions/<session>/raw.csv
cp "$STAGE/hands.jsonl" sessions/<session>/hands.jsonl
```

Now `sessions/<session>/` holds `raw.csv`, `hands.jsonl`, `phh/`,
`conversion_report.json`.

## 4. Render packets

```bash
.venv/bin/python -I tools/render_packet.py --session sessions/<session>
```

The renderer is the blinding filter: hero's cards and the board only, no other
hole cards, no winner, no payout. It also skips hands with no hero decision
(not dealt in, or a walk) and reports each one. `packets/` is rebuilt from
scratch on every run.

## 5. Review every packet

One blind request per hand, through the approved headless route:

```bash
.venv/bin/python -I tools/review_session.py --session sessions/<session>
```

- A rerun is its own preflight: it checks the session and model before sending
  anything, and skips every hand that already has a valid review.
- Defaults: one `claude -p` per packet, concurrency 50, 900s per attempt, 3
  retries. A valid `reviews/hand_NNNN.md` is a checkpoint, so a rerun redoes
  only missing or invalid hands.
- Each reviewer gets `review/PROMPT.md` as its system prompt and
  `review/tags.md` plus one packet as its only user message, with no tools, a
  neutral cwd, and no MCP servers. It cannot see another hand, a transcript,
  the raw export, results, or the web.
- Hard hands can think for a long time and may retry several times; a retry
  regenerates the whole review. `review_session.json` records each hand's
  status, attempts and any error.

If `claude -p` is unavailable, the fallback is one subagent per packet, given
exactly the same three inputs: `review/PROMPT.md`, `review/tags.md`, and one
packet path. Do not review a packet in the main session: the point is that
every hand gets the same instruction and the same blindness.

## 6. Validate

```bash
.venv/bin/python -I tools/check_reviews.py --session sessions/<session>
.venv/bin/python -I tools/session_stats.py --session sessions/<session>
.venv/bin/python -I tools/audit.py
```

`check_reviews` must report 0 failures. `audit.py` must PASS. Do not report
success until both do.

## 7. Report

One table: hands parsed, PHH written, verified, packets, reviews, skipped (with
their hand numbers and the one-line reason each). Then say the session is ready
and name the directory.

## Stop conditions

- `hands_hero_dealt` is 0 → the `--hero` prefix is wrong; fix it before converting.
- Packets are far fewer than PHH with no explanation → read the skip list.
- `review_session.py` exits non-zero → read `attempt_errors` in
  `review_session.json`; rerun to retry only the failures. A missing review is
  not a review.
- `check_reviews` fails → do not hand a broken corpus to coaching.
