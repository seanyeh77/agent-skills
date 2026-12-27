---
name: "bash-terminal-progress-ui"
description: "SeanYeh's look for terminal programs, in bash, Python or any language: header, colours and symbols, arrow-key menus, yes/no questions, spinners and parallel progress, result lines, summary, plain mode without a TTY. Use when writing or changing an installer, a setup script or a command-line tool that people run in a terminal."
---

# Terminal UI

The look and technique of the dotfiles installer (github.com/seanyeh77/dotfiles, install.sh): ANSI control sequences, no libraries. The code here is bash, for macOS's bash 3.2 and `curl ... | bash` too. In another language keep the look and the rules, and use its standard library.

## The look

```
                                                   (blank line)
  dotfiles  Neovim, tmux and the tools around them  bold name, dim description
  Debian 13 · x86_64 · user                         dim facts, joined with ·

  ✓ Where to install?  Only for me                  an answered menu: one line, the answer bold

  Choose what to install                            bold title
                                                    (or dim: … 3 more above)
 ┃ ◉ Neovim       LazyVim, LSP servers              current row: cyan bar, green mark, cyan bold name
   ○ tmux         prefix Ctrl-a                     dim mark, plain name, dim description
   · Docker       needs sudo                        cannot be chosen: all dim, with the reason
                                                    (or dim: … 3 more below)
  ↑↓ move  Space toggle  Enter continue  q quit     dim

  Install? [Y/n] yes                                bold question, dim default, one key, no Enter

  ⠹ Neovim 12s  downloading ripgrep                 cyan spinner, dim time and detail
  ✓ tmux (3s)                                       green ✓, dim time
  ! Docker (8s)                                     yellow !: something in it failed, or be careful
    needs a new login                               dim detail, 4 spaces

  ✗ no network                                      red, on stderr, after a blank line
    full log: ~/.local/state/x/install.log          dim

  Next                                              sections at the end: bold name, rows at 4 spaces
    1. Open a new terminal
```

- Every line starts with 2 spaces, details with 4. One blank line between blocks, none inside one. No boxes, rules, banners or emoji.
- Colour has one meaning: green done or on, yellow changed or careful, red failed, cyan where you are now, dim whatever can be skipped, bold titles and answers. A symbol always says the same without colour. More symbols: green `+` new, yellow `↑` updated, `→` between two versions.
- No UTF-8: `ok xx ! - [x] [ ] | ... ->` for `✓ ✗ ! · ◉ ○ ┃ … →`.
- Ask everything first, show what will happen, then one last question. When it cannot be undone: `[y/N]`, typed-ahead keys dropped, `y` and Enter. `q` and Esc leave and say `Nothing changed.`; an unknown key does nothing.
- The end says what changed, what failed and where the log is. An update names both versions (`2.1.345 → 2.1.346`), also before it runs.
- Every question can also be answered with an option or environment variable, for scripts.
- Colours only on a terminal, not with `NO_COLOR` set. Plain mode (pipe, file, `TERM=dumb`) keeps every fact as text without control sequences: `==> step`, `!! warning`, `xx error`. A question needs a terminal: without one, stop with an error that names the options.
- Texts: short English.

Menus and questions, in bash and in Python: read `references/menus.md` before writing one.

## Idea

An animation is the same line (or block of lines) redrawn every 0.2 s with the next frame. The commands' own output never reaches the screen: it goes to a log file, and only the UI writes to the terminal through a separate file descriptor.

## Building blocks

| Sequence | Effect |
|---|---|
| `\r` | cursor to the start of the line |
| `\e[K` | clear from the cursor to the end of the line |
| `\e[<n>A` | cursor up n lines |
| `\e[?25l` / `\e[?25h` | hide / show the cursor |
| `\e[1m` `\e[2m` `\e[31m` `\e[32m` `\e[33m` `\e[36m` `\e[0m` | bold, dim, red, green, yellow, cyan, reset |

## 1. Decide UI or plain mode, split screen and log

```bash
ESC=$'\033'
UI=0
# A real terminal on /dev/tty, not CI, not forced plain. stdin may be the curl pipe, so test the tty itself.
if [ -z "${CI:-}" ] && [ "${MY_PLAIN:-0}" != 1 ] && [ -t 1 ] && { : </dev/tty; } 2>/dev/null; then UI=1; fi
case "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" in *[Uu][Tt][Ff]*8*) FRAMES=(⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏) ;; *) FRAMES=('|' '/' '-' '\') ;; esac

LOG="${XDG_STATE_HOME:-$HOME/.local/state}/myscript/install.log"; mkdir -p "${LOG%/*}"; : > "$LOG"
exec 3>&1 4>&2                       # fd 3 / 4 = the real screen
[ "$UI" = 1 ] && exec >>"$LOG" 2>&1  # everything else goes to the log
```

In plain mode (no TTY, CI, `> file`) print `==> step [t=Ns]` lines and let all command output through.

## 2. Window width, measured again while drawing

```bash
COLS=80
term_cols() {
  local c; c="$(stty size </dev/tty 2>/dev/null | awk '{print $2}')"
  case "$c" in ''|*[!0-9]*) ;; *) [ "$c" -gt 20 ] && COLS="$c" ;; esac
}
term_cols
```

Re-measure every second or so inside the redraw loops: the window can be narrowed mid-run. A line that wraps makes the next redraw land one line too low, and the screen fills with copies.

Always cut variable text to the space left, counted in **columns**, not characters: `${#s}` and `${s:0:$w}` count characters, but a Chinese, Japanese or Korean character or an emoji takes two columns. Clean log text before showing it: a tab is one character and up to eight columns, and a control sequence in a job's output can clear the screen.

