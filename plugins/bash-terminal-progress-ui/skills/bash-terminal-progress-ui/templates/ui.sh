#!/usr/bin/env bash
# Terminal UI for bash 3.2 and later: header, result lines, spinner, parallel jobs, menus, questions.
# Source it, or paste it from >>> to <<< into a script that is run as "curl ... | bash". Then: ui_start NAME DESCRIPTION [FACTS].
# Try it: bash ui.sh demo

# >>> bash-terminal-progress-ui ui.sh (keep this line and the last one: check_terminal.py compares what is between them)
ESC=$'\033'; UI=0; HAS_TTY=0; COLS=80; UI_STTY=""; LOG=/dev/null
J_NAMES=(); J_T0=(); J_BAD=0; J_DRAWN=0; UI_TMP=""; UI_INT=""; M_DONE=0; M_HELD=""; WIDE=1

# ---- start and end ----
ui_start() { # ui_start NAME DESCRIPTION [FACTS]: header on the screen, everything that commands print in the log
  if { : </dev/tty; } 2>/dev/null; then HAS_TTY=1; UI_STTY="$(stty -g </dev/tty 2>/dev/null || true)"; fi
  # stdin may be the script itself, so it does not count; UI_PLAIN=1 forces plain text
  if [ "$HAS_TTY" = 1 ] && [ -t 1 ] && [ -z "${CI:-}" ] && [ "${TERM:-dumb}" != dumb ] && [ "${UI_PLAIN:-0}" != 1 ]; then UI=1; fi
  B=""; D=""; G=""; Y=""; R=""; C=""; N=""
  if [ "$UI" = 1 ] && [ -z "${NO_COLOR:-}" ]; then
    B="${ESC}[1m"; D="${ESC}[2m"; G="${ESC}[32m"; Y="${ESC}[33m"; R="${ESC}[31m"; C="${ESC}[36m"; N="${ESC}[0m"
  fi
  case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in
    *[Uu][Tt][Ff]*8*) S_OK="✓"; S_BAD="✗"; S_WARN="!"; S_DOT="·"; S_ON="◉"; S_OFF="○"; S_NO="·"; S_BAR="┃"; S_ELL="…"; S_MOVE="↑↓"; WIDE=2
      FRAMES=(⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏) ;;
    *) S_OK="ok"; S_BAD="xx"; S_WARN="!"; S_DOT="-"; S_ON="[x]"; S_OFF="[ ]"; S_NO=" - "; S_BAR="|"; S_ELL="..."; S_MOVE="Up/Down"
      FRAMES=('|' '/' '-' '\') ;;
  esac
  LOG="${XDG_STATE_HOME:-$HOME/.local/state}/$1/run.log"; mkdir -p "${LOG%/*}"
  if [ -s "$LOG" ]; then mv -f "$LOG" "$LOG.1" 2>/dev/null || true; fi; : > "$LOG"   # why the last run failed is still there after a new one; another start may move it first
  UI_TMP="$(mktemp -d)"
  exec 3>&1 4>&2                       # the screen
  [ "$UI" = 0 ] || exec >>"$LOG" 2>&1  # what commands print
  trap ui_end EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 131' QUIT; trap 'exit 129' HUP
  [ "$UI" = 1 ] || return 0
  term_cols
  cut_cols "$2" $((COLS - ${#1} - 5)); printf '\n  %s%s%s  %s%s%s\n' "$B" "$1" "$N" "$D" "$CUT" "$N" >&3
  if [ -n "${3:-}" ]; then cut_cols "$3" $((COLS - 3)); printf '  %s%s%s\n' "$D" "$CUT" "$N" >&3; fi
  printf '\n' >&3
}
ui_end() { # at every end: no step goes on, the cursor and the keys as they were
  local j
  trap '' INT USR1; [ -z "$UI_INT" ] || kill "$UI_INT" 2>/dev/null || true
  for j in ${J_NAMES[@]+"${J_NAMES[@]}"}; do
    [ -f "$UI_TMP/job.$j.rc" ] || kill $(tree "$(cat "$UI_TMP/job.$j.pid")") 2>/dev/null || true
    cat "$UI_TMP/job.$j.log" 2>/dev/null || true
  done
  if [ "$UI" = 1 ]; then
    printf '%s[?25h' "$ESC" >&3
    [ ${#J_NAMES[@]} = 0 ] || drop_keys 2>/dev/null || true
    keys_off 2>/dev/null || true
  fi
  rm -rf "${UI_TMP:?}"
}
# bash loses a Ctrl+C now and then, or hangs with a busy processor, when it comes while bash waits for a command such as the many
# that draw the steps (5.2: 5 of 920). So a process that does nothing else takes it then and sends USR1, which has no such trouble.
int_away() {
  if [ "$BASH_SUBSHELL" != 0 ] || [ -n "$UI_INT" ]; then return 0; fi
  rm -f "$UI_TMP/int.ready" "$UI_TMP/int.mine"; trap -p INT USR1 > "$UI_TMP/int.traps"
  trap 'int_back; kill -INT "$$"' USR1
  ( trap - EXIT TERM QUIT HUP USR1; trap 'kill "$!"; [ ! -f "$UI_TMP/int.mine" ] || { kill -USR1 "$$"; exit 0; }' INT; trap 'kill "$!"; exit 0' TERM QUIT HUP
    sleep 1 & trap -p INT > "$UI_TMP/int.ready"   # empty in bash 3.2, where a background process cannot take it: all stays as it was
    while kill -0 "$$"; do wait "$!"; sleep 1 & done ) >/dev/null 2>&1 </dev/null 3>&- 4>&- &
  UI_INT="$!"
}
int_back() { # the traps as they were; INT first, so that no Ctrl+C falls between
  local pid="$UI_INT" i=0; [ -n "$pid" ] || return 0
  # A signal that comes before the process has its traps is lost, and the wait below would never end (steps that end at once)
  while [ ! -e "$UI_TMP/int.ready" ] && [ "$i" -lt 100 ]; do i=$((i + 1)); sleep 0.02; done
  UI_INT=""; trap - INT; . "$UI_TMP/int.traps"; trap : USR1
  kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true
  trap - USR1; . "$UI_TMP/int.traps"
}
procs() { # PID PARENT GROUP FOREGROUND-GROUP of every process; from /proc first: small images have no ps
  if [ -r /proc/self/stat ]; then
    cat /proc/[0-9]*/stat 2>/dev/null | sed 's/^\([0-9]*\) (.*) [A-Za-z] /\1 /' | awk '{ print $1, $2, $3, $6 }' || true
  else ps -A -o pid= -o ppid= -o pgid= -o tpgid= 2>/dev/null || true; fi
}
tree() { # tree PID: it and everything it started, parents first. A job ignores Ctrl+C, and kill does not reach its children
  procs | awk -v top="$1" '{ kids[$2] = kids[$2] " " $1 }
    function show(p, a, n, i) { print p; n = split(kids[p], a, " "); for (i = 1; i <= n; i++) show(a[i]) }
    END { show(top) }'
}
foreground() { # a background program that changes the terminal is stopped by the system
  procs | awk -v me="$$" '$1 == me { behind = ($3 != $4) } END { exit behind }'
}
keys_on() { # typed keys are not shown, and Ctrl+Z does nothing: a stopped menu would leave the shell without cursor and echo
  M_HELD=""; foreground || return 0
  # -icanon too: Ghostty takes line mode without echo for a password question and draws a lock at the cursor
  stty -echo -icanon min 1 time 0 susp undef </dev/tty; stty dsusp undef </dev/tty 2>/dev/null || true   # dsusp: Ctrl+Y on macOS
}
drop_keys() { # keys pressed while steps ran would answer the next question, or go to the shell
  foreground || return 0
  stty -icanon min 0 time 0 </dev/tty; cat </dev/tty >/dev/null
}
keys_off() { if [ -n "$UI_STTY" ] && foreground; then stty "$UI_STTY" </dev/tty; fi; }

# ---- width: counted in columns, measured again while drawing ----
term_cols() {
  local c=""; [ "$HAS_TTY" = 0 ] || c="$(stty size </dev/tty 2>/dev/null | awk '{print $2}')"
  case "$c" in ''|*[!0-9]*) ;; *) [ "$c" -le 20 ] || COLS="$c" ;; esac
}
cols_of() { # cols_of TEXT -> WIDTH; every non-ASCII character counts as 2 (without UTF-8: every byte as 1), so never too few
  local a="${1//[![:ascii:]]/}"; WIDTH=$((${#a} + WIDE * (${#1} - ${#a})))
}
cut_cols() { # cut_cols TEXT COLUMNS -> CUT (a variable: no subshell per frame)
  local s="$1" i=0 w=0 c=""
  cols_of "$s"; if [ "$WIDTH" -le "$2" ]; then CUT="$s"; return 0; fi
  CUT=""
  while [ "$i" -lt "${#s}" ]; do
    c="${s:$i:1}"; case "$c" in [[:ascii:]]) w=$((w + 1)) ;; *) w=$((w + WIDE)) ;; esac
    [ "$w" -le "$2" ] || break
    CUT="$CUT$c"; i=$((i + 1))
  done
  if [ "$WIDE" = 1 ]; then   # characters are bytes here: do not leave a part of a UTF-8 one
    case "$c" in [$'\200'-$'\277'])
      while :; do case "$CUT" in *[$'\200'-$'\277']) CUT="${CUT%?}" ;; *) break ;; esac; done; CUT="${CUT%?}" ;;
    esac
  fi
}
last_line() { # last_line FILE: its last line without control sequences, which could clear the screen
  tail -n 1 "$1" 2>/dev/null | sed "s/${ESC}\[[0-9;?]*[A-Za-z]//g" | tr '\t' ' ' | tr -d '\000-\010\013-\037\177'
}

# ---- lines ----
section() { if [ "$UI" = 1 ]; then printf '\n  %s%s%s\n' "$B" "$1" "$N" >&3; else printf '%s:\n' "$1"; fi; }
row()  { if [ "$UI" = 1 ]; then printf '    %s\n' "$*" >&3; else printf '   %s\n' "$*"; fi; }
note() { if [ "$UI" = 1 ]; then printf '    %s%s%s\n' "$D" "$*" "$N" >&3; else printf '   %s\n' "$*"; fi; }
info() { if [ "$UI" = 1 ]; then printf '  %s%s%s %s\n' "$C" "$S_DOT" "$N" "$*" >&3; else printf '==> %s\n' "$*"; fi; }
ok()   { if [ "$UI" = 1 ]; then printf '  %s%s%s %s\n' "$G" "$S_OK" "$N" "$*" >&3; else printf 'ok %s\n' "$*"; fi; }
warn() { if [ "$UI" = 1 ]; then printf '  %s%s%s %s\n' "$Y" "$S_WARN" "$N" "$*" >&4; else printf '!! %s\n' "$*" >&2; fi; }
die() {
  if [ "$UI" = 1 ]; then
    printf '\r%s[K\n  %s%s%s %s\n    %sfull log: %s%s\n' "$ESC" "$R" "$S_BAD" "$N" "$*" "$D" "$LOG" "$N" >&4
  else printf 'xx %s\n' "$*" >&2; fi
  exit 1
}

# ---- steps: run LABEL COMMAND... for one; job NAME LABEL COMMAND... for each of several at once, then jobs_wait ----
# Both are false when a step failed. A step runs in a subshell: variables that it sets are lost.
run() {
  if [ ${#J_NAMES[@]} -gt 0 ]; then jobs_end; fi
  local before="$J_BAD" bad; J_BAD=0
  job +run "$@"; [ ${#J_NAMES[@]} = 0 ] || jobs_end
  bad="$J_BAD"; J_BAD="$before"; return "$bad"
}
job() {
  local name="$1" jd="$UI_TMP/job.$1"; echo "$2" > "$jd.label"; : > "$jd.log"; rm -f "$jd.rc" "$jd.time" "$jd.why"; shift 2
  # In "run ... || x" and "if run ..." bash goes on after a failure inside a function, so a broken step would get a green mark.
  (set +e; (set -e; false; echo yes); true) >"$jd.probe"   # not inside [ ] or if, where it always says yes, nor $( ), where bash 3.2 never does
  if [ -s "$jd.probe" ] && [ "$(type -t "$1")" = function ]; then
    die "$1 is a function: write \"job NAME LABEL $1; jobs_wait || ...\", with no || or if around run or job"
  fi
  [ "$UI" = 1 ] || printf '==> %s [t=%ss]\n' "$(cat "$jd.label")" "$SECONDS"
  ( trap - EXIT INT TERM QUIT HUP
    exec >>"$jd.log" 2>&1 </dev/null        # a question inside a step would hang unseen
    UI=0; J_NAMES=(); J_T0=(); UI_TMP="$jd.d"; mkdir -p "$UI_TMP"   # ok, warn and run inside a step write to its log
    set +e; ( set -e; "$@" ); echo "$?" > "$jd.new"; mv "$jd.new" "$jd.rc" ) &
  echo "$!" > "$jd.pid"; J_NAMES+=("$name"); J_T0+=("$SECONDS")
  [ "${SERIAL:-0}" != 1 ] || jobs_end       # little memory: one at a time; jobs_wait tells later whether one failed
}
step_line() { # step_line EXIT-CODE LABEL SECONDS [WHY]
  local m="$G$S_OK$N" lab why=""; [ "$1" = 0 ] || m="$Y$S_WARN$N"
  cut_cols "$2" $((COLS - 12)); lab="$CUT"; cols_of "$lab"
  if [ -n "${4:-}" ]; then WIDTH=$((COLS - WIDTH - ${#3} - 11)); [ "$WIDTH" -le 3 ] || { cut_cols "$4" "$WIDTH"; why="  $CUT"; }; fi
  printf '\r%s[K  %s %s %s(%ss)%s%s\n' "$ESC" "$m" "$lab" "$D" "$3" "$why" "$N" >&3
}
jobs_draw() { # jobs_draw all|fit: one line per job over the last draw. More lines than the window has cannot be drawn over
  local i jd lab w n=${#J_NAMES[@]} rows over=0 hide="" good="" bad="" left="" last=""
  if [ "$1" = fit ]; then
    rows="$(stty size </dev/tty 2>/dev/null | awk '{print $1}')"; case "$rows" in ''|0|*[!0-9]*) rows=24 ;; esac
    rows=$((rows - 2)); [ "$rows" -ge 2 ] || rows=2
    [ "$n" -le "$rows" ] || over=$((n - rows + 1))
    if [ "$over" -gt 0 ]; then   # finished ones make room first, then the last ones; failed ones stay, and four that still run
      w=0
      for i in "${!J_NAMES[@]}"; do
        jd="$UI_TMP/job.${J_NAMES[$i]}"
        if [ ! -f "$jd.rc" ]; then w=$((w + 1)); if [ "$w" -le 4 ]; then left="$i $left"; else last="$i $last"; fi
        elif [ "$(cat "$jd.rc")" = 0 ]; then good="$good $i"; else bad="$bad $i"; fi
      done
      w=$over; for i in $good $last $bad $left; do [ "$w" -gt 0 ] || break; hide="$hide $i "; w=$((w - 1)); done
    fi
  fi
  [ "$J_DRAWN" = 0 ] || printf '%s[%dA' "$ESC" "$J_DRAWN" >&3
  for i in "${!J_NAMES[@]}"; do
    jd="$UI_TMP/job.${J_NAMES[$i]}"
    if [ -f "$jd.rc" ] && [ ! -f "$jd.time" ]; then
      if [ "$(cat "$jd.rc")" != 0 ]; then   # a failed one says why: its last line
        tail -n 5 "$jd.log" | awk 'NF { l = $0 } END { print l }' > "$jd.last"; printf '%s' "$(last_line "$jd.last")" > "$jd.why"
        [ -s "$jd.why" ] || echo "exit $(cat "$jd.rc")" > "$jd.why"
      fi
      echo "$((SECONDS - J_T0[i]))" > "$jd.time"
    fi
    case "$hide" in *" $i "*) continue ;; esac
    lab="$(cat "$jd.label")"
    if [ -f "$jd.rc" ] && [ -f "$jd.time" ]; then step_line "$(cat "$jd.rc")" "$lab" "$(cat "$jd.time")" "$(cat "$jd.why" 2>/dev/null || true)"
    else
      cut_cols "$lab" $((COLS - 14)); lab="$CUT"; cols_of "$lab"; w=$((COLS - WIDTH - 14)); [ "$w" -gt 0 ] || w=0
      cut_cols "$(last_line "$jd.log")" "$w"
      printf '\r%s[K  %s%s%s %s %s%ss  %s%s\n' "$ESC" "$C" "${FRAMES[$((TICK % ${#FRAMES[@]}))]}" "$N" "$lab" "$D" "$((SECONDS - J_T0[i]))" "$CUT" "$N" >&3
    fi
  done
  [ "$over" = 0 ] || printf '\r%s[K  %s%s %s more%s\n' "$ESC" "$D" "$S_ELL" "$over" "$N" >&3
  printf '%s[J' "$ESC" >&3
  J_DRAWN=$((n - over)); [ "$over" = 0 ] || J_DRAWN=$((J_DRAWN + 1))
}
jobs_end() { # waits for the jobs so far; J_BAD=1 when one failed
  local left i jd
  TICK=0; J_DRAWN=0; if [ "$UI" = 1 ]; then printf '%s[?25l' "$ESC" >&3; keys_on; fi
  int_away
  while :; do
    # only one of the two may act on a Ctrl+C: a second signal would cut the cleaning up short
    if [ -n "$UI_INT" ] && [ -s "$UI_TMP/int.ready" ] && [ ! -f "$UI_TMP/int.mine" ]; then : > "$UI_TMP/int.mine"; trap '' INT; fi
    left=0; for i in "${!J_NAMES[@]}"; do [ -f "$UI_TMP/job.${J_NAMES[$i]}.rc" ] || left=$((left + 1)); done
    if [ "$UI" = 1 ]; then
      [ $((TICK % 5)) != 0 ] || term_cols
      if [ "$left" = 0 ]; then jobs_draw all; else jobs_draw fit; fi
    fi
    [ "$left" -gt 0 ] || break
    TICK=$((TICK + 1)); sleep 0.2
  done
  int_back
  if [ "$UI" = 1 ]; then printf '%s[?25h' "$ESC" >&3; drop_keys; keys_off; fi
  for i in "${!J_NAMES[@]}"; do
    jd="$UI_TMP/job.${J_NAMES[$i]}"; wait "$(cat "$jd.pid")" 2>/dev/null || true
    cat "$jd.log"; [ "$(cat "$jd.rc")" = 0 ] || { J_BAD=1; [ "$UI" = 1 ] || warn "$(cat "$jd.label") failed ($(cat "$jd.rc"))"; }
  done
  J_NAMES=(); J_T0=()
}
jobs_wait() { # false when a job failed since the last jobs_wait
  local bad; [ ${#J_NAMES[@]} = 0 ] || jobs_end
  bad="$J_BAD"; J_BAD=0; return "$bad"
}

# ---- menu: m_new; m_add ...; m_run TITLE one|many [START-INDEX] ----
m_new() { M_NAME=(); M_ABOUT=(); M_ON=(); M_NO=(); M_SHOW=(); M_AT=0; M_TOP=0; M_DRAWN=0; M_FIND=""; M_TYPE=0; }
m_add() { # m_add NAME DESCRIPTION ON(1|0) [WHY IT CANNOT BE CHOSEN]
  M_NAME+=("$1"); M_ABOUT+=("$2"); M_NO+=("${4:-}"); if [ -z "${4:-}" ]; then M_ON+=("$3"); else M_ON+=(0); fi
}
m_key() { # -> KEY; an arrow is ESC [ A or, in application mode, ESC O A
  local k="" rest=""
  if [ -n "$M_HELD" ]; then k="${M_HELD#.}"; M_HELD=""; else IFS= read -rsn1 k </dev/tty || k=EOF; fi
  if [ "$k" = "$ESC" ]; then
    k=ESC   # one character at a time: bash 3.2 throws away what a read got before its time was over
    if IFS= read -rsn1 -t 1 rest </dev/tty; then
      case "$rest" in
        '['|O) k="ESC$rest"; rest=""; IFS= read -rsn1 -t 1 rest </dev/tty || true; k="$k$rest"
          case "$k" in 'ESC['[0-9]) rest=""; IFS= read -rsn1 -t 1 rest </dev/tty || true; k="$k$rest" ;; esac ;;   # page up is ESC [ 5 ~
        *) M_HELD=".$rest" ;;   # typed soon after Esc: the next key ("." because Enter is empty)
      esac
    fi
  fi
  [ "$k" != $'\004' ] || k=EOF   # Ctrl+D
  KEY="$k"
}
m_draw() { # m_draw TITLE HELP: over the last draw; every line is cut, so it stays one line
  local i k=0 n=${#M_SHOW[@]} rows w=0 lw mark bar st about up="" down="" find=""
  term_cols
  rows="$(stty size </dev/tty 2>/dev/null | awk '{print $1}')"; case "$rows" in ''|0|*[!0-9]*) rows=24 ;; esac
  rows=$((rows - 7)); [ "$rows" -ge 1 ] || rows=1; [ "$rows" -le "$n" ] || rows=$n; M_ROWS=$rows   # one line less than fits: tmux keeps a copy of a cleared full screen
  while [ "$k" -lt "$n" ] && [ "${M_SHOW[$k]}" != "$M_AT" ]; do k=$((k + 1)); done; [ "$k" -lt "$n" ] || k=0
  [ "$k" -ge "$M_TOP" ] || M_TOP=$k
  [ "$k" -lt $((M_TOP + rows)) ] || M_TOP=$((k - rows + 1))
  [ $((M_TOP + rows)) -le "$n" ] || M_TOP=$((n - rows))
  for i in "${!M_NAME[@]}"; do cols_of "${M_NAME[$i]}"; [ "$WIDTH" -le "$w" ] || w=$WIDTH; done
  lw=$((COLS - 9 - ${#S_ON})); [ "$w" -le "$lw" ] || w=$lw
  [ "$M_TOP" = 0 ] || up="    $S_ELL $M_TOP more above"
  i=$((n - M_TOP - rows)); [ "$i" = 0 ] || down="    $S_ELL $i more below"
  [ "$M_DRAWN" = 0 ] || printf '%s[%dA' "$ESC" "$M_DRAWN"
  if [ "$M_TYPE" = 1 ]; then
    cut_cols "$1" $(((COLS - 7) / 2)); up="$CUT"; cols_of "$up"; cut_cols "$M_FIND" $((COLS - WIDTH - 8)); find="  /${CUT}_"; CUT="$up"
    up=""; [ "$M_TOP" = 0 ] || up="    $S_ELL $M_TOP more above"
  else cut_cols "$1" $((COLS - 3)); fi
  printf '\r  %s%s%s%s%s%s%s[K\n' "$B" "$CUT" "$N" "$C" "$find" "$N" "$ESC"
  printf '%s%s%s%s[K\n' "$D" "$up" "$N" "$ESC"
  [ "$n" -gt 0 ] || { rows=1; printf '%s    nothing found%s%s[K\n' "$D" "$N" "$ESC"; }
  k=$M_TOP
  while [ "$k" -lt "$n" ] && [ "$k" -lt $((M_TOP + rows)) ]; do
    i=${M_SHOW[$k]}; k=$((k + 1))
    bar=" "; st=""; about="${M_ABOUT[$i]}"; mark="$D$S_OFF$N"
    [ "${M_ON[$i]}" = 0 ] || mark="$G$S_ON$N"
    [ -z "${M_NO[$i]}" ] || { mark="$D$S_NO$N"; st="$D"; about="${M_NO[$i]}"; }
    [ "$i" != "$M_AT" ] || { bar="$C$S_BAR$N"; st="$C$B"; }
    cut_cols "${M_NAME[$i]}" "$w"; cols_of "$CUT"
    printf ' %s %s %s%s%s%*s' "$bar" "$mark" "$st" "$CUT" "$N" $((w - WIDTH + 2)) ""
    cut_cols "$about" $((COLS - w - 8 - ${#S_ON})); printf '%s%s%s%s[K\n' "$D" "$CUT" "$N" "$ESC"
  done
  cut_cols "$2" $((COLS - 3)); printf '%s%s%s%s[K\n  %s%s%s%s[K\n%s[J' "$D" "$down" "$N" "$ESC" "$D" "$CUT" "$N" "$ESC" "$ESC"
  M_DRAWN=$((rows + 4))
}
m_find() { # -> M_SHOW: the rows that have every typed word, at the start of a word ("des": Destroy, not Nodes); digits and Chinese anywhere
  local i w text words show fold=0
  M_SHOW=(); IFS=' ' read -ra words <<<"$M_FIND"
  shopt -q nocasematch && fold=1; shopt -s nocasematch
  for i in "${!M_NAME[@]}"; do
    show=1; text=" ${M_NAME[$i]} ${M_ABOUT[$i]} ${M_NO[$i]}"
    for w in ${words[@]+"${words[@]}"}; do
      case "$w" in
        [a-zA-Z]*) [[ $text == *[!a-zA-Z]"$w"* ]] || show=0 ;;
        *) [[ $text == *"$w"* ]] || show=0 ;;
      esac
    done
    [ "$show" = 0 ] || M_SHOW+=("$i")
  done
  [ "$fold" = 1 ] || shopt -u nocasematch
  for i in ${M_SHOW[@]+"${M_SHOW[@]}"}; do [ "$i" != "$M_AT" ] || [ -n "${M_NO[$i]}" ] || return 0; done
  M_AT=-1; m_move 1
}
m_move() { # m_move STEPS: over the rows that can be chosen; one step goes round at the ends, more stop there
  local i k=-1 can=()
  for i in ${M_SHOW[@]+"${M_SHOW[@]}"}; do
    [ -z "${M_NO[$i]}" ] || continue
    [ "$i" != "$M_AT" ] || k=${#can[@]}
    can+=("$i")
  done
  [ ${#can[@]} -gt 0 ] || { M_AT=-1; return 0; }
  k=$((k + $1))
  if [ "$k" -lt 0 ]; then if [ "$1" = -1 ]; then k=$((${#can[@]} - 1)); else k=0; fi; fi
  if [ "$k" -ge ${#can[@]} ]; then if [ "$1" = 1 ]; then k=0; else k=$((${#can[@]} - 1)); fi; fi
  M_AT=${can[$k]}
}
m_names() { # m_names COLUMNS -> NAMES: a, b, c +4, as many of the chosen ones as fit
  local i text="" more="" left=0 try
  for i in "${M_ON[@]}"; do left=$((left + i)); done
  NAMES=none
  for i in "${!M_NAME[@]}"; do
    [ "${M_ON[$i]}" = 1 ] || continue
    left=$((left - 1)); more=""; [ "$left" = 0 ] || more=" +$left"
    try="$text${text:+, }${M_NAME[$i]}"; cols_of "$try$more"
    if [ "$WIDTH" -le "$1" ]; then NAMES="$try$more"
    elif [ -z "$text" ]; then cut_cols "$try" $(($1 - ${#more})); NAMES="$CUT$more"; fi   # the first name is always there
    text="$try"
  done
}
m_run() { # -> M_AT (one) or M_ON (many); false after q or Esc
  local keys="Enter choose" help done=0 room
  [ "$UI" = 1 ] || die "this asks questions and needs a terminal: $1"
  [ "$2" = one ] || keys="Space toggle  Enter continue"
  M_AT=${3:-0}; m_find; [ "$M_AT" -ge 0 ] || return 1
  printf '\n%s[?25l' "$ESC" >/dev/tty; keys_on
  while :; do
    if [ "$2" = one ]; then M_ON=("${M_ON[@]/*/0}"); [ "$M_AT" -lt 0 ] || M_ON[$M_AT]=1; fi   # one: the mark follows the cursor
    if [ "$M_TYPE" = 1 ]; then help="$S_MOVE move  $keys  Esc show all"
    else help="$S_MOVE move  $keys  q quit"; [ ${#M_NAME[@]} -le 8 ] || help="$help  / search"; fi
    m_draw "$1" "$help" >/dev/tty; m_key
    case "$KEY" in
      'ESC[A'|ESCOA) m_move -1; continue ;;
      'ESC[B'|ESCOB) m_move 1; continue ;;
      'ESC[5~') m_move -$((M_ROWS + 1)); continue ;;   # never 1 step: that would go round
      'ESC[6~') m_move $((M_ROWS + 1)); continue ;;
      'ESC[H'|ESCOH|'ESC[1~') m_move -9999; continue ;;
      'ESC[F'|ESCOF|'ESC[4~') m_move 9999; continue ;;
      '') if [ "$2" = many ] || [ "$M_AT" -ge 0 ]; then done=1; break; fi; continue ;;
      ' ') if [ "$2" = many ]; then [ "$M_AT" -lt 0 ] || M_ON[$M_AT]=$((1 - M_ON[M_AT])); continue; fi ;;
    esac
    if [ "$M_TYPE" = 0 ]; then
      case "$KEY" in k) m_move -1 ;; j) m_move 1 ;; /) M_TYPE=1 ;; q|Q|ESC|EOF) break ;; esac
      continue
    fi
    case "$KEY" in
      EOF) break ;;
      ESC) M_TYPE=0; M_FIND="" ;;
      $'\177'|$'\b') [ -n "$M_FIND" ] || M_TYPE=0; M_FIND="${M_FIND%?}" ;;
      ESC*|[[:cntrl:]]) continue ;;
      *) M_FIND="$M_FIND$KEY" ;;
    esac
    m_find
  done
  [ "$done" = 0 ] || [ "$M_DONE" = 0 ] || M_DRAWN=$((M_DRAWN + 1))   # the blank line before the menu goes too
  printf '%s[%dA\r%s[J%s[?25h' "$ESC" "$M_DRAWN" "$ESC" "$ESC" >/dev/tty; keys_off
  [ "$done" = 1 ] || { printf '\n  Nothing changed.\n' >/dev/tty; return 1; }
  # an answered menu becomes one line; the title is cut first, the answer is always seen
  cols_of "$1"; room=$((COLS - 7 - WIDTH)); [ "$room" -ge $(((COLS - 7) / 2)) ] || room=$(((COLS - 7) / 2))
  if [ "$2" = one ]; then help="${M_NAME[$M_AT]}"; else m_names "$room"; help="$NAMES"; fi
  M_DONE=1; cut_cols "$help" "$room"; cols_of "$CUT"; help="$CUT"
  cut_cols "$1" $((COLS - 7 - WIDTH)); printf '  %s%s%s %s  %s%s%s\n' "$G" "$S_OK" "$N" "$CUT" "$B" "$help" "$N" >/dev/tty
}

# ---- questions ----
ask_yn() { # ask_yn QUESTION: default yes, one key, no Enter. Only for what can be undone. q and Esc end the program
  [ "$UI" = 1 ] || die "this asks questions and needs a terminal: $1"
  printf '\n  %s%s%s %s[Y/n]%s ' "$B" "$1" "$N" "$D" "$N" >/dev/tty; keys_on
  while :; do
    m_key
    case "$KEY" in
      [Yy]|'') keys_off; printf 'yes\n' >/dev/tty; return 0 ;;
      [Nn]) keys_off; printf 'no\n' >/dev/tty; return 1 ;;
      [Qq]|ESC|EOF) keys_off; printf '\n\n  Nothing changed.\n' >/dev/tty; exit 0 ;;
    esac
  done
}
ask_sure() { # ask_sure QUESTION: default no, for what cannot be undone. Keys typed ahead are dropped and the whole
  local a="" # line must be y, so a pasted command with a y in it does not count
  [ "$UI" = 1 ] || die "this asks questions and needs a terminal: $1"
  drop_keys; keys_off
  printf '\n  %s%s%s %s[y/N]%s ' "$B" "$1" "$N" "$D" "$N" >/dev/tty
  IFS= read -r a </dev/tty || return 1
  case "$a" in [Yy]|[Yy][Ee][Ss]) return 0 ;; *) return 1 ;; esac
}
ask_line() { # ask_line QUESTION DEFAULT [CHECK] -> ANSWER; ends with Enter. CHECK ANSWER prints what is wrong: shown, asked again;
  # when nothing is wrong it prints nothing and returns 0
  local problem bad
  [ "$UI" = 1 ] || die "this asks questions and needs a terminal: $1"
  while :; do
    printf '\n  %s%s%s %s%s%s' "$B" "$1" "$N" "$D" "${2:+[$2] }" "$N" >/dev/tty
    IFS= read -r ANSWER </dev/tty || return 1
    ANSWER="${ANSWER:-${2:-}}"
    [ -n "${3:-}" ] || return 0
    bad=0; problem="$("$3" "$ANSWER")" || bad=$?
    [ -n "$problem" ] || [ "$bad" = 0 ] || die "the check $3 failed ($bad) and said nothing"   # broken is not "fine"
    [ -n "$problem" ] || return 0
    printf '  %s%s%s %s\n' "$Y" "$S_WARN" "$N" "$problem" >/dev/tty
  done
}

# <<< bash-terminal-progress-ui

# ---- demo: delete from here when pasting ----
if [ "${1:-}" = demo ] && [ "${BASH_SOURCE[0]:-$0}" = "$0" ]; then
  set -euo pipefail
  ui_start demo "shows every part of the look" "nothing is installed"
  if [ "$UI" = 1 ]; then
    m_new; m_add "Only for me" "in ~, no sudo" 0; m_add "Every user" "" 0 "needs sudo"; m_add "中文名稱" "說明文字" 0
    m_run "Where to install?" one || exit 0
    m_new; for i in 1 2 3 4 5 6 7 8 9 10 11 12; do m_add "Item $i" "about $i" $((i % 2)); done
    m_run "Choose what to install" many || exit 0
    full_path() { case "$1" in [/~]*) ;; *) echo "a full path, like ~/demo" ;; esac; }
    ask_line "Folder" "~/demo" full_path || exit 0
    ask_yn "Use colours?" || true
    ask_sure "Install?" || { printf '\n  Nothing changed.\n' >&3; exit 0; }
    printf '\n' >&3
  fi
  run "One step" sleep 1
  job a "First job" sleep 1; job b "Second job" sh -c 'printf "中文\t輸出\033[2J\n"; sleep 2'; jobs_wait
  run "A step that fails" sh -c 'echo its reason; false' || true
  section Next; row "1. Open a new terminal"
  [ "$UI" = 0 ] || note "Full log: $LOG"
fi
