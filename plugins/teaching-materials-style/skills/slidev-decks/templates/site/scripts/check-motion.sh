#!/usr/bin/env bash
# Typecheck and build the Motion Canvas animations (motion/ here or in the folder above), copy them to public/motion/ (where the decks embed them),
# then run check_motion.py on every scene of motion/src/project.ts, once on the player page and
# once embedded (?embed=1): text outside the canvas, overflowing its box, overlapping, under 24 px, console errors.
# Usage: scripts/check-motion.sh            every scene; CI runs this before check-all.sh
#        scripts/check-motion.sh scene ...  these scenes (names as in motion/src/scenes/<name>.tsx)
# Env:
#        OUT    output folder (default: ~/.cache/slides-check/<folder>, private to you); one report per scene and mode there
#        PORT   port of the preview server (default: 4280)
#        PY     Python with Playwright (default: uv run --no-project --with playwright python)
#        SHOTS  set to 1 to save a screenshot of every step in $OUT/motion-shots-<scene>-<mode>/
# Needs `npm ci` in motion/ first. Exit 1 if motion/ does not typecheck, does not build, or any scene has problems.
set -u
cd "$(dirname "$0")/.."
slides=$PWD motion=
for d in motion ../motion; do [ -f "$d/package.json" ] && { motion=$(cd "$d" && pwd); break; }; done
[ -n "$motion" ] || { echo "there is no motion/ here or in the folder above"; exit 2; }
repo=$(basename "$(git rev-parse --show-toplevel 2>/dev/null || pwd)")
OUT=${OUT:-${XDG_CACHE_HOME:-$HOME/.cache}/slides-check/$repo}
mkdir -p "$OUT" && chmod 700 "$OUT"
[ -O "$OUT" ] || { echo "$OUT is not owned by you; refusing to use it"; exit 2; }
PY=${PY:-uv run --no-project --with playwright python}; PORT=${PORT:-4280}

# The scenes of the project: the names imported with ?scene, in the order of `scenes: [...]`. None found is a failure.
mapfile -t every < <(node -e '
  const src = require("fs").readFileSync(process.argv[1], "utf8")
  const names = Object.fromEntries([...src.matchAll(/import\s+(\w+)\s+from\s+["\x27]\.\/scenes\/([\w-]+)\?scene["\x27]/g)].map((m) => [m[1], m[2]]))
  const list = src.match(/scenes\s*:\s*\[([^\]]*)\]/)?.[1].split(",").map((s) => s.trim()).filter(Boolean) ?? []
  for (const id of list) { if (!names[id]) { console.error(`project.ts: scene ${id} is not imported with ?scene`); process.exit(1) } console.log(names[id]) }
' "$motion/src/project.ts") || exit 2
[ ${#every[@]} -gt 0 ] || { echo "no scene found in motion/src/project.ts"; exit 2; }
if [ $# -gt 0 ]; then scenes=("$@"); else scenes=("${every[@]}"); fi
for s in "${scenes[@]}"; do [[ " ${every[*]} " == *" $s "* ]] || { echo "no scene $s in motion/src/project.ts (there are: ${every[*]})"; exit 2; }; done

bad=0
echo "typecheck motion/"
(cd "$motion" && npx tsc --noEmit -p .) || { echo "motion/ does not typecheck (above): nothing was built."; exit 1; }
echo "build motion/"
(cd "$motion" && npm run build >"$OUT/motion.build" 2>&1) || { tail -20 "$OUT/motion.build"; echo "motion/ build failed (see $OUT/motion.build)"; exit 1; }
rm -rf "$slides/public/motion" && mkdir -p "$slides/public" && cp -r "$motion/dist" "$slides/public/motion" || exit 2

pid=
trap 'trap - EXIT; [ -z "$pid" ] || { kill $pid 2>/dev/null; wait $pid 2>/dev/null; }; exit $bad' EXIT
trap 'bad=130; exit' INT TERM
NO_COLOR=1 node "$motion/node_modules/.bin/vite" preview --outDir "$motion/dist" --port "$PORT" --strictPort >"$OUT/motion.serve" 2>&1 &
pid=$!
# Wait for this server's own line, not for an answer on the port: another server there would show something else.
for _ in {1..150}; do
  grep -q "Local:.*localhost:.*$PORT" "$OUT/motion.serve" && break
  kill -0 $pid 2>/dev/null || break
  sleep 0.2
done
if ! kill -0 $pid 2>/dev/null || ! grep -q "Local:.*localhost:.*$PORT" "$OUT/motion.serve"; then
  echo "the motion preview server did not start:"; tail -5 "$OUT/motion.serve"; bad=1; exit
fi
for s in "${scenes[@]}"; do
  for mode in plain embed; do
    url=http://localhost:$PORT/; [ $mode = embed ] && url+='?embed=1'
    SECONDS=0
    $PY scripts/check_motion.py "$url" --scene "$s" ${SHOTS:+--shots "$OUT/motion-shots-$s-$mode"} >"$OUT/motion-$s-$mode.txt" 2>&1
    code=$?
    # The summary line of the checker; its last line when it ended without one (a crash shows there).
    res=$(grep -E '^[0-9]+ problem\(s\):|^all steps clean' "$OUT/motion-$s-$mode.txt" | tail -1)
    echo "$s ($mode): ${res:-$(tail -1 "$OUT/motion-$s-$mode.txt")} ($SECONDS s)"
    [ $code = 0 ] || { grep -E '^  ' "$OUT/motion-$s-$mode.txt" | head -10; echo "$s ($mode): failed (see $OUT/motion-$s-$mode.txt)"; bad=1; }
  done
done
exit $bad
