# commit 訊息

一律用英文，不管對話、文件和程式註解用什麼語言。格式照 [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)；專案自己寫明另一種格式時照專案的，仍用英文。專案檔名、介面文字等原本不是英文的名稱照抄。

```
<type>(<scope>): <subject>

<body>

<footer>
```

- **type**：小寫，從下表選一個。一個 commit 裡有兩種，通常該拆成兩個。
- **scope**：可省略。寫改到的部分（一個名詞），同一個部分每次用同一個字。
- **subject**：祈使句現在式（`add`，不是 `added`、`adds`），小寫開頭，結尾不加句號。說出改了什麼，不寫 `update files`、`fix review comments`。
- **長度**：整個第一行盡量在 50 字元左右，不超過 72；body 每行不超過 72（網址除外）。塞不下，先看是不是該拆成兩個。
- **body**：和第一行隔一個空行。寫為什麼要改、原本會怎樣、為什麼選這個做法；怎麼改的看 diff。第一行就說完的不用寫。文件和註解不收的經過（實測、試過不行的做法）寫在這裡。
- **footer**：和 body 隔一個空行，一行一個 `Token: value`，例如 `Refs: #12`。
- **不相容的改動**：type 後面加 `!`，並在 footer 寫 `BREAKING CHANGE: ` 加上使用的人要做什麼。

| type | 用在 |
|---|---|
| `feat` | 使用者多了一件能做的事 |
| `fix` | 修正錯的行為 |
| `docs` | 只改文件 |
| `refactor` | 行為不變的改寫 |
| `perf` | 行為不變，變快或變省 |
| `test` | 只改測試 |
| `build`、`ci` | 建置、依賴；CI 設定 |
| `style` | 只改排版 |
| `chore` | 其他雜項 |
| `revert` | 退回，footer 寫 `Refs: <commit>` |

合併的 commit 用 git 或 `lane.sh` 產生的訊息，不改。

已經推送的訊息要改格式時，看從最舊那個要改的到最新的 commit（它們的編號都會變）：

- 全部是使用者自己的（`git log --format='%an <%ae>' <最舊的>^..` 只有他）：可以改寫。先說會改哪幾個，還有其他 clone、開著的分支、標籤和 PR 會對不上，他同意才推送。改之前留一個備份分支，改完 `git diff <備份分支>` 要是空的，用 `git push --force-with-lease` 推送。
- 有別人的：不改寫，從下一個 commit 起照格式寫。

```
fix(upload): keep the previous version when a build fails

A failed build left no current version, so the page went blank until
someone uploaded again. Switch the link only after the build passes.

Refs: #42
```

提交前看一次：只看第一行，知道使用者或下一個人會遇到什麼不同嗎？

各家不一致的地方選了這樣：第一行長度取 [git 文件](https://git-scm.com/docs/SubmittingPatches)的 50 和[常見做法](https://cbea.ms/git-commit/)的上限 72；冒號後小寫，照 git 文件和 [commitlint](https://github.com/conventional-changelog/commitlint/tree/master/%40commitlint/config-conventional) 的預設。
