#!/usr/bin/env bash
# Terminal UI for bash 3.2 and later: header, result lines, spinner, parallel jobs, menus, questions.
# Source it, or paste it from >>> to <<< into a script that is run as "curl ... | bash". Then: ui_start NAME DESCRIPTION [FACTS].
# Try it: bash ui.sh demo

# >>> bash-terminal-progress-ui ui.sh (keep this line and the last one: check_terminal.py compares what is between them)
ESC=$'\033'; UI=0; HAS_TTY=0; COLS=80; UI_STTY=""; LOG=/dev/null
J_NAMES=(); J_T0=(); J_BAD=0; J_DRAWN=0; UI_TMP=""; M_DONE=0; WIDE=1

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
  if [ -s "$LOG" ]; then mv -f "$LOG" "$LOG.1"; fi; : > "$LOG"   # why the last run failed is still there after a new one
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
  foreground || return 0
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
  while :; do
    left=0; for i in "${!J_NAMES[@]}"; do [ -f "$UI_TMP/job.${J_NAMES[$i]}.rc" ] || left=$((left + 1)); done
    if [ "$UI" = 1 ]; then
      [ $((TICK % 5)) != 0 ] || term_cols
      if [ "$left" = 0 ]; then jobs_draw all; else jobs_draw fit; fi
    fi
    [ "$left" -gt 0 ] || break
    TICK=$((TICK + 1)); sleep 0.2
  done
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

