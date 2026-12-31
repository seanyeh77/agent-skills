# 在 Codex 和其他工具裡用

流程、`lane.sh`、範本都是一般的 git 和腳本。不同的是工具名稱、沙箱（擋住 `.git`、背景工作和記憶體上限），和 Claude Code 的 hook 做的檢查。工具名稱以你這次對話實際有的為準。

## 從改到合併的指令

小改動也照這個順序，不在主幹上改或提交，不自己跑 `git merge`、`git reset`：

```bash
L=<這個 skill 的資料夾>/scripts/lane.sh
$L new --no-plan "為什麼不寫計畫" main 名稱   # 印出 worktree：在那個資料夾裡改、測試、提交
$L review 名稱                               # 印出的區塊整段交給審查代理，由它寫 report: 那個檔
$L merge 名稱                                # 審查和 dev.json 的 check 都過才會合
$L rm 名稱
```

哪一步失敗，把指令和錯誤寫進回報，不換別的做法混過去。

## 對照

| 這份 skill 說的 | Codex | 沒有對應工具時 |
|---|---|---|
| 派 `lean-dev-flow:implementer`、`:reviewer` | `spawn_agent`，`fork_turns: "none"`；派工訊息第一行寫「先讀 <外掛資料夾>/agents/implementer.md（或 reviewer.md），照它做；和區塊不同時照區塊」，後面貼 `lane.sh` 的區塊和簡報 | 自己照 `agents/implementer.md` 做完一段並提交；審查開一個新的對話，只給它 `agents/reviewer.md` 和 `lane.sh review` 的區塊 |
| 用 SendMessage 交回意見 | `followup_task` | 在原來的對話接著修 |
| 等背景工作的通知 | `wait_agent` 等代理；長指令不放背景，直接跑，等同一個指令結束（見「背景工作」） | 指令結束後背景程序還在就用 `scripts/bg.sh`，不在就直接跑 |
| 用選項視窗問 | 直接在回覆裡問，附建議 | 直接在回覆裡問，附建議 |

`agents/` 在外掛資料夾裡，從這個檔算是 `../../../agents/`。只複製了 skill 資料夾時沒有它：到 <https://github.com/seanyeh77/agent-skills/tree/main/plugins/lean-dev-flow/agents> 讀。代理檔開頭 `---` 之間的 `tools`、`model` 是 Claude Code 的設定，略過；審查者唯讀的規則照守。

## Codex 的沙箱

預設的沙箱只能寫目前的資料夾和暫存目錄，`.git` 是唯讀：`git commit` 和 `lane.sh new` 都會失敗（`Read-only file system`）。不要因此改用不隔離的模式；請使用者在 `~/.codex/config.toml` 加一個權限設定檔。[`codex_setup.py`](https://github.com/seanyeh77/agent-skills/blob/main/scripts/codex_setup.py) 會照專案寫好，也讓 `.claude/` 裡擋指令的規則在 Codex 有效，先列出來給他看；手寫的話（路徑換成真的，寫完整路徑；第一行要放在檔案最上面、所有 `[…]` 之前，不然會算進別的表）：

```toml
default_permissions = "dev"

[permissions.dev]
extends = ":workspace"

[permissions.dev.filesystem]
"/完整路徑/.cache/lanes" = "write"
"/完整路徑/專案/.git" = "write"
"/完整路徑/專案/.git/hooks" = "read"
"/完整路徑/專案/.git/config" = "read"

[permissions.dev.network]
enabled = true
```

不要和 `sandbox_mode`、`[sandbox_workspace_write]` 一起寫，兩套設定只能選一套。最後兩行讓測試能開 port，也會讓指令能連外網，由使用者決定要不要。請使用者加之前，先說明三件事：

- `.git` 可寫，代理就改得了整個版本紀錄。`hooks` 和 `config` 那兩行不要省：使用者之後在沙箱外跑 git，它們的內容會用他的完整權限執行，寫得進去就等於跳得出沙箱。這擋得住意外，擋不住刻意的攻擊（還有 `commondir` 等別的路）。所以 `git config` 和連結 hook 要由使用者在沙箱外做；`lane.sh rm` 印的 `could not write config file` 不用理。
- `default_permissions` 對每個專案的對話都有效，不只這一個。
- `.cache/lanes` 裡也有其他專案的 lane，同樣變成可寫。

專案的 `.agents/` 仍是唯讀：lane 改到它底下的檔時，`lane.sh merge` 會在檢查通過後失敗（`unable to unlink old '.agents/…'`，主幹不動）。這種合併請使用者同意在沙箱外跑。

### 背景工作

沙箱裡每個指令有自己的行程空間，指令一結束，它放在背景的程序就被結束。所以：

- `scripts/bg.sh run` 和 `wait` 分成兩個指令沒有用，`wait` 會說「it was killed」。指令直接跑，等它結束；超過 5 分鐘的照樣不由代理跑，留給 `lane.sh merge`。擋下等法的 hook 叫你改用 `bg.sh` 時也一樣。
- `lane.sh` 認得出自己在 Codex 裡（`CODEX_THREAD_ID`），印的指示已經照這裡改過：不放背景，整套檢查只在 `lane.sh merge` 時跑。照它印的做，和其他地方寫的不同時以它為準。
- 高風險審查：`mutate.py` 最後每個檔印一行 `K of N caught`，加總後在報告第 4 行寫 `放錯 K/N`。

### 記憶體

`scripts/capped.sh` 在沙箱裡連不到使用者的 systemd，會印「no limit on memory」然後照跑，**沒有記憶體上限**。使用者可以讓整個 Codex 在上限裡跑（`capped.sh codex`，這時沙箱裡的指令都算在內，也不印那一行）。沒有這樣開的，會吃記憶體的指令請使用者同意在沙箱外跑，或在 `dev.json` 把 `jobs` 設成 1（測試一組一組跑）、`lanes` 設成 `"1"`（一次一個 lane，之後也不往上加；lane 根資料夾已經有 `places` 檔時以它為準，把它改成 1）。

## 只適用 Claude Code 的數字

| 這份 skill 說的 | 為什麼 | 在 Codex |
|---|---|---|
| 額度用到 75% 提醒、97% 停 | hook 讀 Claude 的 `/usage` | 沒有 hook：派代理前請使用者看 `/status`，同樣照 `額度到上限：` 那一行做 |
| 審查代理用 `sonnet` | Claude 的模型名稱 | 不指定，用這次對話的模型 |

## 沒有人替你檢查的

這些在 Claude Code 由 hook 擋，在別的工具要自己做：

- 派工訊息本身要有 `lane.sh` 的區塊（`report:` 那一行）。
- 代理交回時：報告檔存在、逐題回答固定題，提到 lane 的每個決定檔，交回不超過 1500 字；報告不放暫存目錄。審查報告前三行的格式仍由 `lane.sh merge` 檢查。
- `scripts/session_stats.py` 只讀 Claude Code 的對話紀錄，`dev-flow-log.md` 的時間改用 lane 資料夾的檔案時間估，或留空。

專案的規則檔：Codex 等工具讀 `AGENTS.md`，Claude Code 讀 `CLAUDE.md`。只留一份內容：`ln -s CLAUDE.md AGENTS.md`，一起提交。
