---
name: "bash-terminal-progress-ui"
description: "SeanYeh's look for terminal programs, in bash, Python or any language: header, colours and symbols, arrow-key menus, yes/no questions, spinners and parallel progress, result lines, summary, plain mode without a TTY. Use when writing or changing an installer, a setup script or a command-line tool that people run in a terminal."
---

# Terminal UI

The look of the dotfiles installer (github.com/seanyeh77/dotfiles): ANSI control sequences, no libraries.

1. Copy the template, do not write it again: the mistakes below are solved in it.
   - bash 3.2 and later: `templates/ui.sh`. Source it, or paste it from `>>>` to `<<<` into a script that runs as `curl ... | bash`.
   - Python 3.9 and later: `templates/ui.py`. Copy it beside the program, or paste it from `>>>` to `<<<`. Many questions: also `templates/form.py`, one page with all of them; its first lines say how.
   - Another language: port one with its standard library. In Python not `curses`: it takes the whole screen.
2. Try it first: `bash ui.sh demo`, `python3 ui.py demo`, `python3 form.py`.
3. Do not change what is between the marks: later fixes come by replacing it.
4. Afterwards run `scripts/check_terminal.py` on the program, also when only its menu changed. It also says when a copy is old (`--copy FILE`: only that).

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
  ! Docker (8s)  needs a new login                  yellow !: it failed, or be careful; dim: why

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

## What the templates have

| | `ui.sh` | `ui.py` |
|---|---|---|
| Start | `ui_start NAME DESCRIPTION [FACTS]` | `ui = UI(name, about, facts)` |
| Lines | `section` `row` `note` `info` `ok` `warn` `die` | the same, as methods |
| Menu | `m_new`, `m_add`, `m_run TITLE one\|many [START]` | `ui.menu(title, options, many=False, at=0, leave="quit")` |
| Default yes, one key | `ask_yn` | `ui.yes` |
| Default no, whole line | `ask_sure` | `ui.sure` |
| A line of text, checked | `ask_line QUESTION DEFAULT [CHECK]` | `ui.line(question, default, check)` |
| One step | `run LABEL COMMAND...` | `ui.steps((label, [command, ...]))`, or a `function(log)` instead of the command |
| Steps at once | `job NAME LABEL COMMAND...`, `jobs_wait` | `ui.steps(..., at_once=4)` |
| Countdown | | `ui.countdown(seconds, text)` |
| For parts of your own | | `ui.key(on)`: any key as typed; `ui.pick`: a menu that leaves nothing; `UI(name, look_only=True)`: no header, log or signals |

- In a menu `/` searches: `des` finds Destroy, not Nodes. A menu under another one: `leave="back"`, `at=` the last choice.
- A `function(log)` prints to `log` what it is doing; what it returns stands behind its label. In it `ui.warn` and the like print above the steps, plain `print` breaks them. After 120 s without output a step turns yellow (`ui.QUIET`; `ui.py` only).
- The commands' own output goes to `~/.local/state/NAME/run.log`; the screen shows its last line. The run before: `run.log.1`.
- `ui.sh` sets the EXIT, INT, TERM, QUIT and HUP traps. A script with its own EXIT trap calls `ui_end` in it.
- In `ui.sh` a step runs in a subshell: variables that it sets are lost, and `ok`, `warn` and the like go to the log. A step that is a function: `job NAME LABEL FUNCTION; jobs_wait || ...`, because in `run ... || ...` and `if run ...` bash goes on after a failure inside it (the template stops there).
- `q`, Esc and Ctrl+D: `m_run` is false, `ask_yn` ends the program, `ui.py` raises `Quit`: catch it around all questions.
- With under 2 GB of `MemAvailable` run one at a time: `SERIAL=1`, `at_once=1`, `MAKEFLAGS=-j2`. `UI_PLAIN=1`: plain text.

## Check it

```console
$ python3 scripts/check_terminal.py --text "Choose what to install" -- env HOME="$(mktemp -d)" bash install.sh
q        ok
Ctrl+Z   when stopped: the cursor is hidden; after fg: the menu is not drawn again
```

TEXT is a line of the menu. It tries every way out, signals, Ctrl+Z, `bg` and `fg`, Down many times, and 40, 60 and 120 columns, each in a new run: the program must be harmless until the menu (own HOME, dry run). In a form `q` is a letter and fails. `--running`: TEXT is the label of a step under way. Check yourself:

- Look at it in its own tmux server (`export TMUX_TMPDIR="$(mktemp -d)"; unset TMUX`): more rows than fit, Chinese names, tabs, colour codes.
- At the last question type the answer too early, and paste a command with a `y`: neither may start anything.
- A failing step, more steps than rows, and plain mode (`| cat`). Not from a job started with `&`: it ignores Ctrl+C.

## Mistakes seen, for a port or an older program

- **Ctrl+Z leaves the shell without cursor and echo, and the menu dead after `fg`.** In bash: switch it off while a menu is open, `stty -echo -icanon min 1 time 0 susp undef` (macOS also `dsusp undef`), then restore `stty -g`. Elsewhere: on SIGTSTP restore the terminal, then stop; the return shows in the terminal being in line mode again (bash's `fg` sends no SIGCONT to a job that still runs).
- **A lock jumps around in the menu** (Ghostty): line mode without echo, also from `read -s`, looks like a password question. Never `stty -echo` without `-icanon`.
- **Only one way out restores the terminal.** Without a handler `finally` does not run on SIGTERM, SIGQUIT and SIGHUP; a trap must name them.
- **A program in the background is stopped** when it changes the terminal (SIGTTOU) or reads from it (SIGTTIN): only do that in the foreground.
- **A typed-ahead or pasted `y` starts something**: flush, then compare a whole line. Also flush after steps. `input()` and `sys.stdin` read ahead into a buffer that the flush and `select` do not see: `os.read(fd, 1)`.
- **A line wraps and the screen fills with copies**: measure the window at every draw and cut in columns: Chinese and emoji take two. Pad before adding colour. Clean log lines: one can hold `ESC[2J` or a tab.
- **`curl | bash`**: stdin is the script. Read answers from `/dev/tty`; before running itself again it drains stdin (`[ -t 0 ] || cat >/dev/null`).
- **The program ends and its steps go on**: a job in bash ignores Ctrl+C, and a signal to a program does not reach its children. End the whole tree. The opposite: after Ctrl+C `subprocess.run` kills the child in the middle of its cleaning up; use `Popen` and `wait` again.
- **Ctrl+Z hangs**: its handler waits for a lock that the interrupted code holds. `threading.RLock`.
- **A step hangs behind the spinner**: no terminal for it (`</dev/null`, `GIT_TERMINAL_PROMPT=0`), and time limits: `curl --connect-timeout 20 --speed-limit 1024 --speed-time 60` and retry, `timeout`.
- **`set -e`**: `wait` for a killed spinner returns 143, and `[ ... ] && command` as a function's last line returns 1.
- **bash 3.2**: no `${var,,}`, no associative arrays; an empty array under `set -u` needs `${arr[@]+"${arr[@]}"}`.
