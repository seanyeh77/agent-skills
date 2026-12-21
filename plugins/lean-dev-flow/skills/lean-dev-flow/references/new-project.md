# 開新專案

這些機制一開始就放最便宜，等專案長大才補，要一起改測試、腳本和習慣。分三個階段，到了才做，小專案不用全做。現有專案要補，也照這個順序。

範本在 `templates/`（在這份 skill 的資料夾裡）。複製時不覆蓋專案已有的檔案，再依語言和工具調整：

```
cp -rn <skill 資料夾>/templates/. <專案>/
```

## 第一天

1. 一次問完，答案寫進 `CLAUDE.md`：做到哪一步不用問（合併、部署、推送）、程式和文件用什麼語言、跑在哪台機器、記憶體能用多少。使用者沒同意的授權不寫。
2. 填 `CLAUDE.md`，保持一頁：指令、規則、每種東西放在哪裡。細節放 `docs/`，需要時才讀。
3. 在 `dev.json` 列出測試指令，跑 `scripts/run_tests.py`。`lane.sh` 另讀三個鍵，都可以省略，省略的那一步不做，區塊會說沒做：`lane_setup`（每個新 worktree 裡跑一次，例如裝依賴；失敗就不建 lane。每次合併也在全新的 worktree 跑一次，不借用舊的：殘留的依賴會讓缺依賴的分支通過。所以用照鎖檔、讀本機快取的裝法，例如 `pnpm install --frozen-lockfile --prefer-offline`、`npm ci --prefer-offline`、`uv sync --frozen`；git 忽略而它需要的檔，從 `$LANE_MAIN`（主目錄）複製）、`lane_probe`（全部裝好後跑一次，確認瀏覽器這類工具可用）、`check`（`lane.sh merge` 把這次要合的幾段在全新的 worktree 合起來、裝依賴後跑一次，通過主幹才動；沒過而且不只一段時，它每次取一半在新的 worktree 重試，找出第一個讓它失敗的那段，只合前面通過的；找到的是最後一段時對全部再跑一次，這次通過就全部合入並說明可能是偶發（失敗的輸出留在 lane 資料夾的 `check-*.log`）；合併先於裝依賴，所以 git 的 pre-merge-commit hook 不能靠依賴）。決定檔放 `docs/decisions`（舊的 `decisions` 鍵指到別處時 `lane.sh new` 會停下說明）。前後端分成不同組，同時跑。最慢的一組放最前面。Go 要用 `go test -v` 才算得出項數。故意弄壞一項測試，要看到失敗。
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
6. 自己寫執行腳本時照 `run_tests.py` 的做法：沒列進清單、沒回報、跳過或 0 項檢查，都算失敗。分組同時跑時，慢的先跑，每次列出最慢的幾個檔案。啟動的東西都帶這次執行的標記，用自己的標籤和暫存目錄，中斷時全部停掉；被強制結束留下的，下次開始時清掉。
7. 有金額、權限這類判斷邏輯時，用 `scripts/mutate.py` 檢查測試，並把清單檔提交進專案：改到同一個檔案時直接重跑。需要先安裝套件的專案加 `--setup`。
8. 推送用 `scripts/push.py`：測試過的那一版才會推，並檢查密鑰。還沒部署就先刪掉 `scripts/deploy.sh`。
9. 提交前檢查放在 git 的 pre-commit：把 `templates/githooks/pre-commit`（複製後在專案的 `githooks/`）裡的 `check` 換成快速的型別、lint 指令，跑一次 `git config core.hooksPath githooks`。worktree 共用這個設定，lane 裡的提交也會跑。`git commit --no-verify` 會跳過它，由 `lane.sh merge` 合併前跑的 `dev.json` `check` 接住，所以 `check` 要包含這些檢查。不要用 Claude Code 的 PreToolUse hook 解析 Bash 指令來做：指令文字含那幾個字（grep、寫檔）就會誤擋，而且一段對話的 hook 管它所有的指令，在別的 repo 提交也被擋。

