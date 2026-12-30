# agent-skills

SeanYeh 的 agent skills（SKILL.md 格式），同時整理成 Claude Code plugin marketplace（名稱 `seanyeh77-skills`）。每個 plugin 可以單獨安裝；`teaching-materials-style` 含四個 skill，`notify-when-needed` 沒有 skill（只有 hook），其他各一個。

| Plugin | 用途 |
|---|---|
| `writing-style` | 文字風格：所有給人看的文字都適用的規則，加上簡報、筆記、圖、介面、README、註解、commit、通知各一節。其他 skill 寫字時會載入它 |
| `teaching-materials-style` | 簡報與文件風格（不限教學），分四個 skill：`slidev-decks`（Slidev 投影片）、`pptx-decks`（PowerPoint）、`motion-canvas`（動畫）、`teaching-materials-style`（文件、筆記和各種工具畫的圖） |
| `google-calendar-schedule-entry` | 把課表、作業與考試截止日加到 Google Calendar |
| `bash-terminal-progress-ui` | 終端機程式的外觀：顏色與符號、方向鍵選單、提問、spinner 與進度 |
| `ui-design-system` | 前端設計系統：網頁、Dashboard、前端介面與 HTML 頁面（規則與元件在 [seanyeh77/ui-design-system](https://github.com/seanyeh77/ui-design-system)） |
| `lean-dev-flow` | 整套開發流程：先用假畫面確認、一批只做一件事、依風險驗證與審查、做完就給使用者試 |
| `guided-learning` | 學習對話：想弄懂一個概念、公式或演算法時，從直覺、推導到應用，一次一個概念，用提問確認真的理解；答錯時給提示，不直接公布答案，說「直接告訴我」就會直接講 |
| `course-coach` | 課程學習：把章節拆成單元、診斷會不會、補缺口、練習、模擬考和評分。只在 `~/study/`（`STUDY_DIR` 可以改）記每個單元目前的狀態，不留題目和作答歷史；複習間隔和弱點由腳本計算 |
| `notify-when-needed` | 通知（桌面通知，開著遠端連線時也推到手機）只在需要你時發：真的做完、或要你回答才能繼續；還在等子代理或背景工作時不發。背景工作做完叫醒 Claude、它卻忘了發時，停下來前會提醒它一次。也讓 Claude 開始做之後不停下來問：交代的事做到最後，包括 commit、合併，以及檢查通過後推送到原本的遠端（公開的 repo 也會直接推），替你決定的列在回報裡；回覆以「要我推送嗎」這類徵求同意的話結尾時，會擋下來要它重想，不需要你同意的就直接做（它不會代替你同意）；強制推送、部署、刪除和其他退不回來的事仍然先問（關閉：`NOTIFY_WHEN_NEEDED_KEEP_GOING=off`）。裝好就在 `~/.claude/settings.json` 打開你沒設過的三個設定：Claude 決定時推播、需要你處理時推播、每個 session 都開遠端連線（下一個 session 起生效；手機和網頁都能連進這台電腦的 session）。自己設過的不動，在 `/config` 關掉後不會再打開。關閉：`NOTIFY_WHEN_NEEDED=off`（用 `claude -p` 跑腳本時建議加上，不然提醒後的那一句會變成最後的輸出）；只關自動設定：`NOTIFY_WHEN_NEEDED_SETTINGS=off` |

## 安裝（Claude Code）

```bash
claude plugin marketplace add seanyeh77/agent-skills
claude plugin install all@seanyeh77-skills   # 全部；或只裝一個，例如 lean-dev-flow@seanyeh77-skills
```

接著**打開自動更新**，不然會一直停在現在這一版（別人的 marketplace 預設是關的）。兩種方法選一個：

- 在 session 裡打 `/plugin`，到 Marketplaces 分頁選 `seanyeh77-skills`，打開自動更新。
- 在 `~/.claude/settings.json` 的 `extraKnownMarketplaces.seanyeh77-skills` 加上 `"autoUpdate": true`。

在 session 裡也可以用 `/plugin marketplace add` 和 `/plugin install`。`all` 本身沒有 skill：把其他 plugin 列成依賴，所以以後新增的 plugin 也會跟著裝上；另有檢查新版和搬移暫存檔的 hook（見下面兩段）。

更新：Claude Code 只在 session 啟動後不久檢查一次，開好幾天的 session 不會再查。裝了 `all`（1.2.0 起）並打開自動更新的機器，你每次傳訊息時會在背景問 GitHub 有沒有新版（`git ls-remote`，每台最多一分鐘一次，不傳任何資料），有就更新從這裡裝的每個 plugin；之後傳訊息時，每個 session 會提醒 Claude 一次，下一件工作前改讀新版的 skill。需要 Linux 或 macOS、`git` 和 `python3`；檢查或更新失敗時，原因在 `~/.claude/agent-skills-update/seanyeh77-skills/last-error`。關閉：在 `~/.claude/settings.json` 的 `env` 加上 `"AGENT_SKILLS_UPDATE": "off"`。已讀進對話的 skill 內容不會自己變；要讓外掛的每個部分都換新（例如新增的 hook），已開著的 session 要重開（在本機終端機裡也可以打 `/reload-plugins`，遠端連線不能用），或讓下面的 cck 自動重開。手動更新：

```bash
claude plugin marketplace update seanyeh77-skills
claude plugin update all@seanyeh77-skills   # 也會裝上新加入的 plugin；其他已裝的 plugin 各跑一次
```

暫存檔：有些 Linux 把 `/tmp` 放在記憶體裡，Claude Code 的暫存檔一多，其他程式會因為記憶體不足被中斷。`all`（1.4.0 起）在這種主機上，會在你的 `settings.json` 設定 `CLAUDE_CODE_TMPDIR`，把之後新開的 session 的暫存檔放到 `~/.cache/claude-scratch`，每天刪一次 7 天沒用過的 session 的檔案。你自己設過就不動。關閉：`AGENT_SKILLS_SCRATCH=off`，並刪掉設定檔裡的那一行。

`claude plugin list` 可以看目前裝的是哪一版。已經讀進對話的 skill 內容不會變，要打 `/reload-plugins`，但遠端連線（Remote Control）不能用這個指令。lean-dev-flow 的 hook 不用：每次執行都找已安裝的最新版，只有新增一種事件時才要重開 Claude Code（從 1.20.0 起；從更舊的版本升上來要重開一次）。

讓開著的 session 自動換新（Linux，需要 systemd）：用 [cck](https://github.com/xian208/cck) 裝一個觸發器，每台機器一次。Claude Code 裝好新版外掛後，它會重開還在用舊版的 session，對話會接上；忙碌、有草稿或閒置不到 10 分鐘的會等。遠端連線也適用。

```bash
uv tool install git+https://github.com/xian208/cck
cck trigger install --plugins-from seanyeh77-skills   # 查看用 cck trigger status，移除用 cck trigger remove
```

`lean-dev-flow` 另外裝了幾個 hook，都只讀寫本機的檔案，不對外傳送，需要 `python3`，沒有就不動作。每個都可以用環境變數設 `off` 關閉：

- 開始或 `/clear` 時，載入的 skill 若比本機的另一份舊，印一行說明（`LEAN_DEV_FLOW_SOURCE`）。它不找本機還沒有的新版，那由 `all` 做。
- 擋下不會結束的等法（`LEAN_DEV_FLOW_WAIT`）。
- 外掛的代理交回超過 1500 字、沒有報告檔、缺題或報告沒提到 lane 的決定檔時退回，最多兩次（`LEAN_DEV_FLOW_HANDBACK`；只在 auto 模式有作用）。
- 派代理前檢查：額度用到 97% 起先不派新的實作代理，重置後接著做（計畫寫「額度到上限：繼續」或「關鍵路徑」時到用滿才停），用到 75% 起請 Claude 用 `CronCreate` 排好重置後自己接著做（對話要開著），每週用到 90% 時提醒一次可以用額度重置，外掛代理的簡報要有 `lane.sh` 的區塊（`LEAN_DEV_FLOW_DISPATCH`）。額度是派實作代理和這個外掛的代理前跑 `claude -p /usage` 讀的（約 4 秒，和對話裡的 `/usage` 同一份數字）。

上面的 hook 每次擋下或提醒時，在 `~/.claude/lean-dev-flow-hooks.log` 記一行：時間、哪個 hook、擋下或提醒、session id，不記內容。`scripts/skill_usage.py` 會統計次數。設 `LEAN_DEV_FLOW_LOG=off` 不記。

合併用 `lane.sh merge`。主幹只有在兩件事都成立時才動：每一段目前的 commit 都審過、擋合併 0，而且專案 `dev.json` 的 `check`（一個指令跑完所有檢查，含把真的程式啟動一次）在合起來的結果上通過；例外要寫原因（`--no-review`、`--no-check`），會記下來。整套檢查只由它在自己的副本上跑，一起合的每一段都有提交時，就在審查旁邊先開始；同一個 repo 一次跑一套，同樣的內容 24 小時內通過過就不重跑，指令被停掉再跑一次會接上，超過 `check_minutes`（預設 10 分鐘）就停。高風險的段（`lane.sh review --high`）審查者還要自己放至少 3 個錯，沒被測試抓到的逐項列出才合。`lane.sh status` 會標出不經它的合併。

它也帶兩個代理定義：`implementer`（從寫到修完）、`reviewer`（獨立審查）共用同一份「怎麼壞」固定題和回報規則（交回約 8 行、1500 字內），`reviewer` 用 Sonnet，唯讀但可以跑測試。

它也附新專案的範本（`skills/lean-dev-flow/templates/`）：`CLAUDE.md`、同時跑測試並檢查時間和項數的腳本、替指令加記憶體上限的 `capped.sh`、推送前查密鑰、失敗會自動退回的部署骨架。在 Linux 上測過，還沒在 macOS 試過。

記憶體上限（1.37.0 起）：範本的 `run_tests.py` 讓每一組測試都經過 `scripts/capped.sh`，其他吃記憶體的指令自己加：`scripts/capped.sh pnpm build`。這台電腦上同時經過它的指令，合計不超過 `dev.json` 的 `memory`（`"6G"`、`"800M"` 或 `"50%"`，沒寫是主機的一半；幾個專案寫的不同時，以最後啟動的為準），也不用 swap；超過時只結束裡面的程式。

- 管不到容器（`docker run` 要加 `--memory`、compose 要寫 `mem_limit`），也管不到沒有經過它的指令。
- 要有使用者的 systemd。沒有時（macOS、容器、多數 CI）印一行「no limit on memory」，照樣跑。
- 已經在用範本的專案不會自動換新：把 `run_tests.py` 和 `capped.sh` 一起複製過去，少了 `capped.sh` 每一組測試都會失敗。

## 安裝（Claude Desktop / claude.ai）

- Desktop：在 plugin 設定加入 marketplace，指向 `seanyeh77/agent-skills`。
- 網頁版：把 `plugins/<plugin>/skills/<skill>/` 這個資料夾壓成 zip 上傳，一個 skill 一個 zip。

## 安裝（Codex）

```bash
codex plugin marketplace add seanyeh77/agent-skills
codex plugin add lean-dev-flow@seanyeh77-skills        # 每個外掛各裝一次
codex plugin add writing-style@seanyeh77-skills
codex plugin add teaching-materials-style@seanyeh77-skills
codex plugin add ui-design-system@seanyeh77-skills
codex plugin add bash-terminal-progress-ui@seanyeh77-skills
codex plugin add google-calendar-schedule-entry@seanyeh77-skills
codex plugin add guided-learning@seanyeh77-skills
codex plugin add course-coach@seanyeh77-skills
codex plugin add notify-when-needed@seanyeh77-skills
```

裝好後開新的對話。更新不用做：Codex 開始對話時會自己抓新版（實測過）；要馬上更新就跑 `codex plugin marketplace upgrade seanyeh77-skills`。用 codex-cli 0.180.0 和免費帳號，在很小的專案實際做過兩段（一段是高風險審查）：自己載入 `lean-dev-flow`，照 `lane.sh` 開分支、提交、另開代理審查、檢查後合併。`lane.sh` 認得出自己在 Codex 裡，印的指示會跟著換。更大的工作還沒試過。

- 沒有 `all`：它的 hook 只更新 Claude Code 的外掛。
- `notify-when-needed` 的 hook 也要你看過並信任才會跑。
- `lean-dev-flow` 的 hook 要你在 Codex 裡看過並信任才會跑；其中只有「擋下不會結束的等法」有作用。它的代理、沙箱設定和其他差別寫在 [`other-agents.md`](plugins/lean-dev-flow/skills/lean-dev-flow/references/other-agents.md)：**預設的沙箱擋住 `git commit` 和 `lane.sh`，要先照它設定**；設定的腳本和記憶體上限的做法在下面「從 Claude Code 搬到 Codex」；背景工作不會留到下一個指令。

通知用 Codex 自己的：一輪結束、而你沒看著那個視窗時就會通知，但在 tmux 裡它預設只響鈴。`notify-when-needed` 會把它改成有文字的桌面通知：在 `~/.codex/config.toml` 的 `[tui]` 加上 `notification_method = "osc9"`，下一個對話起生效。只在 tmux 裡、終端機是 Ghostty、iTerm2、WezTerm 或 kitty、tmux 開了 `allow-passthrough` 和 `focus-events`（Codex 靠它知道你有沒有在看）、而且你沒設過任何通知設定時才改；需要 Python 3.11。這一行對所有終端機都有效：之後改在不支援的終端機（例如 VS Code 內建的）跑 Codex，會連鈴聲也沒有。不要的話把它改成 `"bel"`；直接刪掉的話，下一個對話又會加上。它不會判斷是不是真的需要你，也不會推到手機。

### 從 Claude Code 搬到 Codex

兩邊可以並用，下面都不改 Claude Code 的設定。

1. 照上面裝外掛。
2. 在這個 repo 的 clone 裡跑設定腳本。它先列出要加的內容和風險，加上 `--write` 才寫入：

   ```bash
   scripts/codex_setup.py ~/code/專案一 ~/code/專案二
   ```

   - Codex 會讀專案的 `CLAUDE.md`，不用另外複製成 `AGENTS.md`。
   - `git commit` 和 `lane.sh` 在它的沙箱裡能用；`.git/hooks`、`.git/config`、`.claude/` 和 git hook 連結到的檔仍然不能寫。lane 改到這些檔時，由你在沙箱外合併。這擋得住意外，擋不住刻意的攻擊：寫得進 `.git` 就仍有辦法讓你在沙箱外跑的 git 執行指令。
   - 這些專案的 `.claude/` 裡擋指令的 hook 和禁止規則，加上 `~/.claude` 裡的，在 Codex 也會擋。這些 hook 在唯讀、不能連網的沙箱裡跑，所以會寫檔的 hook 會失敗，失敗就擋下指令（規則還是只有一份；`scripts/claude_rules.py` 會複製到 `~/.codex/`，更新這個 repo 後再跑一次設定）。Codex 會問你一次要不要信任它；**沒信任之前不會擋**。不適用的規則會列出來。
   - 狀態列顯示 5 小時和一週的用量還剩多少（你沒設過狀態列才加）。
   - 測試要開 port 或連外網時加 `--network`。
3. 要有記憶體上限，就讓整個 Codex 在上限裡跑（主機記憶體的一半；超過時只結束裡面的程式；要用 D-Bus 的指令如 `systemctl --user` 在裡面不能用）。在 `~/.bashrc` 加上，路徑換成你的 clone：

   ```bash
   alias codex='~/code/agent-skills/plugins/lean-dev-flow/skills/lean-dev-flow/templates/scripts/capped.sh codex'
   ```

4. 在 Codex 打 `/import`，選 Claude Code：搬記憶、近期對話和其他外掛。不要選 hook 和 `AGENTS.md`（第 2 步已經處理，會重複），也不要選名為 `synced` 的 skill（claude.ai 同步下來的）。
5. 先用小專案試。

## 其他 agent 工具

skill 本體是 `plugins/<plugin>/skills/<skill>/` 這個資料夾，照開放的 [Agent Skills](https://agentskills.io/specification) 格式。用 [`skills`](https://github.com/vercel-labs/skills) 安裝程式：

```bash
npx skills add seanyeh77/agent-skills --list                          # 有哪些
npx skills add seanyeh77/agent-skills -g --skill slidev-decks         # 裝一個，會問要裝到哪些工具
npx skills update -g                                                  # 更新
```

它只裝 skill 資料夾，沒有 `lean-dev-flow` 的代理定義和 hook。想要完整的一份，或不用安裝程式，就 clone 再連結：

```bash
git clone https://github.com/seanyeh77/agent-skills.git ~/agent-skills
mkdir -p ~/.agents/skills
ln -s ~/agent-skills/plugins/<plugin>/skills/<skill> ~/.agents/skills/<skill>
```

`~/.agents/skills` 是共用的位置，Codex、Gemini CLI、OpenCode 和 GitHub Copilot 的文件都列了它（2026-12 查的）；別的工具看它自己的文件。Codex 已經裝了外掛就不要再連結，同一個 skill 會出現兩次。更新用 `git -C ~/agent-skills pull`。

## 結構

```
.claude-plugin/marketplace.json        marketplace 清單（Claude Code）
.agents/plugins/marketplace.json       給 Codex 的清單：少了只適用 Claude Code 的 plugin
plugins/<plugin>/.claude-plugin/plugin.json
plugins/<plugin>/skills/<skill>/SKILL.md  skill 本體
plugins/<plugin>/shared/*.md           多個 skill 共用的文字，由 scripts/sync_shared.py 寫進各個 SKILL.md
```

新增 skill：照同樣結構新增 `plugins/<plugin>/`，在 `marketplace.json` 的 `plugins` 加一筆，也加進 `plugins/all` 的 `dependencies` 並升它的版本，再加進 `.agents/plugins/marketplace.json`，然後跑：

```bash
scripts/check.sh   # 格式、字數上限、hook 測試、版本號
scripts/push.sh    # 列出會發佈的 commit 和代碼；帶代碼再跑，檢查通過才推送
```

每個 clone 連結一次 git hook：

```bash
ln -s ../../.githooks/pre-push .git/hooks/pre-push       # 擋下沒經過 push.sh、推到 main 的推送
ln -s ../../.githooks/commit-msg .git/hooks/commit-msg   # 擋下格式不對或有中日韓文字的 commit 訊息
```

`commit-msg` 查得到的是格式：type、長度、空行、中日韓文字（反引號或引號裡的、人名除外）、不相容改動的標示。有沒有寫清楚原因還是要人看。

維護方式（回顧、規則的增減、發佈）寫在 [CLAUDE.md](CLAUDE.md)，每個 skill 都一樣。

修改 skill 後把 `plugin.json` 的 `version` 往上加，已安裝的人執行 update 才會拿到新版。
