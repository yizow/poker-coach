# Core fundamentals

**Scope.** Parts 1–3 are about decisions, not about the players at this table. Where a decision depends on the opponents, it is written as a question you answer in the moment. No population statistic is asserted here: a prior about the field is something you name when you use it, not something this document stores. The only fixed tailoring is to your own measured tendencies, in Part 4.

**Units.** bb.

---

# Part 1 — Preflop

## 1.1 Position changes the hand, not the cards

The same two cards are a different hand in a different seat, because the number of players still to act behind you changes how often you get called, how often you are dominated, and how badly you realize your equity out of position.

Opening ranges as a share of hands, 5–7 handed, ~100bb, no ante — these are anchors, not a chart:

| Seat | Open |
|---|---|
| UTG | ~15–20% |
| HJ | ~22–28% |
| CO | ~27–33% |
| BTN | ~33–42% |
| SB (raise first in) | wide, but positionally the worst seat postflop |

The order matters more than the numbers: **the range widens as the number of players behind you falls.** A hand that is a raise on the button is a fold under the gun, and that is not a stylistic choice — it is arithmetic.

## 1.2 Domination is the biggest silent cost

Two hands share a card. One has a better kicker. You both make a pair, and one of you loses a big pot while thinking you were value betting.

Offsuit aces and offsuit broadways are where this lives. **A9o is dominated by AT, AJ, AQ, AK. KJo is dominated by KQ, KJs, AJ, AQ, AK.** When those hands flop top pair, they are second best, and the pot still grows because the hand feels strong.

Suited versions get an escape hatch: even when dominated, they pick up flush equity and can win a big pot instead of losing one. **Offsuit versions have no escape hatch.** That asymmetry — not the flush itself — is why suited hands are worth raising and offsuit versions of the same ranks often are not.

## 1.3 Raising over limpers buys one of two things

Every isolation raise is trying to buy one of these. Name which one before you raise:

1. **The pot.** Everyone folds and you collect it. This requires them to actually fold.
2. **A bigger pot with a better hand.** They call, and your hand is ahead of their calling range.

If neither is true, do not raise. You are adding money to a pot you will play out of position with a hand that is not ahead of the range that called.

**The blind asymmetry follows from this directly.** From the **small blind** you are usually buying the pot — one opponent, real fold equity, a small pot if called. From the **big blind** you are usually buying a bigger pot — you already have the flop for free, and the raise adds money against multiple opponents. **The big blind's edge is the free flop.** Spend nothing and take it.

## 1.4 Three-bets are value plus blockers, not "strong-ish"

A three-bet should come from one of two places:

- **Value:** QQ+, AK — hands that beat the range that opened.
- **Bluff:** suited hands with blockers and playability. They fold out the opener's weaker hands and still have equity when called.

What does not belong: **dominated offsuit hands.** KQo, KTo, AJo-type hands three-bet into an early open are behind most of what continues, and they play badly out of position when called.

The test, which never changes: **how much of this player's continuing range dominates me?** Against a tight opener, most of it does. Against a wide opener, much less.

## 1.5 Cold-calling is the weakest of the three options

Fold, call, raise. Calling has no fold equity, no initiative, and — out of position — the worst realization of the three.

Calling is defensible when: you are in position, the price is small, and the hand has a concrete way to win a big pot (a set, a flush, a straight). It is not defensible when the hand needs to make top pair to win, because top pair out of position against a raiser is how you lose medium pots repeatedly.

## 1.6 Implied odds have a price

A small pair is a set-mine only at the right price. You flop a set about **1 time in 8**, so you need roughly **15–20× the call** in effective stack behind to make it pay. A 1bb limp is a set-mine; a 23bb call for the same 1-in-8 is a fold.

This generalizes: any speculative hand — small pair, suited connector, suited ace — is only worth its price relative to **what you can win when you hit**, which is the effective stack, not your stack.

---

# Part 2 — Postflop

## 2.1 Name the board's fit

Before choosing an action, say three things:

1. **Who does this board help?** A low, connected board (6-9-5) helps small pairs and suited connectors. A high, dry board (K-7-2) helps the preflop aggressor.
2. **What draws are live?** Two of a suit means a flush draw is live. Three means flushes are made. A board with a completed straight is a different game from one without.
3. **What pair does my hand make, and where does it rank?**

