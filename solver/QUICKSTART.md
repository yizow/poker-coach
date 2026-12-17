# Solver quickstart (one page)

## Run a spot

```bash
cd <repo-root>
python3 solver/scripts/solve.py solver/configs/btn_vs_bb_3bet_KQ6.json
# -> prints a readout, writes solver/out/btn_vs_bb_3bet_KQ6.json
```

## Add a spot

1. Copy `solver/configs/btn_vs_bb_3bet_KQ6.json` (or `depth200_KQ6.json` /
   `depth300_KQ6.json` for deep-stack spots).
2. Edit `spot` (board, `pot_bb`, `effective_stack_bb`, hero hand/position) and
   `tree.bet_sizes` (percent of pot per street, per player).
3. Point `ranges.ip` / `ranges.oop` at files in `solver/ranges/` (the canonical
   configs already use your `user_*.txt` charts).
4. Run it. Use `--dry-run` first to see the generated solver input.
5. For an IP hero, `node_path: ["CHECK"]` means "after OOP checks".
   Use `[]` for an OOP hero.

## Read the output

- `hero.actions[]` — each action: `frequency` (0–1) and `ev_bb`.
- `hero.strategy_ev_bb` — EV of the solver's mixed strategy for that hand.
- `range.ev_bb` — range-weighted EV at that node.
- EVs are measured **at the decision node** (pot winnable); `net_ev_bb` is the
  solver's raw net-of-commitment number.
- `solver.exploitability_pct` — solve quality (<1% tight, 1–3% OK, >5% rough).
- `readout` — one-paragraph English summary.
- `multiway.warning` — always check: the solve is heads-up only.

## Rebuild / reinstall

```bash
bash solver/scripts/install.sh
```

## Known limits

- **HU only.** TexasSolver cannot solve 3-way+ pots. Multiway frequencies here
  are an upper bound on aggression.
- **CPU only.** The CUDA edition is Windows-only.
- **Ranges are placeholders.** Replace `solver/ranges/*.txt` with your charts.
- **Bet sizes are fixed before solving.** Anything not in the tree is not
  evaluated.

Full details: `solver/README.md`.
