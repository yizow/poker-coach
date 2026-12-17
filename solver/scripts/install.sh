#!/usr/bin/env bash
# Build and install the patched TexasSolver console binary.
# The patch adds per-action EV dumps to the stock v0.2.0 console build.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
home="${POKER_SOLVER_HOME:-$HOME/poker-solver}"
src="$home/src"
dst="$home"

if [[ ! -d "$src" ]]; then
  echo "error: patched source not found at $src" >&2
  echo "       The build is reproducible from the 'console' branch of" >&2
  echo "       https://github.com/bupticybee/TexasSolver with the EV patch;" >&2
  echo "       see solver/README.md." >&2
  exit 1
fi

echo "== configure =="
cmake -S "$src" -B "$src/build" -DCMAKE_BUILD_TYPE=Release

echo "== build (using $(nproc) cores) =="
cmake --build "$src/build" -j"$(nproc)" --target console_solver

echo "== install to $dst =="
mkdir -p "$dst"
install -m 0755 "$src/build/console_solver" "$dst/console_solver"
rm -rf "$dst/resources"
cp -r "$src/resources" "$dst/resources"

echo "== verify =="
test -x "$dst/console_solver"
test -f "$dst/resources/compairer/card5_dic_sorted.txt"
echo "installed: $dst/console_solver"
echo "resources: $dst/resources"
