# smoke：起真的服務來檢查

基本條例、沿用上次結果的做法和一定要避免的事，在 `faster-checks.md`，這裡也適用。

時間多半花在換容器和等它就緒，不在檢查本身。記憶體決定能同時起幾組，先當作只有一組。

1. **先問這一項需不需要容器**：權限規則、錯誤訊息、程式的判斷，搬到 check 的測試，幾秒就有答案。容器裡只留只有真的起來才看得到的：起不起得來、接不接得上、升級過不過得去。搬之前寫下它**順便**證明了什麼，每一樣都要有人接手；測試直接呼叫程式、自己給設定值，看不到這三種：
   - 部署檔和正式的設定檔有沒有把**值**傳對：測試比對那一整行（先去掉註解），或在已經起好的容器上問一次。
   - 和正式環境的差別：另一種資料庫、不同的檔案系統、檔案的擁有者、好幾個程序。
   - 別的檢查靠它才有東西可查：搜尋日誌裡有沒有密鑰，要先有人送過一個會被拒絕的請求。

   一個專案搬走 74 項，作者弄壞 126 處，補過之後都抓得到；沒寫過它的人逐項對照，又找到 17 處沒有人查，大多是上面三種。所以搬完由別人逐項對照。
2. **先量每個指令**：在腳本開頭記下每個指令的起訖時間，結尾列出最慢的 10 個，以及容器重建了幾次。乘起來才知道大宗：一次 50 秒的更新做 20 次，比任何一個等待都大。被呼叫的腳本（更新、安裝）裡面看不到時，在 `PATH` 最前面放一個只計時、再轉給真 `docker` 的外殼。
3. **換容器的次數寫成常數，只降不升**：把需要同樣狀態的檢查排在一起，一次更新查很多事；超過那個數字就失敗，不然每加一個功能就多換一次。
4. **縮短就緒的等待**：健康檢查在啟動期間用較短的間隔（Docker 25 起有 `start_interval`，只寫在測試用的 compose 檔），輪詢 0.2–0.5 秒一次，總上限不變；逾時時印出那個容器最後的紀錄。
5. **只重建要測的**：為了套用一個設定，就只重啟那個服務。完整的更新腳本只在測更新本身時跑。
6. **分兩段**：先是「起得來，起好後查得到的」，不換容器，幾分鐘；再來才是更新、權限、復原這些要換容器的。前一段沒過就不跑後一段；改到一半時手動只跑前一段或相關的段，段與段的依賴寫在腳本裡。
7. 中斷、逾時和失敗都要拆乾淨，而且自己試一次：跑到一半送 TERM，看容器、網路、volume 是不是都沒了。只拆帶自己標籤或專案名稱的。寫法見下面的範例。
8. 建映像用層快取；每段開頭回到已知的狀態，段的順序才換得動。好幾個服務共用同一個映像檔時，`docker compose build` 只寫每個映像檔的一個服務名稱：不寫名稱，同一個映像檔會替每個服務各匯出一次（實測全部有快取時，六個服務 10.7 秒，寫名稱 1.6 秒）。
9. **容器檢查也是 `dev.json` 的一步，同樣宣告 `reads`**，沒改到產品就不用等它。例：`{"name": "smoke", "run": "deploy/smoke.sh", "reads": ["deploy", "server", "web/src", "web/package.json", ".dockerignore", "compose.yaml"]}`。影響建置的根目錄檔案都要列。同一步不會同時跑兩份；和別步會，記憶體不夠就把 `jobs` 設成 1。
   - `reads` 沒有「除了」的寫法：不寫 `.`，改列要用的資料夾。可以不列的只有不會進映像檔、腳本也不讀的，通常是文件和單元測試。先寫進 `.dockerignore`，再從 `reads` 拿掉。
   - 拿掉太多時：腳本或建置指名要的檔案，`--isolated` 當場失敗。被 `COPY . .` 整個帶進去的不會失敗，之後改壞它，要到下一次在原本資料夾跑才發現，最慢晚一天。拿不準就留著。
   - 映像檔的標籤會換內容，所以 `tools` 加上印出 Docker 版本和基底映像檔編號的指令。副本裡沒有 git 忽略的檔案（例如 `.env`），腳本要自己產生。

改完用表格列出每一項檢查在改前、改後各在哪裡，再放錯驗證（`faster-checks.md` 的「驗收題目」）。

## 最小的 smoke 範例

骨架做四件事：有總時限、項數不夠算失敗、怎麼結束都會收拾、收拾完才說通過。專案換的是設定、`has`（服務名稱和埠）和 `set -e` 以下的步驟。

