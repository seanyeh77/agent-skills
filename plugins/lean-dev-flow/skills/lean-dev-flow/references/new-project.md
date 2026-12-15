# 開新專案

這些機制一開始就放最便宜，等專案長大才補，要一起改測試、腳本和習慣。分三個階段，到了才做，小專案不用全做。現有專案要補，也照這個順序。

範本在 `templates/`（在這份 skill 的資料夾裡）。複製時不覆蓋專案已有的檔案，再依語言和工具調整：

```
cp -rn <skill 資料夾>/templates/. <專案>/
```

## 第一天

1. 一次問完，答案寫進 `CLAUDE.md`：做到哪一步不用問（合併、部署、推送）、程式和文件用什麼語言、跑在哪台機器、記憶體能用多少。使用者沒同意的授權不寫。
2. 填 `CLAUDE.md`，保持一頁：指令、規則、每種東西放在哪裡。細節放 `docs/`，需要時才讀。
3. 在 `dev.json` 列出測試指令，跑 `scripts/run_tests.py`。前後端分成不同組，同時跑。最慢的一組放最前面。Go 要用 `go test -v` 才算得出項數。故意弄壞一項測試，要看到失敗。
4. 準備一個共用的等待函式，測試一律用它，不用固定秒數的 sleep：

   ```python
   def wait_for(ready, sec=30):
       end = time.monotonic() + sec
       while not (r := ready()):
           assert time.monotonic() < end, "timed out"
           time.sleep(0.05)
       return r
   ```
5. 測試的 port 用 `TEST_PORT`、暫存和資料庫放 `TEST_TMP`，之後才能分組同時跑，也能在兩個 worktree 各跑各的。
6. 有金額、權限這類判斷邏輯時，用 `scripts/mutate.py` 檢查測試，並把清單檔提交進專案：改到同一個檔案時直接重跑。需要先安裝套件的專案加 `--setup`。
7. 推送用 `scripts/push.py`：測試過的那一版才會推，並檢查密鑰。還沒部署就先刪掉 `scripts/deploy.sh`。

## 額度顯示（每台機器一次）

外掛的派工檢查在本週或 5 小時額度用到九成時，不讓 Claude 再派新的實作代理（做到一半被切斷比等重置更貴）。hook 拿不到額度，要靠狀態列寫檔給它；沒設就沒有這個保護。

1. `claude plugin list --json` 找到 lean-dev-flow 的 `installPath`，把裡面的 `templates/statusline.sh` 複製到 `~/.claude/lean-dev-flow-statusline.sh`（安裝路徑每版不同，所以複製，不直接指過去）。
2. 在 `~/.claude/settings.json` 加：`"statusLine": {"type": "command", "command": "bash ~/.claude/lean-dev-flow-statusline.sh"}`。已經有狀態列的，在原本的指令裡把輸入也交給這支腳本。
3. 重開 Claude Code，回一則訊息後，狀態列會顯示模型、脈絡和兩個額度窗口（`5h`、`7d`），`~/.claude/lean-dev-flow-usage.json` 出現。只有訂閱帳號有額度資料。

門檻用 `LEAN_DEV_FLOW_USAGE=75,90` 調（第一個說一次，第二個擋）。

## 第一次部署前

1. 填好 `scripts/deploy.sh` 的每個函式。沒填完它不會執行。
2. 換版前先讓新版做一次真的工作（`check_new`），換版後只做一次短的（`smoke`）：壞的版本不會上線，換版也快。
3. 第二次部署時，選沒有人用的時候先跑 `SMOKE=false scripts/deploy.sh`，確認真的退得回舊版（第一次還沒有舊版可退）。
4. 服務要會處理停止訊號；在容器裡是第 1 號程序時常會忽略它，每次換版就多等 10 秒。用 `docker run --init` 或 compose 的 `init: true`。
5. 在 `dev.json` 填 `image`，舊映像檔太多時會提醒。

## 開始變慢或變亂時

- `run_tests.py` 說超過時間上限：先看最慢的一組有沒有固定等待，再拆成兩組，最後才放寬上限。記憶體夠才提高 `jobs`。
- 項數增加後，把 `min_checks` 調到目前的九成五左右。
- 死碼檢查和跨語言清單的比對（見 `SKILL.md` 第 8 節），在有第二種語言或第一次重構時加。
- `project_check.py` 同一行一直出現：處理、改上限或刪掉那項檢查。

## 這樣做的效果怎麼看

| 面向 | 看什麼 |
|---|---|
| 穩定 | 部署後或使用者試用才發現的錯；測試重跑才過的次數 |
| 時間 | 全套測試和部署的秒數；停在問題上等使用者的時間 |
| token | 對話內容量中位數；超過 15 萬 token 前過了多久 |

記在 `dev-flow-log.md`（見 `maintain.md`），跟其他專案比較。範本是從一個專案的經驗整理出來的，還沒在真正的新專案用過（試行：用過一兩個新專案後，刪掉沒人用的部分）。