# ---- menu: m_new; m_add ...; m_run TITLE one|many ----
m_new() { M_NAME=(); M_ABOUT=(); M_ON=(); M_NO=(); M_AT=0; M_TOP=0; M_DRAWN=0; }
m_add() { # m_add NAME DESCRIPTION ON(1|0) [WHY IT CANNOT BE CHOSEN]
  M_NAME+=("$1"); M_ABOUT+=("$2"); M_NO+=("${4:-}"); if [ -z "${4:-}" ]; then M_ON+=("$3"); else M_ON+=(0); fi
}
m_key() { # -> KEY; an arrow is ESC [ A or, in application mode, ESC O A
  local k="" rest=""
  IFS= read -rsn1 k </dev/tty || k=q
  [ "$k" != "$ESC" ] || { IFS= read -rsn2 -t 1 rest </dev/tty || true; k="ESC$rest"; }
  [ "$k" != $'\004' ] || k=q   # Ctrl+D
  KEY="$k"
}
m_draw() { # m_draw TITLE HELP: over the last draw; every line is cut, so it stays one line
  local i n=${#M_NAME[@]} rows w=0 lw mark bar st about up="" down=""
  term_cols
  rows="$(stty size </dev/tty 2>/dev/null | awk '{print $1}')"; case "$rows" in ''|0|*[!0-9]*) rows=24 ;; esac
  rows=$((rows - 7)); [ "$rows" -ge 1 ] || rows=1; [ "$rows" -le "$n" ] || rows=$n   # one line less than fits: tmux keeps a copy of a cleared full screen
  [ "$M_AT" -ge "$M_TOP" ] || M_TOP=$M_AT
  [ "$M_AT" -lt $((M_TOP + rows)) ] || M_TOP=$((M_AT - rows + 1))
  [ $((M_TOP + rows)) -le "$n" ] || M_TOP=$((n - rows))
  for i in "${!M_NAME[@]}"; do cols_of "${M_NAME[$i]}"; [ "$WIDTH" -le "$w" ] || w=$WIDTH; done
  lw=$((COLS - 9 - ${#S_ON})); [ "$w" -le "$lw" ] || w=$lw
  [ "$M_TOP" = 0 ] || up="    $S_ELL $M_TOP more above"
  i=$((n - M_TOP - rows)); [ "$i" = 0 ] || down="    $S_ELL $i more below"
  [ "$M_DRAWN" = 0 ] || printf '%s[%dA' "$ESC" "$M_DRAWN"
  cut_cols "$1" $((COLS - 3)); printf '\r  %s%s%s%s[K\n' "$B" "$CUT" "$N" "$ESC"
  printf '%s%s%s%s[K\n' "$D" "$up" "$N" "$ESC"
  i=$M_TOP
  while [ "$i" -lt $((M_TOP + rows)) ]; do
    bar=" "; st=""; about="${M_ABOUT[$i]}"; mark="$D$S_OFF$N"
    [ "${M_ON[$i]}" = 0 ] || mark="$G$S_ON$N"
    [ -z "${M_NO[$i]}" ] || { mark="$D$S_NO$N"; st="$D"; about="${M_NO[$i]}"; }
    [ "$i" != "$M_AT" ] || { bar="$C$S_BAR$N"; st="$C$B"; }
    cut_cols "${M_NAME[$i]}" "$w"; cols_of "$CUT"
    printf ' %s %s %s%s%s%*s' "$bar" "$mark" "$st" "$CUT" "$N" $((w - WIDTH + 2)) ""
    cut_cols "$about" $((COLS - w - 8 - ${#S_ON})); printf '%s%s%s%s[K\n' "$D" "$CUT" "$N" "$ESC"
    i=$((i + 1))
  done
  cut_cols "$2" $((COLS - 3)); printf '%s%s%s%s[K\n  %s%s%s%s[K\n%s[J' "$D" "$down" "$N" "$ESC" "$D" "$CUT" "$N" "$ESC" "$ESC"
  M_DRAWN=$((rows + 4))
}
m_move() { # m_move 1|-1: to the next row that can be chosen
  local j=$((M_AT + $1))
  while [ "$j" -ge 0 ] && [ "$j" -lt ${#M_NAME[@]} ]; do
    [ -n "${M_NO[$j]}" ] || { M_AT=$j; return 0; }
    j=$((j + $1))
  done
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
  local help="$S_MOVE move  Enter choose  q quit" done=0 room
  [ "$UI" = 1 ] || die "this asks questions and needs a terminal: $1"
  [ "$2" = one ] || help="$S_MOVE move  Space toggle  Enter continue  q quit"
  M_AT=-1; m_move 1; [ "$M_AT" -ge 0 ] || return 1
  printf '\n%s[?25l' "$ESC" >/dev/tty; keys_on
  while :; do
    [ "$2" = many ] || { M_ON=("${M_ON[@]/*/0}"); M_ON[$M_AT]=1; }   # one: the mark follows the cursor
    m_draw "$1" "$help" >/dev/tty; m_key
    case "$KEY" in
      'ESC[A'|ESCOA|k) m_move -1 ;;
      'ESC[B'|ESCOB|j) m_move 1 ;;
      ' ') [ "$2" = one ] || M_ON[$M_AT]=$((1 - M_ON[M_AT])) ;;
      '') done=1; break ;;
      q|Q|ESC) break ;;
    esac
  done
  [ "$done" = 0 ] || [ "$M_DONE" = 0 ] || M_DRAWN=$((M_DRAWN + 1))   # the blank line before the menu goes too
  printf '%s[%dA\r%s[J%s[?25h' "$ESC" "$M_DRAWN" "$ESC" "$ESC" >/dev/tty; keys_off
  [ "$done" = 1 ] || { printf '\n  Nothing changed.\n' >/dev/tty; return 1; }
  # an answered menu becomes one line; the title is cut first, the answer is always seen
  cols_of "$1"; room=$((COLS - 7 - WIDTH)); [ "$room" -ge $(((COLS - 7) / 2)) ] || room=$(((COLS - 7) / 2))
  help="${M_NAME[$M_AT]}"; [ "$2" = one ] || { m_names "$room"; help="$NAMES"; }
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
      [Qq]|ESC) keys_off; printf '\n\n  Nothing changed.\n' >/dev/tty; exit 0 ;;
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
ask_line() { # ask_line QUESTION DEFAULT -> ANSWER; ends with Enter
  [ "$UI" = 1 ] || die "this asks questions and needs a terminal: $1"
  printf '\n  %s%s%s %s%s%s' "$B" "$1" "$N" "$D" "${2:+[$2] }" "$N" >/dev/tty
  IFS= read -r ANSWER </dev/tty || return 1
  ANSWER="${ANSWER:-$2}"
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
    ask_line "Folder" "~/demo" || exit 0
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