```bash
#!/usr/bin/env bash
set -uo pipefail
LIMIT_S=600 AT_LEAST=2 PROJECT=myapp-smoke-$$   # 秒數照主機忙的時候量；加了檢查就把項數調高
inner=; if [ "${1:-}" = --inner ]; then inner=yes PROJECT=$2; shift 2; fi
compose=(docker compose -p "$PROJECT" -f "$(dirname "$0")/compose.yaml")
dc() { "${compose[@]}" "$@"; }
down() { timeout -k 5 60 "${compose[@]}" down -v --remove-orphans >/dev/null 2>&1; }   # timeout 讓它自成一組，停止訊號打不斷
left() {   # 沒拆掉的編號；什麼都沒印才算乾淨
  for what in "ps -a" "network ls" "volume ls"; do
    timeout -k 5 10 docker $what -q --filter "label=com.docker.compose.project=$PROJECT" || { echo "docker 沒有回答"; return; }
  done
}

# 總時限：自己在 timeout 底下再跑一次。外層只轉送停止訊號，並在裡面那層被強制結束時替它收拾
if [ -z "$inner" ]; then
  timeout -k 90 "$LIMIT_S" bash "$0" --inner "$PROJECT" "$@" & inner=$!
  trap 'kill "$inner" 2>/dev/null' INT TERM HUP
  while wait "$inner"; code=$?; kill -0 "$inner" 2>/dev/null; do :; done
  trap '' INT TERM HUP
  [ "$code" != 137 ] || { down; rest=$(left); echo "FAIL: 被強制結束（不理停止訊號，或記憶體不足），沒拆掉的：${rest:-無}"; }
  exit "$code"
fi

n=0 bad=0 ended=no
cleanup() {
  trap '' INT TERM HUP; set +e
  [ "$ended$bad" = yes0 ] || dc logs --tail 20  # 失敗的原因，拆掉就看不到了
  down
  rest=$(left)
  if [ "$ended$bad" = yes0 ] && [ "$n" -ge "$AT_LEAST" ] && [ -z "$rest" ]; then echo "ok: $n 項"; exit 0; fi
  echo "FAIL: 跑了 $n 項（最少 $AT_LEAST），失敗 $bad 項，跑到最後：$ended，沒拆掉的：${rest:-無}"; exit 1
}
trap cleanup EXIT; trap "trap '' INT TERM HUP; exit 143" INT TERM HUP   # 在啟動任何東西之前

check() { n=$((n + 1)); if "${@:2}"; then echo "  ok   $1"; else echo "  FAIL $1"; bad=$((bad + 1)); fi; }
soon() { local end=$((SECONDS + $1)); until "${@:2}"; do [ "$SECONDS" -lt "$end" ] || return 1; sleep 0.3; done; }
has() { [[ $(curl -fsS -m 5 "http://$(dc port web 80)$1" 2>/dev/null) == *"$2"* ]]; }

set -e   # 從這裡起，不是檢查的步驟失敗就停，算失敗
dc up -d --wait --wait-timeout 60
check "首頁看得到標題" soon 10 has / "hello"
dc restart web
check "重新啟動後又能用" soon 10 has / "hello"
ended=yes
```

改的時候留意：

- **compose 檔只給測試用。** 不寫 `container_name`、`external`，也不替 volume 和網路寫死 `name:`：專案名稱管不到這些，smoke 會用到別人的資料。埠寫 `127.0.0.1::80`，由系統挑；服務要有 healthcheck，`--wait` 才等得到。
- **先決定名稱，再啟動。** 起到一半就被停時，也要收得到。不用 compose 的容器，也先給它帶 `$PROJECT` 的名稱或標籤，把拆它的指令加進 `down`、查它的加進 `left`（兩層都用這兩個；查不到答案時也要印一行，不然會當成乾淨），不靠啟動後才拿到的編號。
- **步驟和檢查分開。** 步驟（重啟、更新、遷移）一行一個，失敗就停；`a && b` 裡 `a` 失敗不會停。要看完全部結果的才用 `check`。`check` 裡的函式不受 `set -e` 影響，最後一個指令的結果才算數。
- **「通過」是最後一行。** 先印再收拾，收拾失敗也會被當成通過。
- **測試工具會搶先結束。** 有些瀏覽器自動化和開發伺服器的套件自己接停止訊號，直接結束程式，`cleanup` 來不及跑。用它們寫 smoke 時，先看它們裝了哪些訊號處理，關掉或拿掉，再裝自己的。
- **要停它就送 TERM，等它收完。** `kill -9` 和主機斷電擋不住：專案名稱固定用同一個開頭，留下的才找得到；確認不是別人正在跑的再刪。
- **macOS 沒有 `timeout`**：先裝 coreutils。
- **故意弄壞來試它**：一項檢查失敗、一個步驟失敗、服務起不來、時限改成幾秒、跑到一半送 TERM，每次結束碼都不能是 0；收拾到一半再送一次 TERM。每次都要什麼都沒留下。試的人自己也要記得收：骨架弄壞時，它不會替你收。
