# Review tags

Use one primary tag per decision, optionally secondaries. Tag the mechanism — why the decision was wrong — not the situation it occurred in. Use only these values. If none fits, use the `fits-none` flag — that is how a new tag gets proposed.

## Verdict scale

| Verdict | Meaning |
|---|---|
| `best` | The chosen action is the one you would pick |
| `fine` | Not your choice, but the gap is small or the spot is genuinely mixed |
| `mistake` | A real error with a price |
| `blunder` | Turns a winning position into a losing stack |

## Error tags

| Tag | Definition | The test |
|---|---|---|
| `hand-selection` | The hand does not belong in the range for this seat and action | Would I play this hand here if I had to say why? |
| `domination` | The hand's made hands lose to the same made hands, better | When this flops top pair, how often is it best? |
| `price` | Paid a price the hand's odds or realisation do not justify | What must I win when I hit, and is it there? |
| `initiative` | Passive when aggression has value, or aggressive with nothing to gain | What does betting buy, specifically? |
| `range-rank` | Judged the hand in absolute terms instead of against what is still live | Name the hands still in. Where am I? |
| `sizing-target` | Size does not match the range it is aimed at | Which worse hands call this size? |
| `board-change` | Did not reprice after a draw completed or the board paired | Did the board change what beats me? |
| `commitment` | Committed or withheld at the wrong effective SPR | Shortest stack ÷ pot — what does that force? |
| `fold-equity` | Bluff or fold decision inconsistent with who actually folds | Who folds to this, and how often? |
| `bluff-catcher` | Called too wide or narrow with a bluff-catcher, or bet one | Am I ahead of their bets, or only their air? |
| `arithmetic` | A computable number was wrong — pot odds, breakeven, EV | Did I compute it, or feel it? |

## Positive tags

Five only. They exist so the coaching walkthrough can interleave reinforcement, not for statistics.

| Tag | Definition |
|---|---|
| `pot-control` | Kept a marginal made hand in a small pot correctly |
| `correct-fold` | Let go of a hand that looked strong and was not |
| `value-sizing` | Sized a value bet to what worse hands would call |
| `semi-bluff` | Bet a draw with real equity rather than bare air |
| `check-back` | Took the free card or showdown instead of betting into strength |

## Flags

Flags are not tags. They mark a decision or hand that needs a human.

| Flag | Meaning |
|---|---|
| `defensible-deviation` | The reviewer would deviate too, against this specific opponent. Not an error — say why. |
| `uncertain` | The classification depends on an assumption the reviewer cannot verify |
| `hard` | A genuinely close spot worth discussing |
| `reviewer-missed` | The reviewer failed to address a decision that was present |
| `fits-none` | A real error that none of the eleven tags describes — evidence for a twelfth |
| `solver-request` | A solve would settle this spot; say exactly what should be solved |
