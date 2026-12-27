# Menus and questions

Uses `ESC`, `COLS`, `term_cols` and `cut_cols` from `SKILL.md`. Read keys from `/dev/tty` and draw on it: stdin may be the script itself (`curl | bash`).

```bash
TB="${ESC}[1m"; TD="${ESC}[2m"; TG="${ESC}[32m"; TC="${ESC}[36m"; TN="${ESC}[0m"
[ -z "${NO_COLOR:-}" ] || { TB=""; TD=""; TG=""; TC=""; TN=""; }
S_OK="✓"; S_DOT="·"; S_ON="◉"; S_OFF="○"; S_BAR="┃"; S_ELL="…"; S_MOVE="↑↓"   # and the ASCII set without UTF-8
M_NAME=(); M_ABOUT=(); M_ON=(); M_NO=(); M_AT=0; M_TOP=0; M_DRAWN=0; M_DONE=0

m_add() { # m_add NAME DESCRIPTION ON(1|0) [WHY IT CANNOT BE CHOSEN]
  M_NAME+=("$1"); M_ABOUT+=("$2"); M_ON+=("$3"); M_NO+=("${4:-}")
}
m_key() { # -> KEY; an arrow is ESC [ A or, in application mode, ESC O A
  local k="" rest=""
  IFS= read -rsn1 k </dev/tty || k=q
  [ "$k" != "$ESC" ] || { IFS= read -rsn2 -t 1 rest </dev/tty || true; k="ESC$rest"; }
  KEY="$k"
}
m_draw() { # m_draw TITLE HELP: over the last draw; every line is cut, so it stays one line
  local i n=${#M_NAME[@]} rows w=0 lw mark bar st about up="" down=""
  term_cols
  rows="$(stty size </dev/tty 2>/dev/null | awk '{print $1}')"; case "$rows" in ''|0|*[!0-9]*) rows=24 ;; esac
  rows=$((rows - 7)); [ "$rows" -ge 1 ] || rows=1; [ "$rows" -le "$n" ] || rows=$n
  [ "$M_AT" -ge "$M_TOP" ] || M_TOP=$M_AT
  [ "$M_AT" -lt $((M_TOP + rows)) ] || M_TOP=$((M_AT - rows + 1))
  [ $((M_TOP + rows)) -le "$n" ] || M_TOP=$((n - rows))
  for i in "${!M_NAME[@]}"; do cols_of "${M_NAME[$i]}"; [ "$WIDTH" -le "$w" ] || w=$WIDTH; done
  lw=$((COLS - 10)); [ "$w" -le "$lw" ] || w=$lw
  [ "$M_TOP" = 0 ] || up="    $S_ELL $M_TOP more above"
  i=$((n - M_TOP - rows)); [ "$i" = 0 ] || down="    $S_ELL $i more below"
  [ "$M_DRAWN" = 0 ] || printf '%s[%dA' "$ESC" "$M_DRAWN"
  cut_cols "$1" $((COLS - 3)); printf '\r  %s%s%s%s[K\n' "$TB" "$CUT" "$TN" "$ESC"
  printf '%s%s%s%s[K\n' "$TD" "$up" "$TN" "$ESC"
  i=$M_TOP
  while [ "$i" -lt $((M_TOP + rows)) ]; do
    bar=" "; st=""; about="${M_ABOUT[$i]}"; mark="$TD$S_OFF$TN"
    [ "${M_ON[$i]}" = 0 ] || mark="$TG$S_ON$TN"
    [ -z "${M_NO[$i]}" ] || { mark="$TD$S_DOT$TN"; st="$TD"; about="${M_NO[$i]}"; }
    [ "$i" != "$M_AT" ] || { bar="$TC$S_BAR$TN"; st="$TC$TB"; }
    cut_cols "${M_NAME[$i]}" "$w"; cols_of "$CUT"
    printf ' %s %s %s%s%s%*s' "$bar" "$mark" "$st" "$CUT" "$TN" $((w - WIDTH + 2)) ""
    cut_cols "$about" $((COLS - w - 9)); printf '%s%s%s%s[K\n' "$TD" "$CUT" "$TN" "$ESC"
    i=$((i + 1))
  done
  cut_cols "$2" $((COLS - 3)); printf '%s%s%s%s[K\n  %s%s%s%s[K\n%s[J' "$TD" "$down" "$TN" "$ESC" "$TD" "$CUT" "$TN" "$ESC" "$ESC"
  M_DRAWN=$((rows + 4))
}
m_move() { # m_move 1|-1: to the next row that can be chosen
  local j=$((M_AT + $1))
  while [ "$j" -ge 0 ] && [ "$j" -lt ${#M_NAME[@]} ]; do
    [ -n "${M_NO[$j]}" ] || { M_AT=$j; return 0; }
    j=$((j + $1))
  done
}
m_run() { # m_run TITLE one|many -> M_AT (one) or M_ON (many); false after q or Esc
  local help="$S_MOVE move  Enter choose  q quit" ok=0
  [ "$2" = one ] || help="$S_MOVE move  Space toggle  Enter continue  q quit"
  M_AT=-1; M_TOP=0; M_DRAWN=0; m_move 1; [ "$M_AT" -ge 0 ] || return 1
  printf '\n%s[?25l' "$ESC" >/dev/tty; stty -echo </dev/tty       # the EXIT trap of SKILL.md section 5 undoes both
  while :; do
    [ "$2" = many ] || { M_ON=("${M_ON[@]/*/0}"); M_ON[$M_AT]=1; } # one: the mark follows the cursor
    m_draw "$1" "$help" >/dev/tty; m_key
    case "$KEY" in
      'ESC[A'|ESCOA|k) m_move -1 ;;
      'ESC[B'|ESCOB|j) m_move 1 ;;
      ' ') [ "$2" = one ] || M_ON[$M_AT]=$((1 - M_ON[M_AT])) ;;
      '') ok=1; break ;;
      q|Q|ESC) break ;;
    esac
  done
  [ "$2" = one ] && [ "$M_DONE" = 0 ] || M_DRAWN=$((M_DRAWN + 1))   # the blank line before the menu goes too
  printf '%s[%dA\r%s[J%s[?25h' "$ESC" "$M_DRAWN" "$ESC" "$ESC" >/dev/tty; stty echo </dev/tty
  [ "$ok" = 1 ] || { printf '  Nothing changed.\n' >/dev/tty; return 1; }
  if [ "$2" = one ]; then
    M_DONE=1; cut_cols "${M_NAME[$M_AT]}" $(((COLS - 7) / 2)); cols_of "$CUT"; help="$CUT"
    cut_cols "$1" $((COLS - 7 - WIDTH)); printf '  %s%s%s %s  %s%s%s\n' "$TG" "$S_OK" "$TN" "$CUT" "$TB" "$help" "$TN" >/dev/tty
  fi
}
ask_yn() { # ask_yn QUESTION: default yes, one key, no Enter. Only for what can be undone
  printf '\n  %s%s%s %s[Y/n]%s ' "$TB" "$1" "$TN" "$TD" "$TN" >/dev/tty
  while :; do
    m_key
    case "$KEY" in
      [Yy]|'') printf 'yes\n' >/dev/tty; return 0 ;;
      [Nn]|[Qq]|ESC) printf 'no\n' >/dev/tty; return 1 ;;
    esac
  done
}
ask_sure() { # ask_sure QUESTION: default no, for what cannot be undone. Drops keys typed ahead; the whole line must be y,
  local old a=""                      # so a pasted command with a y in it does not count
  old="$(stty -g </dev/tty)"; stty -icanon min 0 time 0 </dev/tty; cat </dev/tty >/dev/null; stty "$old" </dev/tty
  printf '\n  %s%s%s %s[y/N]%s ' "$TB" "$1" "$TN" "$TD" "$TN" >/dev/tty
  IFS= read -r a </dev/tty || return 1
  case "$a" in [Yy]|[Yy][Ee][Ss]) return 0 ;; *) return 1 ;; esac
}
ask_line() { # ask_line QUESTION DEFAULT -> ANSWER; ends with Enter
  printf '\n  %s%s%s %s%s%s' "$TB" "$1" "$TN" "$TD" "${2:+[$2] }" "$TN" >/dev/tty
  IFS= read -r ANSWER </dev/tty || return 1
  ANSWER="${ANSWER:-$2}"
}
```