## 額度顯示（每台機器一次）

外掛的派工檢查在本週或 5 小時額度用到九成時，不讓 Claude 再派新的實作代理（做到一半被切斷比等重置更貴）。hook 拿不到額度，要靠狀態列寫檔給它；沒設就沒有這個保護。

1. `claude plugin list --json` 找到 lean-dev-flow 的 `installPath`，把裡面的 `templates/statusline.sh` 複製到 `~/.claude/lean-dev-flow-statusline.sh`（安裝路徑每版不同，所以複製，不直接指過去）。
2. 在 `~/.claude/settings.json` 加：`"statusLine": {"type": "command", "command": "bash ~/.claude/lean-dev-flow-statusline.sh"}`。已經有狀態列的，在原本的指令裡把輸入也交給這支腳本。
3. 重開 Claude Code，回一則訊息後，狀態列會顯示模型、脈絡和兩個額度窗口（`5h`、`7d`），`~/.claude/lean-dev-flow-usage.json` 出現。只有訂閱帳號有額度資料。

門檻用 `LEAN_DEV_FLOW_USAGE=75,90` 調（第一個說一次，第二個擋）。

## 第一次部署前

1. 填好 `scripts/deploy.sh` 的每個函式。沒填完它不會執行。它確認沒有進行中的工作、備份、換版、用真實流程檢查，失敗就自動換回舊版。
2. 換版前先讓新版做一次真的工作（`check_new`），換版後只做一次短的（`smoke`）：壞的版本不會上線，換版也快。
3. 第二次部署時，選沒有人用的時候先跑 `SMOKE=false scripts/deploy.sh`，確認真的退得回舊版（第一次還沒有舊版可退）。
4. 服務要會處理停止訊號；在容器裡是第 1 號程序時常會忽略它，每次換版就多等 10 秒。用 `docker run --init` 或 compose 的 `init: true`。
5. 在 `dev.json` 填 `image`，舊映像檔太多時會提醒。

## 開始變慢或變亂時

- `run_tests.py` 說超過時間上限：先看最慢的一組有沒有固定等待，再拆成兩組，最後才放寬上限。記憶體夠才提高 `jobs`。
- 項數增加後，把 `min_checks` 調到目前的九成五左右。
- 測試變慢、檢查變少、死碼、舊映像檔、沒清的 worktree，每次只差一點，沒有人會發現。用程式檢查（`project_check.py`），放進本來就要跑的測試、推送或部署腳本，不另外做一支要記得跑的。
- 跟 repo 裡寫死的上下限比，不跟上次比：每次多一點永遠不會超標。要放寬就改數字並提交。
- 沒問題不出聲；有問題最多 5 行，每行附處理的指令。同一行連續出現三次，就處理、改上限或刪掉那項檢查。
- 會產生暫存物的腳本自己清，例如映像檔只留目前版和上一版。
- 有第二種語言或第一次重構時，加死碼檢查和跨語言清單的比對，接進建置或部署（審查只看得到改動的部分，看不到這些）：
  - 死碼檢查門檻設為零，測試不算使用者，例外要寫原因。先調到沒有誤報再當關卡，否則很快就沒人理。
  - 跨語言或文件裡的同一份清單（狀態、錯誤碼、選項）無法共用時，用測試比對兩邊；找不到清單也要算失敗。
  - 裝好後故意各放一個錯，確認真的會響。

## 這樣做的效果怎麼看

| 面向 | 看什麼 |
|---|---|
| 穩定 | 部署後或使用者試用才發現的錯；測試重跑才過的次數 |
| 時間 | 全套測試和部署的秒數；停在問題上等使用者的時間 |
| token | 對話內容量中位數；超過 15 萬 token 前過了多久 |

記在 `dev-flow-log.md`（欄位見 `SKILL.md` 第 10 節），跟其他專案比較。範本是從一個專案的經驗整理出來的，還沒在真正的新專案用過（試行到 2027-03-31：用過一兩個新專案後，刪掉沒人用的部分）。
