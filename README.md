# agent-skills

SeanYeh 的 agent skills（SKILL.md 格式），同時整理成 Claude Code plugin marketplace（名稱 `seanyeh77-skills`）。每個 plugin 可以單獨安裝；`teaching-materials-style` 含四個 skill，其他各一個。

| Plugin | 用途 |
|---|---|
| `teaching-materials-style` | 簡報與文件風格（不限教學），分四個 skill：`slidev-decks`（Slidev 投影片）、`pptx-decks`（PowerPoint）、`motion-canvas`（動畫）、`teaching-materials-style`（文件、筆記和各種工具畫的圖） |
| `google-calendar-schedule-entry` | 把課表、作業與考試截止日加到 Google Calendar |
| `bash-terminal-progress-ui` | bash 腳本與安裝程式的 spinner / 進度 UI |
| `ui-design-system` | 前端設計系統：網頁、Dashboard、前端介面與 HTML 頁面（規則與元件在 [seanyeh77/ui-design-system](https://github.com/seanyeh77/ui-design-system)） |
| `lean-dev-flow` | 整套開發流程：先用假畫面確認、一批只做一件事、依風險驗證與審查、做完就給使用者試 |

## 安裝（Claude Code）

```bash
claude plugin marketplace add seanyeh77/agent-skills
claude plugin install teaching-materials-style@seanyeh77-skills
claude plugin install google-calendar-schedule-entry@seanyeh77-skills
claude plugin install bash-terminal-progress-ui@seanyeh77-skills
claude plugin install ui-design-system@seanyeh77-skills
claude plugin install lean-dev-flow@seanyeh77-skills
```

在 session 裡也可以用 `/plugin marketplace add` 和 `/plugin install`。

更新：

```bash
claude plugin marketplace update seanyeh77-skills
claude plugin update lean-dev-flow@seanyeh77-skills   # 每個裝了的外掛各一次，然後重開 Claude Code
```

只更新 marketplace 不會換掉已安裝的版本；`claude plugin list` 可以看目前裝的是哪一版。

`lean-dev-flow` 另外裝了幾個 hook，都只讀寫本機的檔案，不對外傳送，需要 `python3`，沒有就不動作。每個都可以用環境變數設 `off` 關閉：

- 對話超過約 25 萬 token 時提醒 Claude 一次（跑 `lane.sh status`、把它印的路徑給你，開新對話接著做）。在環境變數設 `LEAN_DEV_FLOW_CONTEXT=off` 可關閉，設 `200000` 或 `150000,250000` 可改門檻。
- 開始或 `/clear` 時，載入的 skill 若比本機的另一份舊，印一行說明怎麼更新。在環境變數 `LEAN_DEV_FLOW_SOURCE` 填這個 repo 的 clone 路徑，也會和它的 `origin/main` 比；設 `off` 可關閉。本機還沒有任何一份新版時，它不會知道。
- 擋下不會結束的等法（`LEAN_DEV_FLOW_WAIT`）。
- 外掛的代理交回超過 8 行、沒有報告檔或缺題時退回，最多兩次（`LEAN_DEV_FLOW_HANDBACK`；只在 auto 模式有作用）。
- 派代理前檢查：額度九成以上或對話 30 萬 token 以上不派新的實作代理、外掛代理的簡報要有 `lane.sh` 的區塊、載入的外掛比已安裝的舊時說一次（`LEAN_DEV_FLOW_DISPATCH`）。額度要靠 `templates/statusline.sh` 寫檔，設法見 `references/new-project.md`。
- 有 lane 進行中時，主對話不能改程式檔、手動 `git merge` 或 `sed -i`，合併改用 `lane.sh merge`（`LEAN_DEV_FLOW_COORDINATOR`）。
- 要你做決定的訊息用了三個以上程式名稱、或沒寫同意後做到哪一步時，退回重寫一次（`LEAN_DEV_FLOW_ASK`）。

它也帶三個代理定義（`implementer`、`reviewer`、`fixer`），共用同一份「怎麼壞」固定題和只交回 8 行的回報規則；`reviewer` 用 Sonnet，唯讀但可以跑測試。

它也附新專案的範本（`skills/lean-dev-flow/templates/`）：`CLAUDE.md`、同時跑測試並檢查時間和項數的腳本、推送前查密鑰、失敗會自動退回的部署骨架。在 Linux 上測過，還沒在 macOS 試過。

## 安裝（Claude Desktop / claude.ai）

- Desktop：在 plugin 設定加入 marketplace，指向 `seanyeh77/agent-skills`。
- 網頁版：把 `plugins/<plugin>/skills/<skill>/` 這個資料夾壓成 zip 上傳，一個 skill 一個 zip。

## 其他 agent 工具

skill 本體是 `plugins/<plugin>/skills/<skill>/` 這個資料夾，支援 SKILL.md 的工具都能直接用。clone 之後把資料夾 symlink 到該工具讀 skills 的目錄即可，例如：

```bash
git clone https://github.com/seanyeh77/agent-skills.git ~/agent-skills
ln -s ~/agent-skills/plugins/<plugin>/skills/<skill> <工具的 skills 目錄>/<skill>
```

## 結構

```
.claude-plugin/marketplace.json        marketplace 清單
plugins/<plugin>/.claude-plugin/plugin.json
plugins/<plugin>/skills/<skill>/SKILL.md  skill 本體
plugins/<plugin>/shared/*.md           多個 skill 共用的文字，由 scripts/sync_shared.py 寫進各個 SKILL.md
```

新增 skill：照同樣結構新增 `plugins/<plugin>/`，在 `marketplace.json` 的 `plugins` 加一筆，然後跑：

```bash
scripts/check.sh   # 格式、字數上限、hook 測試、版本號
scripts/push.sh    # 列出會發佈的 commit 和代碼；帶代碼再跑，檢查通過才推送
```

維護方式（回顧、規則的增減、發佈）寫在 [CLAUDE.md](CLAUDE.md)，每個 skill 都一樣。

修改 skill 後把 `plugin.json` 的 `version` 往上加，已安裝的人執行 update 才會拿到新版。
