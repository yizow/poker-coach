# Postflop solver stack — install, usage, limitations

A scriptable TexasSolver setup: give it a spot config, get back a normalized JSON
with per-action frequencies and EVs plus a plain-English readout.

```
solver/
  configs/    spot configs (board, pot, stacks, ranges, bet-size tree)
  ranges/     preflop range files (replace these!)
  scripts/    solve.py (wrapper) and install.sh (build/install)
  out/        normalized JSON results
  work/       solver input, log, and raw tree per solve
~/poker-solver/
  console_solver        installed binary
  resources/            85M of lookup tables
  src/                  patched source (reproducible build)
```

---

## 1. What works (honest status)

| Item | Status |
|---|---|
| TexasSolver v0.2.0 console, **Linux x86-64** | **Works** (official release, plus a locally built EV-patched binary) |
| CPU solve via OpenMP | **Works** |
| Per-action **frequency** dump | **Works** (stock feature) |
| Per-action **EV** dump | **Works** (patched: GUI-branch EV tracking, evaluated on the average strategy; not in the stock console dump) |
| GPU / CUDA | **Not available.** The CUDA edition (`TexasSolverGPU`) is Windows-only and closed-source. |
| **Multiway** (3-way+) | **Not supported.** The open-source game tree is hard-wired to 2 players; the CLI only accepts `set_range_ip` / `set_range_oop`. |
| `postflop-solver` (b-inary) | **Not installed.** It is a Rust *library* with no CLI, development is suspended (Oct 2023), and there is no Rust toolchain here. Adding it would mean writing a Rust harness — not "straightforward". It is also HU-only, so it adds nothing over TexasSolver for this use case. |

---

## 2. Install (exact commands used)

The stock Linux release was downloaded and tested first:

```bash
curl -L -o TexasSolver-v0.2.0-Linux.zip \
  https://github.com/bupticybee/TexasSolver/releases/download/v0.2.0/TexasSolver-v0.2.0-Linux.zip
unzip TexasSolver-v0.2.0-Linux.zip
./TexasSolver-v0.2.0-Linux/console_solver \
  --input_file resources/text/commandline_sample_input.txt \
  --resource_dir resources --mode holdem
```

Because the stock console dump has **no EVs**, the console branch was built from
source with the GUI branch's EV tracking ported in:

```bash
git clone --depth 1 --branch console https://github.com/bupticybee/TexasSolver.git
cd TexasSolver
# patches: Trainable.h/.cpp, DiscountedCfrTrainable.h/.cpp, PCfrSolver.h/.cpp
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j$(nproc) --target console_solver
```

The patched source is kept outside this repository at `~/poker-solver/src/`,
and the exact diff is saved as `solver/scripts/texassolver-ev.patch` (239 lines).
The binary and its 85M of lookup tables are installed to `~/poker-solver/`.
To rebuild and reinstall, set `POKER_SOLVER_HOME` if you moved it:

```bash
bash solver/scripts/install.sh
```

No Qt is required for the console branch (pure C++ + fmt + OpenMP).

---

## 3. Usage

```bash
cd <repo-root>
python3 solver/scripts/solve.py solver/configs/btn_vs_bb_3bet_KQ6.json
```

That writes `solver/out/btn_vs_bb_3bet_KQ6.json` and prints the readout.

Useful flags:

```bash
--dry-run            # print the generated TexasSolver input, don't solve
--timeout 1200       # seconds (default 1800)
--out path.json      # override output path
--binary / --resource-dir   # override install location
```

Environment overrides: `TEXASSOLVER_BIN`, `TEXASSOLVER_RESOURCES`.

To make a new spot: copy a config, change `spot`, `ranges`, and `tree`. Range
files live in `solver/ranges/`. The canonical and proxy configs expect
`user_*.txt` / `proxy_*.txt` charts, which are not distributed — put your own
files at those names. **Wrong ranges = wrong output.**

### Config schema (essentials)

```json
{
  "name": "unique_name",
  "spot": {
    "board": "Kd,Qc,6h",
    "pot_bb": 26.5,
    "effective_stack_bb": 100.0,
    "hero": {"position": "IP", "hand": "KcQs", "node_path": ["CHECK"]}
  },
  "ranges": {"ip": "ranges/btn_vs_bb_3bet_call.txt",
             "oop": "ranges/bb_3bet_vs_btn.txt"},
  "tree": {"bet_sizes": {
      "ip":  {"flop": {"bet": [33,75], "raise": [60]},
              "turn": {"bet": [50,75], "raise": [60]},
              "river":{"bet": [50,75], "raise": [60]}},
      "oop": { ...same shape... }
    },
    "allin_threshold": 0.67},
  "solver": {"threads": 20, "max_iteration": 100, "accuracy": 1.0,
             "print_interval": 20, "dump_rounds": 2, "use_isomorphism": 1}
}
```

