# 維護 lean-dev-flow

給維護者看，不隨外掛發佈。整個 repo 的規則在 `CLAUDE.md`，這裡只寫 lean-dev-flow 多出來的部分。

## 節奏

- 新的次版本（x.Y.0）要先用它自己做完一段真的產品工作、在流程紀錄記一列，才發佈；沒有時，使用者給一句理由也能發（`scripts/push.sh --because`），理由會留下來。「一段」至少是一條 lane 用這一版從建立、審查到合進專案主幹，而且專案的檢查通過。試用：`claude --plugin-dir <worktree>/plugins/lean-dev-flow`，開工前先看 `session_stats.py` 第一行是不是這一版。
- 兩個次版本之間只收「外掛弄壞了工作」的修正（資料遺失、該過的被擋、腳本印錯），只升修正號（x.y.Z），要附真的對話裡的重現。
- 改外掛那一輪不做流程回顧，只跑 `scripts/check.sh`。新東西先長在專案（`CLAUDE.md` 回顧第 4 點）。

## 流程紀錄

每個專案在 `docs/dev-flow-log.md` 放一張表，一列一次交付。欄位只在 `SKILL.md` 第 10 節寫一次，`push.sh` 依表頭名稱讀「類型」和「外掛版本」兩欄。`push.sh` 讀哪些紀錄檔，寫在本機的 `~/.config/agent-skills/delivery-logs`（或環境變數 `AGENT_SKILLS_DELIVERY_LOGS` 指的檔），一行一個路徑，不進版控。

## 回顧：只交觀察

- 產品交付後可以回顧。專案自己能解的（專案的 `CLAUDE.md`、腳本、設定）當場在專案做。
- 跟外掛有關的，只在 `docs/lean-dev-flow-observations.md` 記一行：同一項已經在表上就把次數加一、改最近日期，不另開一行。不寫做法、不寫建議。
- 出新版時才看那張表，只處理在 2 次以上交付出現過的。會遺失資料的例外，一次就處理。
- 給使用者看的是一張結果表：這一版跑過的幾次交付，和上一版同欄位的數字比較好還是壞，最多加一個問題。使用者判斷結果，不逐項判斷做法。
- 要事實時：`python3 scripts/retro_facts.py --out <檔> --since <時間> --lanes <lanes 資料夾>`（`--since` 由人給）；派代理用 `scripts/lean-dev-flow-retro.md` 的簡報。

## 處理一項觀察

依序問，前面成立就停：

1. 這條能不能刪？過時、和實測不符、或沒人照做的規則與 hook，先提議刪掉。
2. 能不能讓錯不可能發生（同一個值只放一處、由產生的一端保證格式）？
3. 只有一個專案需要：放在那個專案。
4. 都不行才改外掛。加一條就找一條合併或刪掉。

## 上限

`scripts/check.sh` 有四個只降不升的上限：`SKILL.md` 字數、非測試程式總行數、hook 數、`lane.sh` 子指令數。要加東西就先拿掉東西；刪了之後把數字調低。還沒驗證的規則標「試行到 <日期>」，過期 `check.sh` 會失敗。

## 數字的讀法

```
python3 <skill 資料夾>/scripts/session_stats.py [對話紀錄.jsonl] --since 2026-01-31T14:00 --until 2026-01-31T15:00
git log --no-merges --format= --name-only <開工前的 commit>..HEAD | sort | uniq -c | sort -rn | head   # 一直重做的檔案
```

不給路徑時，讀目前目錄最新的一份。第一行是載入的外掛版本，跟 repo 不同就是跑了舊版，那次的數字不能拿來評這一版。

| 數字 | 意思 | 偏高時先看 |
|---|---|---|
| model | 模型在思考和產出 | 寫了太多、改寫好幾次、重複讀檔 |
| tools | 前景指令在跑 | 能不能放背景、拆開或變快；哪個指令最久，看 nobody wrote 下面的清單 |
| background | 沒事做，在等背景工作 | 有沒有可以同時做的事 |
| user, after a question | 停在問題上等使用者 | 能不能在工作開始前先問 |
| nobody wrote | 沒有任何模型在寫，只剩指令或背景工作在跑，佔扣掉使用者後的比例（重新接上的對話有時少一則使用者訊息，這時偏低） | 目標 25%。下面列出時間花在哪些指令，從第一個指令開始縮短（nothing ran 是額度用完或等代理啟動，不是指令）（`faster-checks.md`）；同一時間有沒有別的段可以寫 |
| context | 有幾次回答時對話內容超過 15 萬 token | 讀檔能不能交給代理 |
| at once | 代理同時進行的程度，1.0 是完全排隊 | 有沒有互不依賴卻排隊的工作 |
| reviews of the same file、同一個檔案 3 個以上的 commit | 同一個地方一直重做 | 回到設計，拿掉一直出錯的那個判斷 |

紀錄是內部格式，可能隨版本改變；數字和印象不合時抽一段核對。1.10.0 以前的 model 多算了等代理的時間，不能拿來比。

`scripts/lean-dev-flow-evidence.md` 是到 1.22.0 為止各條規則的實測依據，只留作歷史，不再更新。
