# poker-coach

A coaching system for PokerNow home games. It exists to learn your personal leaks:
each session's hands are reviewed blind, and the mistakes that recur become named
entries in `coaching/leaks.md` — watched, evidenced, eventually graduated. Every
session adds to that list.

Two Claude Code skills — `/poker-pipeline` and `/poker-coach` — plus the infrastructure
they run on.

**Session data is not in this repository.** `sessions/`, `hh/`, and `coaching/leaks.md`
are gitignored; a fresh clone has no hands — run the pipeline to add them.

```
sessions/session_<date>/
  raw.csv                the PokerNow export, as received
  hands.jsonl            tools/parse_pokernow.py
  phh/hand_NNNN.phh      tools/pokernow_to_phh.py   canonical PHH (TOML), PokerKit-validated
  conversion_report.json per-hand verification flags
  packets/hand_NNNN.md   tools/render_packet.py     the blinding filter
  reviews/hand_NNNN.md   tools/review_session.py + review/PROMPT.md
  stats.toml             tools/session_stats.py
```

## The pipeline

- **PHH is the record:** actions, revealed cards, finishing stacks.
- **Packets are the blinding filter:** hero's cards and the action history up to each
  decision, with no results and no other players' cards.
- **Reviews are one request per hand:** `review/PROMPT.md`, `review/tags.md`, and one
  packet — no tools, no other hands, no transcript.

## Tools

Run them with `-I`: the PokerNow export is untrusted input.

| Tool | Input → output | Notes |
|---|---|---|
| `parse_pokernow.py` | `raw.csv` → `hands.jsonl` | `--hero` is a handle *prefix* (the exporter appends a changing room suffix); writes only the outputs you name |
| `pokernow_to_phh.py` | `hands.jsonl` → `phh/` | session dir is named from hand timestamps; re-running replaces `phh/` in place. Copy `raw.csv` and `hands.jsonl` into the session dir afterwards to make it self-contained |
| `render_packet.py` | `phh/` → `packets/` | `--phh <file>` renders one to stdout |
| `review_session.py` | `packets/` → `reviews/` | resumable: a valid review is a checkpoint, so a rerun only redoes missing or invalid hands |
| `check_reviews.py` | `reviews/` → exit code | schema + tag vocabulary; `--root/--session/--quiet` |
| `session_stats.py` | `reviews/`, `phh/` → `stats.toml` | `--total`, `--compare <a> <b>` across sessions |
| `cluster.py` | all `sessions/*/reviews/` | recurring tag combinations, for the leak list |
| `audit.py` | everything | exits non-zero if any link between files is broken |

`review_session.py` has two backends with the same prompt and validation: the local
`claude` CLI (default) and any Anthropic-compatible `/v1/messages` endpoint
(`--backend gateway`, configured by `ANTHROPIC_BASE_URL` and an API key).

## Coaching

- `review/PROMPT.md` — the entire instruction a reviewer receives.
- `review/tags.md` — the tag vocabulary, defined once, referenced by the prompt.
- `review/overrides.md` — where you disagreed with a reviewer; a manual record.
- `coaching/leaks.md` — your recurring errors, written as named clusters over the tags.
  Personal and gitignored; created from `leaks.template.md`.
- `fundamentals.md` — universal poker, no opponent claims.

**`/poker-pipeline`** runs a new export through every step above; **`/poker-coach`**
walks one decision at a time and updates `coaching/leaks.md` at the end.

## Solver

A scriptable **TexasSolver v0.2.0** setup (patched console build with per-action EV
dumps). It is installed **outside this repo**, at `~/poker-solver/` — the binary, its
lookup tables, and the patched source. This repo holds the wrapper, configs, ranges and
normalized results; scratch in `solver/work/` is safe to delete. `solver/README.md` has
install, schema and EV-basis detail, and `solver/QUICKSTART.md` is the one-pager.

```bash
.venv/bin/python -I solver/scripts/solve.py solver/configs/<spot>.json
# --dry-run prints the TexasSolver input; --timeout, --out, --binary, --resource-dir
bash solver/scripts/install.sh        # rebuild + reinstall (POKER_SOLVER_HOME relocates)
```

**Solving is manual, and heads-up only.** TexasSolver's tree is hard-wired to two
players, so it cannot answer a multiway pot — which is most home-game pots. Treat HU
frequencies as an upper bound on aggression in 3-way+ pots. Accuracy is dominated by
the ranges and by the bet sizes in the tree — the solver never evaluates an action it
was not given.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install pokerkit treys
cp coaching/leaks.template.md coaching/leaks.md
```

Reviewer (one of): `claude` on `PATH` plus a model (`--model`), or `--backend gateway`
against an Anthropic-compatible endpoint, which requires `ANTHROPIC_BASE_URL` and
`ANTHROPIC_API_KEY`. Solver: see above, plus `TEXASSOLVER_BIN` /
`TEXASSOLVER_RESOURCES` if `~/poker-solver/` moved.

## Verification

```bash
.venv/bin/python -I tools/audit.py
```

One `ok` line per check, then `AUDIT PASSED`; any broken link exits non-zero.

## License

MIT, except `solver/scripts/texassolver-ev.patch`, which is AGPL-3.0 because it
modifies TexasSolver. See `LICENSE` and `solver/scripts/LICENSE-AGPL-3.0`.
