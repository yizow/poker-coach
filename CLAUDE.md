# poker

Coaching system for a live home game. Every session is one directory:

```
sessions/session_<date>/
  raw.csv                        the PokerNow export, as received
  hands.jsonl                    tools/parse_pokernow.py
  phh/hand_NNNN.phh              tools/pokernow_to_phh.py
  conversion_report.json
  packets/hand_NNNN.md           tools/render_packet.py  (the blinding filter)
  reviews/hand_NNNN.md           tools/review_session.py, review/PROMPT.md
  stats.toml                     tools/session_stats.py
```

`tools/cluster.py` reads every `sessions/*/reviews/`; `tools/audit.py` checks
every link between these files. The two skills are `.claude/skills/poker-pipeline`
and `.claude/skills/poker-coach`.

## Solver

TexasSolver is installed outside this repo, at `~/poker-solver/` — the binary, 85M
of lookup tables, and the patched source. `POKER_SOLVER_HOME` relocates it.

```bash
.venv/bin/python -I solver/scripts/solve.py solver/configs/<spot>.json
```

Spot configs live in `solver/configs/`; normalized results in `solver/out/`;
per-solve scratch lands in `solver/work/` and is safe to delete. Solving is manual
and **heads-up only** — it cannot answer a multiway pot, which is most of this game.

Copy `solver/configs/_standing_template.json` for a new spot; raise
`effective_stack_bb` for deep-stack work.
The KQ test spot (KcQs on KdQc6h) is two pair, so it does not test a one-pair
commitment question; build an AA/AK spot for that.
