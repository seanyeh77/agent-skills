# 專案名稱

一句話：這是什麼、給誰用、主要由哪幾部分組成。

## 指令

| 做什麼 | 指令 | 時間 |
|---|---|---|
| 改動中：相關的一組測試（只印摘要） | `scripts/run_tests.py --only backend` | |
| 合併（自己跑整套檢查；它和審查都過了才動） | lean-dev-flow 的 `lane.sh merge`，不用 `git merge` | |
| 推送（先測試、查密鑰） | `scripts/push.py`，不直接用 `git push` | |

## 固定授權

使用者在（日期）同意，做完再回報，不用先問：

- （例如：測試全過後部署和推送。沒談過就留空，不自己填。）

仍然先問：刪除資料或備份、改資料庫結構、公開的 repo、主機設定和其他服務。

## 規則

- 測試等事情發生，不等固定秒數；port 用 `TEST_PORT`，暫存用 `TEST_TMP`。
- 吃記憶體的指令（單獨跑測試、瀏覽器、建置、臨時的探針）前面加 `sh scripts/capped.sh`；它管不到容器，`docker run` 一律加 `--memory`。
- commit 訊息用英文，照 Conventional Commits：`<type>(<scope>): <subject>`。

## 東西放在哪裡

新增常數、清單或共用函式前先搜尋；同一件事只放一處。

| 什麼 | 唯一的位置 |
|---|---|
| | |