```bash
cols_of() { # cols_of TEXT -> $WIDTH; every non-ASCII character counts as 2, so never too few
  local a="${1//[![:ascii:]]/}"; WIDTH=$((${#a} + 2 * (${#1} - ${#a})))
}
cut_cols() { # cut_cols TEXT COLUMNS -> $CUT (a variable: no subshell per frame)
  local s="$1" max="$2" i=0 w=0 c
  cols_of "$s"; if [ "$WIDTH" -le "$max" ]; then CUT="$s"; return; fi
  CUT=""
  while [ "$i" -lt "${#s}" ]; do
    c="${s:$i:1}"; case "$c" in [[:ascii:]]) w=$((w + 1)) ;; *) w=$((w + 2)) ;; esac
    [ "$w" -le "$max" ] || return 0
    CUT="$CUT$c"; i=$((i + 1))
  done
}
last_line() { # last_line FILE: its last line as plain text
  tail -n 1 "$1" 2>/dev/null | sed "s/${ESC}\[[0-9;?]*[A-Za-z]//g" | tr '\t' ' ' | tr -d '\000-\010\013-\037\177'
}
```

## 3. One step: a background spinner

```bash
SPIN_PID=""
spin_start() { # spin_start LABEL
  [ "$UI" = 1 ] || { printf '==> %s\n' "$1"; return; }
  local label="$1" t0="$SECONDS"
  (
    trap - INT TERM; exec 2>/dev/null   # bash 3.2 otherwise prints trap warnings when it is killed
    i=0
    while :; do
      [ $((i % 5)) = 0 ] && term_cols
      cols_of "$label"; w=$((COLS - WIDTH - 14)); [ "$w" -gt 0 ] || w=0
      cut_cols "$(last_line "$LOG")" "$w"
      printf '\r%s[K  %s[36m%s%s[0m %s %s[2m%ss  %s%s[0m' "$ESC" "$ESC" "${FRAMES[$((i % ${#FRAMES[@]}))]}" "$ESC" "$label" \
        "$ESC" "$((SECONDS - t0))" "$CUT" "$ESC" >&3
      i=$((i + 1)); sleep 0.2
    done
  ) &
  SPIN_PID=$!
}
spin_stop() { # spin_stop OK|FAIL LABEL ELAPSED
  [ -z "$SPIN_PID" ] || { kill "$SPIN_PID" 2>/dev/null || true; wait "$SPIN_PID" 2>/dev/null || true; SPIN_PID=""; }   # wait returns 143
  [ "$UI" = 1 ] || return 0
  if [ "$1" = OK ]; then m="${ESC}[32m✓${ESC}[0m"; else m="${ESC}[33m!${ESC}[0m"; fi
  printf '\r%s[K  %s %s %s[2m(%ss)%s[0m\n' "$ESC" "$m" "$2" "$ESC" "$3" "$ESC" >&3
}
```

## 4. Several jobs at once

One line per job, all redrawn in place: code in `references/parallel-jobs.md`. The block is always exactly n physical lines, no job reads the terminal, and with little memory they run one at a time.

## 5. Clean up on exit and Ctrl-C

```bash
trap '[ "$?" = 0 ] || spin_stop FAIL "stopped" 0 2>/dev/null; printf "%s[?25h" "$ESC" >&3; stty echo </dev/tty 2>/dev/null' EXIT
trap 'exit 130' INT TERM
```

## 6. Test it in a real terminal

Run it in a tmux server of its own, at several widths, and look at the screen:

```console
$ export TMUX_TMPDIR="$(mktemp -d)"; unset TMUX      # or it types into the user's own tmux
$ tmux -f /dev/null new-session -d -x 60 -y 24 'env -u CI LC_ALL=C.UTF-8 bash ./install.sh'
$ sleep 2; tmux capture-pane -p                      # add -e to keep the colours
$ tmux kill-server                                   # this private server only
```

- 40, 60 and 120 columns, with Chinese, tabs and colour codes in it.
- Also test Ctrl-C in the middle (cursor back, no job left), a failing step, and plain mode (`| cat`).
- To wait for the end, wait for a result file or the exit code, not for text on the screen: a spinner or an old line can match.

## Pitfalls seen in practice

- **Line wraps → screen fills with copies**: seen with one Chinese log line at 60 columns. Re-measure while drawing and cut every variable part with `cut_cols`.
- **A job's output wipes the block**: `ESC[2J` in a log line shown as it is clears the screen.
- **Colour codes break alignment**: pad the plain text first (`printf '%-20s'`), then add colour around it; escape codes count as characters for `%-20s` and `${#var}`.
- **`curl | bash`**: stdin is the script itself. Read answers with `read ... </dev/tty`, and a script that re-executes itself must drain stdin first (`[ -t 0 ] || cat >/dev/null`) or curl gets SIGPIPE.
- **A spinner that stops moving** means the main loop itself is not running: usually the machine is out of memory (swapping), not a slow download. Run fewer jobs when free memory is low (e.g. `MemAvailable` under 2 GB → `SERIAL=1`), and cap compiler parallelism.
- **Stalled downloads hang forever** behind a happy spinner: `curl --connect-timeout 20 --speed-limit 1024 --speed-time 60` and retry; wrap other network commands in `timeout`.
- **bash 3.2 (macOS)**: no `${var,,}`, no associative arrays, `"${arr[@]}"` on an empty array fails under `set -u` (use `${arr[@]+"${arr[@]}"}`); background subshells print trap warnings unless they reset traps and silence stderr.
- **Elapsed time**: `$SECONDS`, no `date` calls in the loop.