- `IP` is player 0, `OOP` is player 1. The root is OOP, so an IP hero normally
  wants `node_path: ["CHECK"]` (OOP checks first). Use `[]` for an OOP hero.
- `pot_bb` is the **total** postflop pot including dead antes/blinds.
  `effective_stack_bb` is the total effective stack at the start of the street.
  TexasSolver's `set_effective_stack` takes *remaining behind*; the wrapper does
  `remaining = effective_stack_bb - pot_bb/2`. TexasSolver also treats the pot as
  symmetric contributions, so dead money makes the remaining stacks off by
  `(pot - 2*matched_contribution)/2` (≈2.25bb in the canonical spot). Documented,
  not hidden.
- `bet_sizes` are **percent of pot**. `allin` is always enabled because the console
  CLI has no way to disable it; `allin_threshold` filters tiny all-ins.
- `raise_limit` is fixed at 4 by the console CLI.

### Standing size tree (project default)

Start new spots from `configs/_standing_template.json`:

| Street | Bet sizes (% pot) | Raise |
|---|---|---|
| Flop | 33 / 66 / 125 | 60 |
| Turn | 33 / 75 / 125 | 60 |
| River | 33 / 75 / 125 | 60 |

---

## 4. Output contract

One JSON per spot in `out/<name>.json`:

```json
{
  "schema_version": "1.0",
  "spot": { ...copied from config... },
  "solver": {
    "solver": "TexasSolver v0.2.0 console (patched: per-action EV dump)",
    "device": "CPU (OpenMP)",
    "threads": 20, "iterations_run": 81,
    "exploitability_pct": 0.699, "solve_seconds": 60.7,
    "raw_tree": ".../solver/work/<name>/raw_tree.json"
  },
  "node": {"path": ["CHECK"], "position": "IP",
           "actions": ["CHECK", "BET 9.000000", "BET 20.000000"]},
  "hero": {
    "hand": "KcQs",
    "matched_combos": ["KcQs"],
    "ev_basis": "big blinds, measured at this decision node (pot is winnable); solver net EV + 13.25bb committed",
    "actions": [
      {"action": "CHECK", "raw": "CHECK", "frequency": 0.010,
       "ev_bb": 38.264, "net_ev_bb": 25.014},
      {"action": "BET", "raw": "BET 9.000000", "amount_bb": 9.0,
       "size_pct_pot": 34.0, "frequency": 0.968,
       "ev_bb": 38.598, "net_ev_bb": 25.348},
      {"action": "BET", "raw": "BET 20.000000", "amount_bb": 20.0,
       "size_pct_pot": 75.5, "frequency": 0.022,
       "ev_bb": 38.148, "net_ev_bb": 24.898}
    ],
    "strategy_ev_bb": 38.585
  },
  "range": {"ev_bb": 17.842, "combos_used": 102,
            "method": "strategy EV averaged over the hero range ..."},
  "multiway": {"is_hu_solve": true, "villains": 1, "warning": "..."},
  "caveats": [ ... ],
  "readout": "On K♦ Q♣ 6♥, BTN (IP) with K♣Q♠ after CHECK: ..."
}
```

- Frequencies are the solver's **average strategy** (0–1), conditional on
  reaching this node.
- **EV basis:** TexasSolver's terminal payoffs are net of each player's
  commitment from the start of the postflop game
  (`payoffs[0] = {p2_commit, -p2_commit}`). The wrapper reports `ev_bb` at the
  **decision node** by adding the hero's committed amount back
  (`= 13.25bb` at the flop node), so the pot is winnable and EV is directly
  comparable to pot size. `net_ev_bb` is the solver's raw number.
- `strategy_ev_bb` = Σ frequency × EV for the hero's hand.
- `range.ev_bb` = the same, averaged across the hero range, weighted by range
  weight × combo count with board-card removal.
- `exploitability_pct` is the last value printed by the solver; lower is better
  (<1% is tight, 1–3% is usable for study, >5% is rough).
- EVs are computed with the **average** strategy (the final stats pass switches
  the solver to `getAverageStrategy()`), so they correspond to the frequencies
  shown; the stock console dump uses the current iterate and can disagree.

---

## 5. Canonical validation (BTN vs BB, 3-bet pot, KQ6, 100bb, K♣Q♠)

See `solver/out/btn_vs_bb_3bet_KQ6.json` for the full result. Summary:

