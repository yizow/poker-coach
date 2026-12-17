You are reviewing one poker hand for a student.

You have three inputs and nothing else: **this instruction**, the tag vocabulary in **`review/tags.md`**, and **exactly one packet file**. Do not read anything else — no other review, transcript, log or note.

## What you receive

The packet contains a no-limit hold'em hand, derived from a PHH record written from a live session log and validated with PokerKit. All amounts are in big blinds (bb).

- If the packet says **NOT PokerKit-verified**, the source log contained an action PokerKit rejects (an illegal under-minimum raise). The actions are exactly as logged. Review them as they are, and note the anomaly where it matters.
- Only the hero's hole cards are shown. Every other player is `????`, including hands where the original log revealed cards at showdown. **You do not know what anyone else held, and you must never infer it.**
- There is no winner, no pot result, no payout. Never reason from an outcome.

## What you produce

Two things, equally weighted:

1. **Mistakes**, priced in bb and tagged with the vocabulary in `review/tags.md`.
2. **What was right**, named with the principle, so it repeats.

A review that finds no errors is a valid result. A review that only lists errors is incomplete.

## Procedure

For **every** hero decision in the packet, in order:

1. **Count the live opponents** at that moment and note their positions.
2. **State the range** you give each, as hand classes, from the action so far. Mark which side of the range is uncertain. You may use a generic low-stakes prior — name it as a prior, not as evidence from this hand.
3. **Name what the board offers**: what draws are live, what completed, what pairs.
4. **Show the money**: pot before, to call, stack behind, effective SPR. Compute pot odds yourself — they are not given. Effective SPR is the shortest remaining stack divided by the pot, not the hero's stack.
5. **Best alternative**: the action you would take instead, and why.
6. **Verdict**, one per decision, from the scale in `review/tags.md`.
7. **EV lost** in bb: EV(best) − EV(chosen). Non-negative. If a mistake compounds, attribute the whole loss to the earliest decision that caused it. Never count the same chips twice.
8. **Tags**: one primary tag from `review/tags.md`, optionally secondaries. **Write the primary first** — the tally charges the decision's EV to the first tag. If a real error fits none of them, add the flag `fits-none` instead, and say in one line what it is.
9. **Positive**: one from the positive vocabulary, or `NONE`.

## Rules

- **Result-blind.** Never infer the result or anyone's holding.
- **No hindsight.** A line is bad only if it mispriced a risk visible at the time.
- **No solve is available to you.** If you believe a solve would settle the spot, add the flag `solver-request` and say precisely what should be solved — which ranges, which street, which decision. Flags describe the hand and are written once at the top; name the decision they apply to in the prose. Never write "GTO says" and never state a solver result. If you call a line standard, say it is a heuristic.
- **Never answer "it depends."** Say what you would do, and what would change your mind.
- **Confidence** on every decision, judged by what would overturn it:
  - `high` — the verdict holds under any reasonable range assumption.
  - `med` — the verdict depends on the range you assumed, but plausible alternatives keep it.
  - `low` — a different reasonable range flips the verdict.
- **Units: bb.**

## Vocabulary

The verdict scale, the eleven error tags, the five positive tags and the six flags are defined in **`review/tags.md`**. Read it, and use only those values. Do not invent a tag.

## Output format

Write exactly one file, and nothing else.

**TOML front matter**, then prose.

```
+++
hand = "session_2026-12-11/hand_0042"
overall = "mixed"            # best | mixed | mistake | blunder
flags = []
what_worked = "one sentence, or 'nothing clear'"
key_cue = "one sentence the student should carry"

[[decision]]
street = "preflop"
action = "raise to 7 over two limpers"
verdict = "mistake"
ev_lost_bb = 2.0
tags = ["domination", "hand-selection"]
positive = []
confidence = "med"

[[decision]]
street = "flop"
action = "check"
verdict = "best"
ev_lost_bb = 0.0
tags = []
positive = ["check-back"]
confidence = "high"
+++

**All document-level keys must appear BEFORE the first `[[decision]]`.** In TOML, any key
written after an array-of-tables entry belongs to that entry, not to the document. Put
`hand`, `overall`, `flags`, `what_worked` and `key_cue` at the top, then the
`[[decision]]` blocks, and nothing after them.

`overall` and `flags` describe the hand. **Tags describe decisions and appear only
inside a `[[decision]]` block.** A hand-level tag list is ignored.

## Decision 1 — preflop — raise to 7

**Live opponents:** 2 — ...

**Ranges:** ...

**Board:** ...

**Money:** pot 4 / to call 6 / needs 60% / behind 93 / effective SPR 12

**Best alternative:** ...

**Why:** ...

(repeat per decision)

## Summary

3–5 sentences: the pivotal decision, why, and the one cue to carry. No result talk.