The trap is assuming "low board favors the raiser." It does when the raiser's range is strong hands. It does not when the raiser's range was built by raising limpers, because limpers hold exactly the small pairs and connectors that a low board hits.

## 2.2 Commitment is judged by effective SPR

**Effective SPR = the shortest stack in the hand ÷ the pot.** Not your stack. Not the deepest stack.

This single number decides whether a hand is a value bet or a bluff-catcher. At effective SPR 1, there is no more betting — there is one decision for the rest of the money, and the only question is whether your hand beats the range that put it in. At effective SPR 5, you have three streets to plan.

## 2.3 Sizing follows what you are targeting

**Bet the most that the worst hand you are targeting will call, and no more.**

That gives you a different size for a different target:

- Targeting worse **pairs** → small, 25–40%.
- Targeting **two pair and draws** → half to two-thirds.
- Targeting **only the top of their range** → you are not value betting any more; you are bluffing, and the size should reflect that.

Every bb above the point where your target folds is a bb you do not win. This is why a 4% min-bet loses value and a 150% overbet into a calling range also loses value — they fail in opposite directions for the same reason.

## 2.4 The three numbers you always compute

1. **Pot odds** = call ÷ (pot + bet + call). This is the equity you need to break even on a call.
2. **Breakeven fold equity** = bet ÷ (pot + bet). This is the share of the time everyone must fold for a bluff to break even.
3. **EV** = (equity × final pot) − (what you put in).

These are not optional. Most of the biggest errors in the recorded hands were arithmetic errors, not judgement errors — a price that looked fine and was not, or a bet that looked big and was a shove.

## 2.5 A made hand is not a strong hand

Strong in absolute terms and strong relative to the live range are different things, and the gap between them is where the money goes.

Before committing a made hand, list what can still be in the pot and where yours ranks. **If the answer to "what raises that I beat?" is empty, the hand is a bluff-catcher** — call only if the price pays for a bluff-catcher.

The canonical cases: trips with an under-kicker facing a re-jam; two pair on a board that has completed a straight or flush; any made hand on a board that just paired.

## 2.6 Bluffing

A bluff's whole value comes from fold equity, so the only question that matters is **who folds**. Compute the breakeven number, then ask whether the specific hands that need to fold will.

Two corrections that are easy to get wrong:

- **The bar is higher than the formula says.** `bet ÷ (pot + bet)` assumes checking is worth zero. It is not — checking a pot where you have 25% equity is worth something. The real bar is roughly **35–40% combined fold equity**, and with two opponents that means both of them missing.
- **Air in position is worth more than air out of position**, because when you are called you can take a free card or bluff again with information. Out of position, a called bluff is the end of your hand.

## 2.7 Bluff-catching

A bluff-catcher is a hand that beats their bluffs and loses to their value. Deciding whether to call is entirely a question of **their betting range**, not their range.

- Against a player whose bets are mostly value, a bluff-catcher folds to any significant size.
- Against a player who bluffs, it calls — but only at a price the bluff frequency justifies.

And the asymmetry that people miss: **a bluff-catcher does not bet.** If everything you beat is air, betting folds out exactly the hands that were losing to you and gets called by every hand that beats you.

---

# Part 3 — The one question

If you keep one thing, keep this:

> **What is still in the pot, and where does my hand rank among it?**

Not "how strong is my hand." Not "what do I have." **What do they have, and where am I in that list.**

Every one of the largest losses in the recorded sample is an answer to this question that was never asked.

---

# Part 4 — Your own tendencies

The only tailoring in this document. Measured over 109 dealt hands.

| Metric | You | Reading |
|---|---|---|
| VPIP | 33.9% [26–43] | Normal for 6-handed; slightly wide |
| PFR | 29.4% [22–38] | **Good — raise-or-fold.** Gap of only 4.5pp, so you are not a limper |
| PFR by seat | UTG 17% · HJ 10% · CO 35% · BTN 37% · SB 21% · BB 39% | Correct shape: tight early, wide late |
| 3-bet | 19% of 26 facing a raise | A touch high, and one of the four was KTo |
| 4-bet | 0 | Too few spots to read |
| C-bet | 53% (heads-up 57%, two-way 44%) | Reasonable direction; heads-up could be higher |
| Flop bet sizes | 61–69% of pot in 6 of 10 bets | **No small size in the arsenal** |
| Facing a bet | ~50/50 call/fold on every street | No systematic over-call or over-fold |
| WTSD | 29% of flops | Normal |
| W$SD | 67% (8 of 12) | Small sample; do not over-read |

