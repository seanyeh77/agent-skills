# 維護這個 repo 的 skill

每個 skill 都照這份做。`lean-dev-flow` 另有自己的交付後回顧（它的 `references/maintain.md`）。

## 來源

- 這個 repo 是唯一的來源。不直接改安裝目錄或 claude.ai 上傳的副本。
- 這是公開 repo：不寫私人專案名稱、路徑、客戶或個人資料。

## 回顧

使用者要求更新 skill，或指出成果不對時做：

1. 看實際紀錄，不憑印象。先跑 `scripts/skill_usage.py --since <日期>`：每次載入讀了哪幾份 references、各腳本有幾個對話用過、lean-dev-flow 的 hook 擋了幾次。長期沒人用的腳本和從沒觸發的 hook，提議刪掉。再讀相關的對話。它看不到 claude.ai 聊天和其他主機，那些要請使用者提供例子。
2. 每個問題先分類，對策不同：

| 情況 | 對策 |
|---|---|
| 該用卻沒載入，或太晚載入 | 改 `description`；仍常發生才考慮 hook |
| 載入了，沒讀 `references/` | 一定要用的內容放回 `SKILL.md`，或拆成獨立的 skill |
| 讀了沒照做 | 能判斷對錯的改成檢查腳本；不能的改成範本，或做幾個版本給使用者選。不再強調一次 |
| 照做了，規則本身錯 | 改掉或刪掉規則 |

3. 最多提 5 項，每項附這次的依據和預期效果。使用者同意後才改。
4. 同樣的問題出現兩次才加規則；加一條就找一條合併或刪掉。會遺失資料的例外，一次就加。

## 修改與發佈

1. 改 skill。新增 plugin 時也加進 `plugins/all` 的 `dependencies`，其他機器才會自動裝上。`<!-- shared:… -->` 之間的文字改 plugin 的 `shared/`，再跑 `scripts/sync_shared.py`。然後升它的 `plugin.json` 的 `version`。
2. `scripts/check.sh` 通過後 commit。`scripts/push.sh` 列出會發佈的 commit 和一個代碼；把清單給使用者看，同意後才帶代碼再跑一次。推送到 main 後它會更新本機安裝的外掛並比對版本；以 4 結束時，照它印的指令手動更新。之後開著的 session 打 `/reload-plugins`。hook 不用：每次都跑已安裝的最新版（`hooks/run.py`），只有 `hooks.json` 多了新的事件才要重開。曾經連發三版都沒裝上，跑的一直是舊版。其他機器靠 marketplace 的自動更新拿到新版。
3. 字數上限在 `scripts/check.sh`，只降不升。
4. 新腳本發佈前要在一個真專案跑一次，不只跑合成輸入的測試：曾有兩個腳本只過了單元測試，在第一個真專案就是壞的。

對話壓縮後每個 skill 只保留前 5,000 token，後面的規則會消失；`scripts/check.sh` 會列出哪些章節在那之後。重要的放前面。`slidev-decks` 和 `pptx-decks` 比這長，所以順序固定：要靠判斷的規則在前，檢查程式會抓的和查得到的數值（外觀、圖表）在後，`check.sh` 會擋下排錯的章節和不見的關鍵句。加規則前，先想能不能寫進檢查腳本（Slidev 是 `check_slides.py`，PowerPoint 是 `check_pptx.py`）。只在特定情況用到的放 `references/`，並讓腳本在那一步印出檔名，因為光靠文字指路常常沒人讀。
