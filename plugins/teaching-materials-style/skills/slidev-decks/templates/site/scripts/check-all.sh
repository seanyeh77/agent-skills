#!/usr/bin/env bash
# Compare the decks with their ledgers (FACTS-<deck>.json), then build each deck and run check_slides.py on it.
# Usage: scripts/check-all.sh                    every deck; CI runs this
#        scripts/check-all.sh deck ...           these decks (deck = file name without .md)
#        scripts/check-all.sh --changed [BASE]   the decks changed against BASE (default: origin/main); every deck after a
#                                                change in a shared file (scripts/decks.mjs)
# Env:   CHROME   Chrome/Chromium binary (optional)   OUT  output folder (default: ~/.cache/slides-check/<folder>, private to you)
#        SHOTS    set to 1 to save a screenshot of every slide and click in $OUT/shots-<deck>/
#        JOBS     decks checked at the same time (default: 4, at most one per CPU; each takes about 600 MB of memory)
#        PORT     first port of the preview servers (default: 4290; one port per job)
#        PY       Python with Playwright (default: uv run --no-project --with playwright python)
# Exit 1 if any deck has problems. The comparison with the ledgers needs no browser; when it fails, nothing is built.
# OUTLINE-<deck>.md stands here or in the folder above. Needs bash 5.1. With animations, run scripts/check-motion.sh first.
set -u
cd "$(dirname "$0")/.."
repo=$(basename "$(git rev-parse --show-toplevel 2>/dev/null || pwd)")
OUT=${OUT:-${XDG_CACHE_HOME:-$HOME/.cache}/slides-check/$repo}
mkdir -p "$OUT" && chmod 700 "$OUT"
[ -O "$OUT" ] || { echo "$OUT is not owned by you; refusing to use it"; exit 2; }
mapfile -t every < <(node scripts/decks.mjs)
[ ${#every[@]} -gt 0 ] || { echo "no deck found (node scripts/decks.mjs)"; exit 2; }
named=()
case ${1:-} in
  '') decks=("${every[@]}") ;;
  --changed)
    [ $# -le 2 ] || { echo "--changed takes one revision"; exit 2; }
    list=$(node scripts/decks.mjs changed "${2:-origin/main}") || { echo "cannot compare with ${2:-origin/main}"; exit 2; }
    [ -n "$list" ] || { echo "no deck changed against ${2:-origin/main}"; exit 0; }
    mapfile -t decks <<<"$list"; named=("${decks[@]}") ;;
  -*) echo "unknown option $1 (usage: check-all.sh [--changed [BASE] | deck ...])"; exit 2 ;;
  *) decks=("$@"); named=("$@") ;;
esac
for d in "${decks[@]}"; do [ -f "$d.md" ] || { echo "there is no $d.md"; exit 2; }; done
python3 scripts/check_facts.py . ${named[@]+"${named[@]}"} || { echo "The slides do not cover their ledgers (above): nothing was built."; exit 1; }
cpus=$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2)
PORT=${PORT:-4290}; JOBS=${JOBS:-$((cpus < 4 ? cpus : 4))}; bad=0; PY=${PY:-uv run --no-project --with playwright python}
[[ $JOBS =~ ^[1-9][0-9]*$ ]] || { echo "JOBS must be a number from 1"; exit 2; }
RUN=$(mktemp -d)
# Stop the servers and checks this run started, also when it is interrupted.
trap 'trap - EXIT; kill $(jobs -p) 2>/dev/null; wait; rm -rf "$RUN"; exit $bad' EXIT
trap 'bad=130; exit' INT TERM
outline() { [ -f "OUTLINE-$1.md" ] && echo "OUTLINE-$1.md" || echo "../OUTLINE-$1.md"; }

# check <deck> <port>: serve one built deck and check it; the exit code goes to $RUN/<deck>.
# Runs in a subshell. pid and child are not local: the EXIT trap still needs them after the function has ended.
check() {
  pid= child=
  trap 'kill $pid $child 2>/dev/null; wait' EXIT
  trap 'exit 130' INT TERM
  # NO_COLOR: with CI set, vite colors its output, and the line looked for below would not match.
  NO_COLOR=1 node node_modules/.bin/vite preview --bypass-lock --outDir "$OUT/$1" --port "$2" --strictPort >"$OUT/$1.serve" 2>&1 &
  pid=$!
  # Wait for this server's own line, not for an answer on the port: another server there would show a wrong deck.
  for _ in {1..150}; do
    grep -q "Local:.*localhost:.*$2" "$OUT/$1.serve" && break
    kill -0 $pid 2>/dev/null || break
    sleep 0.2
  done
  if ! kill -0 $pid 2>/dev/null || ! grep -q "Local:.*localhost:.*$2" "$OUT/$1.serve"; then
    echo "$1: the preview server did not start:"; tail -5 "$OUT/$1.serve"; exit 1
  fi
  $PY scripts/check_slides.py "http://localhost:$2/" $([ -f "$(outline "$1")" ] && echo --outline "$(outline "$1")") ${CHROME:+--chrome "$CHROME"} ${SHOTS:+--shots "$OUT/shots-$1"} >"$OUT/$1.txt" 2>&1 &
  child=$!
  wait $child; local code=$?
  echo "$1: $(grep -m1 '^could not check' "$OUT/$1.txt" || tail -1 "$OUT/$1.txt") ($SECONDS s)"
  echo $code >"$RUN/$1"
}

# Builds take a few seconds each and share files, so they run one after another.
built=()
for d in "${decks[@]}"; do
  rm -f "$OUT/$d.txt"
  if npx slidev build "$d.md" --base ./ --out "$OUT/$d" >"$OUT/$d.build" 2>&1; then built+=("$d")
  else echo "$d: build failed (see $OUT/$d.build)"; bad=1; fi
done
# The decks with the most slides first, so that no long one is left running alone at the end.
mapfile -t built < <(for d in "${built[@]}"; do echo "$(grep -cE '^\| *[0-9]+ ' "$(outline "$d")") $d"; done | sort -rn | cut -d' ' -f2)
declare -A port_of
free=(); for ((i = 0; i < JOBS; i++)); do free+=($((PORT + i))); done
for d in "${built[@]}"; do
  if [ ${#free[@]} -eq 0 ]; then
    wait -n -p done_pid; free+=("${port_of[$done_pid]}")
  fi
  port=${free[0]}; free=("${free[@]:1}")
  (SECONDS=0; check "$d" "$port") & port_of[$!]=$port
done
wait
# A deck without a result counts as a failure.
for d in "${built[@]}"; do
  [ "$(cat "$RUN/$d" 2>/dev/null)" = 0 ] || { echo "$d: failed (see $OUT/$d.txt)"; bad=1; }
done
exit $bad