## The three findings that are about you and nobody else

### A. You over-include offsuit hands, specifically low offsuit aces

Of 22 preflop raises, **five were low offsuit aces** — A5o from the cutoff, A6o from the button, A8o twice and A9o once from the big blind. Three more were dominated offsuit broadways — KJo under the gun, KQo from the small blind, KTo as a three-bet.

Your suited selection is good: 56s, K6s, 78s, 68s, QJs, A2s are all reasonable raises from their seats. **The error is not the range width, it is the suited/offsuit split inside it.** You are playing roughly the right number of hands and the wrong ones.

The rule that fixes it without a chart: **offsuit hands need a real kicker or a real price.** Offsuit, you need the top of the range (AQo+) or a positional reason. Low offsuit aces have neither.

### B. You have one bet size

On the flop, six of ten bets were 61–69% of pot. On the turn, everything sat between 47% and 75%. You almost never bet a third of the pot.

That matters because **sizing is how you target a calling range**, and one size can only target one thing. A 65% bet is right for two pair and draws against a strong range; it is too big for thin value against a weak pair, and too small to pressure a wide range on a dry board.

Build a **25–33% size** and use it for: one-pair hands at depth, thin river value, and bluffs on boards where a small bet is enough to fold out air.

### C. Your heads-up c-betting is slightly passive

57% heads-up is low. With one opponent and the initiative on a board that does not fit them, most of your air and most of your backdoor equity should be betting — the fold equity is real and the cost is a third of the pot.

Two-way at 44% is the right direction: each additional opponent should reduce your betting frequency.

## What you already do well — keep it

- **Raise-or-fold preflop.** A 4.5pp gap is a discipline most players at this level do not have.
- **Positional discipline.** Tight under the gun, wide on the button, and the ordering is correct.
- **Folding to aggression.** You are not paying off every bet, and you are not folding every bet.
- **Suited hand selection.** Genuinely good — the problem is what sits next to it.
- **Sizing down at depth.** The 33% bets that do appear are in the right places.

---

# Part 5 — What this audit discarded

Thirty-seven hands were reviewed against an assumption that the opponents were loose and passive. That assumption shaped a number of conclusions, and those conclusions are now withdrawn — not because they were wrong at that table, but because they were measured from one table and cannot be asserted as general claims.

Discarded entirely:

- Any claim resting on a measured fold rate. The "60% fold to a postflop bet" figure is 37 observations, conditional on you having chosen to bet, blended across streets and opponent counts. It is not a measurement of them; it is a measurement of your betting spots. It has been removed.
- Any claim of the form "their raise is value" or "their jam is value." A passive player's aggression is a read, not a fundamental.
- Any claim of the form "there is no fold equity here" unless it is derived from the specific opponent in the specific hand.
- The specific hand ranges attributed to specific players ("a low-PFR player's three-bet is QQ+/AK"). The **test** survives — what does this player's raise mean — the assumed answer does not.

Retained, because they are the same at every table:

- Rank the hand against the live range, not the deck.
- Effective SPR, not your stack.
- Pot odds and breakeven fold equity, computed rather than estimated.
- Domination, and the suited/offsuit asymmetry.
- The board's fit, and what draws are live.
- Size to the target.
- A bluff-catcher does not bet.

A note on the shape of the evidence: of the measured loss in the reviewed sample, the overwhelming majority came from the relative-strength error — which is one of the universal ones. The pool-dependent conclusions carried very little of it. That is the argument for this document being almost entirely about fundamentals.

---

# Part 6 — What is not known

- **Whether any of the opponent reads were ever true.** One session, one table, ~110 hands.
- **Whether your low offsuit ace habit is a habit or a coincidence.** Five occurrences is suggestive, not conclusive.
- **Whether your river play is sound.** Only four river bets in the sample.
- **Whether you over-call or under-call in big pots.** Forty-one showdown hands is not enough to tell.

None of these change the fundamentals above. They change the speed at which you should believe a read.
