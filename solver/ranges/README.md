# Ranges

The four `btn_*` / `bb_*` files are baseline, hand-built placeholder charts
(linear BB 3-bets, condensed BTN flats, wide BB flats). They are not copied from
a proprietary chart.

**They are placeholders.** Solver output is only as good as these inputs.
`solver/configs/` expects `user_*.txt` and `proxy_*.txt` charts, which are
personal and not distributed — put your own files at those names before running
a config.

Format:
- One or more comma-separated tokens per line; `#` starts a comment.
- `AA` = pair, `AKs` = suited, `AKo` = offsuit, `AK` = both, `KcQs` = exact combo.
- Optional weight: `KQo:0.5`, `AK:0.25`.
- Board-blocked combos are removed automatically by the wrapper and by TexasSolver.
- `IP` is player 0 (the in-position player), `OOP` is player 1.

Filenames the configs reference:

```
user_btn_open.txt              BTN open
user_bb_vs_btn_3bet.txt        BB 3-bet vs BTN
user_bb_call_vs_btn.txt        BB flat vs BTN
user_btn_vs_bb_3bet_call.txt   BTN call vs BB 3-bet
user_btn_vs_bb_3bet_4bet.txt   BTN 4-bet vs BB 3-bet
proxy_*.txt                    population approximations used by the proxy configs
```

Multiway note: these are heads-up ranges. A real 3-way pot needs the overcaller's
range too, which this solver cannot model. See the `multiway` block in any output.
