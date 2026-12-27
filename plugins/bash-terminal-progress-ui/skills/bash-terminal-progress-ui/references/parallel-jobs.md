# Several jobs at once: redraw a block in place

Uses `ESC`, `FRAMES`, `LOG`, `term_cols`, `cols_of`, `cut_cols` and `last_line` from `SKILL.md`.

Each job runs in a background subshell with its output in its own log and reports through files:

```bash
TMP="$(mktemp -d)"; J_NAMES=(); J_T0=()
job() { # job NAME LABEL FUNCTION...
  local name="$1" jd="$TMP/job.$1"; echo "$2" > "$jd.label"; : > "$jd.log"; rm -f "$jd.rc"; shift 2
  ( trap - EXIT INT TERM
    exec >>"$jd.log" 2>&1 </dev/null        # never read the terminal from a job
    set +e; ( set -e; "$@" ); echo "$?" > "$jd.rc" ) &
  J_NAMES+=("$name"); J_T0+=("$SECONDS")
  [ "${SERIAL:-0}" != 1 ] || jobs_wait       # little memory: one at a time. Not "&&": under set -e the script would end here
}
jobs_draw() {
  local i jd lab w
  for i in "${!J_NAMES[@]}"; do
    jd="$TMP/job.${J_NAMES[$i]}"; lab="$(cat "$jd.label")"
    if [ -f "$jd.rc" ]; then
      [ -f "$jd.time" ] || echo "$((SECONDS - J_T0[i]))" > "$jd.time"
      printf '\r%s[K  %s %s (%ss)\n' "$ESC" "$([ "$(cat "$jd.rc")" = 0 ] && echo ✓ || echo !)" "$lab" "$(cat "$jd.time")" >&3
    else
      cols_of "$lab"; w=$((COLS - WIDTH - 14)); [ "$w" -gt 0 ] || w=0
      cut_cols "$(last_line "$jd.log")" "$w"
      printf '\r%s[K  %s %s %ss  %s\n' "$ESC" "${FRAMES[$((TICK % ${#FRAMES[@]}))]}" "$lab" \
        "$((SECONDS - J_T0[i]))" "$CUT" >&3
    fi
  done
}
jobs_wait() {
  local n=${#J_NAMES[@]} left i; [ "$n" -gt 0 ] || return 0
  TICK=0; printf '%s[?25l' "$ESC" >&3; jobs_draw
  while :; do
    left=0; for i in "${!J_NAMES[@]}"; do [ -f "$TMP/job.${J_NAMES[$i]}.rc" ] || left=$((left + 1)); done
    [ $((TICK % 5)) = 0 ] && term_cols
    printf '%s[%dA' "$ESC" "$n" >&3; jobs_draw   # back to the top of the block, draw exactly n lines
    [ "$left" -gt 0 ] || break
    TICK=$((TICK + 1)); sleep 0.2
  done
  wait; printf '%s[?25h' "$ESC" >&3
  for i in "${!J_NAMES[@]}"; do cat "$TMP/job.${J_NAMES[$i]}.log"; done   # into the main log
  J_NAMES=(); J_T0=()
}
```

The block must always be exactly n physical lines: that is what makes `ESC[nA` land on its first line.

A prompt inside a job hangs unseen behind the spinner, so every job has `</dev/null`; for git also `GIT_TERMINAL_PROMPT=0`.
