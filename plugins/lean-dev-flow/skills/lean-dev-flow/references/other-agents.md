# 在 Codex 和其他工具裡用

流程、`lane.sh`、範本都是一般的 git 和腳本，照用。不同的是工具名稱、沙箱，和 Claude Code 的 hook 做的檢查。工具名稱以你這次對話實際有的為準。

## 對照

| 這份 skill 說的 | Codex | 沒有對應工具時 |
|---|---|---|
| 派 `lean-dev-flow:implementer`、`:reviewer` | `spawn_agent`，`fork_turns: "none"`；派工訊息第一行寫「先讀 <外掛資料夾>/agents/implementer.md（或 reviewer.md），照它做」，後面貼 `lane.sh` 的區塊和簡報 | 自己照 `agents/implementer.md` 做完一段並提交；審查開一個新的對話，只給它 `agents/reviewer.md` 和 `lane.sh review` 的區塊 |
| 用 SendMessage 交回意見 | `followup_task` | 在原來的對話接著修 |
| 等背景工作的通知 | `wait_agent` 等代理；指令用 `scripts/bg.sh run`、`wait` | `scripts/bg.sh` |
| 用選項視窗問 | 直接在回覆裡問，附建議 | 同左 |

`agents/` 在外掛資料夾裡，從這個檔算是 `../../../agents/`。只複製了 skill 資料夾時沒有它：到 <https://github.com/seanyeh77/agent-skills/tree/main/plugins/lean-dev-flow/agents> 讀。代理檔開頭 `---` 之間的 `tools`、`model` 是 Claude Code 的設定，略過；審查者唯讀的規則照守。

## Codex 的沙箱

預設的沙箱只能寫目前的資料夾和暫存目錄，`.git` 是唯讀：`git commit` 和 `lane.sh new` 都會失敗（`Read-only file system`）。不要因此改用不隔離的模式；請使用者在 `~/.codex/config.toml` 加一個權限設定檔（路徑換成真的，寫完整路徑）：

```toml
default_permissions = "dev"

[permissions.dev]
extends = ":workspace"

[permissions.dev.filesystem]
"/完整路徑/.cache/lanes" = "write"
"/完整路徑/專案/.git" = "write"

[permissions.dev.network]
enabled = true
```

不要和 `sandbox_mode`、`[sandbox_workspace_write]` 一起寫，兩套設定只能選一套。最後兩行讓測試能開 port，也會讓指令能連外網，由使用者決定要不要。`.git` 可寫，代表代理也改得到那個專案的 git hook。

`scripts/capped.sh` 在沙箱裡連不到使用者的 systemd，會印「no limit on memory」然後照跑，**沒有記憶體上限**。會吃記憶體的指令請使用者同意在沙箱外跑，或把 `dev.json` 的 `jobs` 設成 1、一次只開一個 lane。

## 沒有人替你檢查的

這些在 Claude Code 由 hook 擋，在別的工具要自己做：

- 派工訊息本身要有 `lane.sh` 的區塊（`report:` 那一行）。
- 代理交回時：報告檔存在、逐題回答固定題，交回不超過 1500 字。審查報告前三行的格式仍由 `lane.sh merge` 檢查。
- 額度：派實作代理前自己看剩多少；`額度到上限：` 那一行照樣有效。
- `scripts/session_stats.py` 只讀 Claude Code 的對話紀錄，`dev-flow-log.md` 的時間改用 lane 資料夾的檔案時間估，或留空。

專案的規則檔：Codex 等工具讀 `AGENTS.md`，Claude Code 讀 `CLAUDE.md`。只留一份內容：`ln -s CLAUDE.md AGENTS.md`，一起提交。