<!-- RESULT_START -->
**Result** (0.70% exploitability, 81 iterations, 61s, 20 threads):

| Action | Frequency | EV at node | Net EV |
|---|---:|---:|---:|
| Check | 1.0% | 38.26 bb | 25.01 bb |
| Bet 9.0bb (34% pot) | **96.8%** | **38.60 bb** | 25.35 bb |
| Bet 20.0bb (76% pot) | 2.2% | 38.15 bb | 24.90 bb |

- Hero (K♣Q♠) strategy EV: **38.59 bb**; IP whole-range EV at this node:
  **17.84 bb** (≈67% of the 26.5bb pot).
- Readout: *"On K♦ Q♣ 6♥, BTN with K♣Q♠ after BB checks: check 1%, bet 9bb
  (34% pot) 97%, bet 20bb (76% pot) 2%."*

**Sanity checks — passed:**
- Frequencies and EVs are coherent: the 97% action is the highest-EV one, and
  the two low-frequency actions are within ~0.3–0.45bb of it.
- Across all 102 combos, every frequency row sums to 1, and the **maximum EV
  loss** from playing the mixed strategy instead of the best single action is
  **0.146bb** — below the 0.70% exploitability bound (≈0.19bb on this pot).
  The low argmax agreement (64%) is action indifference, not a mismatch.
- KQ (top two) should mostly bet for value; it does, at the small size. Checking
  1% is the pot-control remainder. QQ (top set) mixes check 75% / bet 25%,
  consistent with trapping at this depth.
- The range EV (67% of pot) reflects IP's nut advantage on KQ6: IP has all the
  QQ/66 sets and KQ two-pair combos, while the BB 3-bet range has AA/KK/AK and
  fewer nutted hands. This is not an "off" result.
- EVs sit between 0 and `pot + remaining stack` (113.5bb) and are plausible for
  top two.

**One thing to be careful about:** 97% bet-small is a *heads-up, single-size
tree* result against a specific 3-bet range. In your real 3-way+ pots, the same
hand must bet far less often and smaller; do not carry the 97% over.
<!-- RESULT_END -->

Sanity checks applied:

- **Frequency/EV coherence:** actions with materially higher EV should carry most
  of the frequency; a high-EV action with ~0% frequency indicates non-convergence.
- **Board/range logic:** KQ6 rainbow is a board where the 3-bettor has the
  overpair/nut advantage but the caller has all the sets (66) and two pair (KQ).
  Hero's KQ (top two) should be near-pure bet for value at 33%, with some checks
  for pot control at this depth.
- **EV scale:** EV should sit above the current pot share when betting is
  profitable and never exceed `pot + remaining stack`.

---

## 6. Limitations and hardware limits

1. **Heads-up only.** No free Linux multiway solver exists. In 3-way+ pots,
   treat these frequencies as an **upper bound on aggression**: halve bluffs,
   cut c-bet frequency ~15–20 points per extra opponent, size down one tier, and
   tighten calls ~5–10% equity. The JSON carries this warning explicitly.
2. **CPU only.** Stock console uses OpenMP. Larger trees cost RAM and time, not
   VRAM. The canonical tree (2 sizes/street, 4 raise levels, 3 streets) is ~tens
   of MB raw and converges in well under a minute at 1% exploitability. A 300bb,
   many-size tree can take 10+ minutes and hundreds of MB; reduce sizes or
   `dump_rounds` before assuming it is stuck.
3. **Ranges dominate accuracy.** The configs expect local `user_*.txt` /
   `proxy_*.txt` charts; none are distributed. A solve is only as good as the
   ranges you put there.
4. **Bet-size tree is an input.** The solver never evaluates an action that is
   not in the tree; "the solver checks 100%" may just mean you gave it one size.
5. **Ante/dead-money bookkeeping** is approximated as described in §3.
6. **EV patch provenance:** ported from the project's own GUI branch
   (`setEv`/`dump_evs`); the final statistics pass mirrors that branch. It is not
   part of the stock v0.2.0 console release.

---

## 7. Reproducibility notes

- Stock release SHA-256:
  `4ae5011624378786d436121fb612c807a25ff4878d5bce71b02369a3a311443c`
- Source: `bupticybee/TexasSolver`, branch `console`, commit `02c8021`.
- Build: CMake 3.28.3, g++ 13.3.0, OpenMP, no Qt, no CUDA.
- All solver invocations use `--mode holdem` and an explicit `--resource_dir`.
- Per-solve artifacts: `solver/work/<name>/{input.txt,solve.log,raw_tree.json}`.
