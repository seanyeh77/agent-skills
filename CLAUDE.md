# 維護這個 repo 的 skill

每個 skill 都照這份做。`lean-dev-flow` 多出來的規則在 `scripts/lean-dev-flow-maintain.md`。

## 來源

- 這個 repo 是唯一的來源。不直接改安裝目錄或 claude.ai 上傳的副本。
- 也給 Codex 等工具用：`AGENTS.md` 是這份的連結；skill 裡寫到只有 Claude Code 有的工具時，`lean-dev-flow` 的對照在 `references/other-agents.md`，其他 skill 寫成不靠那個工具也做得到。`scripts/check_other_agents.py` 檢查清單和 frontmatter。
- 這是公開 repo：不寫私人專案名稱、路徑、客戶或個人資料。

## 回顧

使用者要求更新 skill，或指出成果不對時做：

1. 看實際紀錄，不憑印象。先跑 `scripts/skill_usage.py --since <日期>`：每次載入讀了哪幾份 references、各腳本有幾個對話用過、lean-dev-flow 的 hook 擋了幾次。長期沒人用的腳本和從沒觸發的 hook，提議刪掉。再讀相關的對話。它看不到 claude.ai 聊天和其他主機，那些要請使用者提供例子。
2. 只交觀察和結果：觀察記進清單（如 `docs/lean-dev-flow-observations.md`），累計 2 次以上、出新版時才處理，會遺失資料的一次就處理；給使用者看這一版和上一版的結果數字，不是建議清單。改 skill 那一輪不回顧。
3. 處理一項時先分類：

| 情況 | 對策 |
|---|---|
| 該用卻沒載入，或太晚載入 | 改 `description`；仍常發生才考慮 hook |
| 載入了，沒讀 `references/` | 一定要用的內容放回 `SKILL.md`，或拆成獨立的 skill |
| 讀了沒照做 | 先問這條能不能刪；不能刪的改成範本，或做幾個版本給使用者選。不再強調一次 |
| 照做了，規則本身錯 | 改掉或刪掉規則 |

4. 新的檢查、腳本、hook 先放在需要它的專案，第二個專案也要才搬進 skill；加一條就刪或併一條。hook 只判斷外掛自己產生的結構，不讀自由文字；唯一的例外是 `notify-when-needed` 的 `asked.py`（使用者要求：寫成規則仍一直問），改句型前先用過去的對話量誤抓。

## 修改與發佈

1. 改 skill。新增 plugin 時也加進 `plugins/all` 的 `dependencies`，其他機器才會自動裝上。文字風格的規則先改 `writing-style`，再搜尋其他 skill 裡同一條的寫法一起改。`<!-- shared:… -->` 之間的文字改 plugin 的 `shared/`，再跑 `scripts/sync_shared.py`。然後升它的 `plugin.json` 的 `version`。
2. `scripts/check.sh` 通過後 commit。一天內通過、之後內容沒變的測試不重跑：測試檔開頭的 `# reads:` 列出它讀的檔，只在這些檔的副本裡跑，漏列會失敗；沒有這行的，外掛的測試看那個外掛的檔案（不能讀外掛以外的），`scripts/` 的看整個 repo。全部重跑用 `scripts/run_tests.py --all 測試檔…`。訊息一律英文，格式照 `plugins/lean-dev-flow/skills/lean-dev-flow/references/commits.md`；scope 寫外掛名稱。skill 的說明文字是產品，改規則用 `feat` 或 `fix`，不是 `docs`。`scripts/push.sh` 列出會發佈的 commit 和一個代碼；看過清單，都是這次的工作、沒有私人資料，就直接帶代碼再跑一次，不用問使用者，推完在回報列出。推送到 main 後它會更新本機安裝的外掛並比對版本；以 4 結束時，照它印的指令手動更新。之後開著的 session 由 [cck](https://github.com/xian208/cck) 的觸發器換新：裝好新版就重開閒置的舊版 session，對話會接上（每台機器裝一次，指令在 README）。沒裝的機器打 `/reload-plugins`，遠端連線不能用這個指令，只能重開。hook 不用：每次都跑已安裝的最新版（`hooks/run.py`），只有 `hooks.json` 多了新的事件才要重開。曾經連發三版都沒裝上，跑的一直是舊版。其他機器由 `plugins/all/hooks/update.py` 在使用者傳訊息時更新（要打開自動更新）。
3. 每個 `SKILL.md` 最多 4,500 token（`scripts/check.sh` 估算）；`slidev-decks` 和 `pptx-decks` 已經超過，只降不升，lean-dev-flow 的程式上限也是。使用者指出成果不對時才加規則；碰到上限時一次刪掉重複和過時的，把刪了什麼列給使用者看。lean-dev-flow 的新次版本要先用它自己做過一段產品工作，不然要給理由，`push.sh` 會擋。
4. 不直接 `git push` 到 main：會跳過檢查。每個 clone 連結一次：`ln -s ../../.githooks/pre-push .git/hooks/pre-push`，`commit-msg` 也一樣：它擋下格式不對或有中日韓文字的 commit 訊息。
5. 新腳本發佈前要在一個真專案跑一次，不只跑合成輸入的測試：曾有兩個腳本只過了單元測試，在第一個真專案就是壞的。

對話壓縮後每個 skill 只保留前 5,000 token，後面的規則會消失；`scripts/check.sh` 會列出哪些章節在那之後。重要的放前面。`slidev-decks` 和 `pptx-decks` 比這長，所以順序固定：要靠判斷的規則在前，檢查程式會抓的和查得到的數值（外觀、圖表）在後，`check.sh` 會擋下排錯的章節和不見的關鍵句。加規則前，先想能不能寫進檢查腳本（Slidev 是 `check_slides.py`，PowerPoint 是 `check_pptx.py`）。只在特定情況用到的放 `references/`，並讓腳本在那一步印出檔名，因為光靠文字指路常常沒人讀。