## In Python

Standard library only: `termios`, `tty`, `select`, `unicodedata`. Not `curses`: it takes the whole screen.

- `tty.setcbreak(fd, termios.TCSADRAIN)`, not raw mode, so Ctrl+C still interrupts; the default `TCSAFLUSH` throws away keys that were typed ahead. Save `termios.tcgetattr` first and restore it, with the cursor, in `finally`.
- `finally` does not run on SIGTERM: set a handler that raises `SystemExit(143)`.
- Read keys with `os.read(fd, 1)`, not `sys.stdin`: its buffer hides the rest of an arrow key from `select`. In cbreak mode Ctrl+D arrives as `\x04`.
- Before a question that cannot be undone: `termios.tcflush(fd, termios.TCIFLUSH)`, then compare the whole line. Read every line with `os.read(fd, 1)` up to the newline: `input()` keeps later lines in a buffer that the flush does not reach.
- Column width: 2 for `unicodedata.east_asian_width(c) in "WF"`, else 1. Replace characters that are not `isprintable()`.
- `os.get_terminal_size(fd)` can answer 0 columns: then use 80.
- `ImportError` for `termios` (Windows) and `TERM=dumb`: ask with numbered lines and `input()`.

## Test them

- In a pty with a fixed size: move past a row that cannot be chosen, then Enter, `q`, Esc, Ctrl+C, Ctrl+D and SIGTERM. After each, `ECHO` and `ICANON` are what they were and the cursor is shown.
- At the last question: type its answer too early, and paste a command that contains a `y`. Neither may start anything.
- 30 columns and 12 rows, with more rows than fit and Chinese names: no line is wider than the window.
- Not from a job started with `&` in a script: such a job ignores Ctrl+C.
- A menu that fills the window is one line shorter than it: tmux keeps a copy in its history when the whole screen is cleared.
