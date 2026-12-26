#!/bin/bash
# Every test script, with a made-up owner (tests/config.json) and its own data folder: nothing of yours is touched.
# Usage: tests/run.sh [name ...]     e.g. tests/run.sh test_where
LIVE=""
cd "$(dirname "$0")/../server" || exit 1
export KARU_CONFIG="${KARU_CONFIG:-$PWD/../tests/config.json}"
PY="${PYTHON:-../venv/bin/python}"; [ -x "$PY" ] || PY=python3; export PY
one() {
  n=$(basename "$1" .py)
  if out=$(timeout 300 "$PY" "$1" 2>&1); then echo "ok    $n"
  else echo "FAIL  $n"$'\n'"$(grep -E '^ *(FAIL|[A-Za-z.]*Error:)' <<<"$out" | head -6 | sed 's/^/        /')"; return 1; fi
}
export -f one
list=()
for t in test_*.py; do
  n=$(basename "$t" .py)
  if [ $# -gt 0 ]; then [[ " $* " == *" $n "* ]] && list+=("$t")
  elif [[ $LIVE == *" $n "* ]]; then echo "skip  $n (needs your music server)"
  else list+=("$t"); fi
done
printf '%s\n' "${list[@]}" | xargs -P "$(nproc)" -I{} bash -c 'one {}'
