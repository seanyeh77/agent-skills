#!/usr/bin/env python3
"""Scaffold a new Slidev deck with the slidev-decks defaults and its planning files.

    uv run --no-project python new_deck.py <slides_dir> <name> [--title TITLE] [--class CLS]
    uv run --no-project python new_deck.py --check OUTLINE-<name>.md
    uv run --no-project python new_deck.py --site <slides_dir> [--title TITLE]

Creates in <slides_dir>:
  <name>.md          headmatter (transition: view-transition, canvas 1920, hash router ...), a cover
                     and one example textbook slide with a per-step note
  BRIEF-<name>.md    intake form the user fills in: audience, what they do NOT know, length, ...
  OUTLINE-<name>.md  one row per slide, approved by the user before building
  NOTES-<name>.md    notes file skeleton, one section per slide
and, only where the directory lacks them, the files of templates/slidev/: the view-transition and
accent-picker wiring, the slide search, and the components, layouts, utils and styles/motion.css that animate a click.
A directory with no styles/index.* also gets the Textbook look (templates/slidev/textbook/): the theme,
the other layouts and what they import. One that has its own stylesheet does not, so its look stays.
Never overwrites a file: one that is there already and differs from the template is named.

--site adds what publishes every deck of <slides_dir> on GitHub Pages (templates/site/): scripts to build and
check all decks with copies of the checkers, a landing page with its list of decks, and the workflow.

--check validates an OUTLINE file: every row says animated or static, every static has a reason,
and it prints the share of animated slides for information (there is no minimum). In a table with a
變化 column (every OUTLINE since 1.23.0) an animated row also names its change, and a figure that
moves, grows, counts or types says which example it follows. Older tables have no such column and are
checked as before. An OUTLINE with slides about a process also needs the ledger FACTS-<name>.json beside
it (check_facts.py; written by somebody who has not seen the slides, references/process-slide.md).
Standard library only.
"""
import argparse
import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True  # no __pycache__ in the installed skill
import check_facts  # noqa: E402
from check_facts import PROCESS_TITLE  # noqa: E402

TEMPLATES = HERE.parent / 'templates' / 'slidev'
REFERENCES = HERE.parent / 'references'
ANIM_HEADER = 'animated'  # the OUTLINE column whose header contains this word
# The words of the 變化 column, with the English names SKILL.md uses. check_slides.py has the same list.
CHANGES = {'出現': 'appear', '標示': 'mark', '移動': 'move', '成長': 'grow', '數值': 'value', '輸入': 'type'}
MOVING = {'移動', '成長', '數值', '輸入'}
PROCESS = ('跟著的例子', '哪次執行', '什麼變成什麼')  # in the headers of the three columns for a process
# with --report: three more columns, for the slides that show results
REPORT = {'和預設不同的條件': '執行腳本的環境變數與旗標中會改變解讀的，沒有就寫「無」', '和什麼比': '基準、最簡單的答法',
          '原因是量過、推論或沒有查過': '寫這三種之一與依據，沒有講原因就寫「無」'}
CAUSES = ('量過', '推論', '沒有查過', '無')
SITE = HERE.parent / 'templates' / 'site'
TEXTBOOK = TEMPLATES / 'textbook'  # the look: laid out like the deck directory


def reference_lines(wanted):
    """One line per reference file that applies now. Pointers in SKILL.md alone are often not followed."""
    return [f'先讀 {REFERENCES / name}：{why}' for name, why in wanted]


# ---------------------------------------------------------------- deck files

def deck_md(title, cls):
    return f"""---
theme: none
title: {title}
titleTemplate: '%s'
colorSchema: light
canvasWidth: 1920
aspectRatio: 16/9
lineNumbers: false
transition: view-transition
routerMode: hash
drawings:
  enabled: false
layout: cover
class: {cls}
subtitle: 一句話說明這份簡報要回答的問題
---

# {title}

---
layout: textbook
chapter: Chapter · 章節名稱
class: {cls}
clicks: 1
---

# 範例頁的標題

這張示範 textbook 版型：標題加一個元件，逐步說明放在右側筆記欄。

::note::
<Note :notes="[
  ['第 0 步：進入這張時，右側筆記欄顯示的重點。'],
  ['第 1 步：按一下之後的重點。一步一到兩句。'],
]" />
"""


def brief_md(title, name):
    return f"""# {title}：簡報需求

開始做投影片之前請先填這份，約 5 分鐘。大綱（`OUTLINE-{name}.md`）依這份內容寫，填不出來的欄位留空並標「待定」。

## 1. 聽眾

- 是誰：
- 背景（領域、職位、平常用的工具）：

## 2. 聽眾不知道的名詞與概念（最重要）

列出要當成聽眾完全不懂的名詞、縮寫與概念。製作者只能假設聽眾知道下方「已知道」列出的東西，其他一律先定義再使用。不確定的請寫進這一張表。

| 名詞或概念 | 全名或一句話說明（可留空，由製作者補） |
| --- | --- |
|  |  |
|  |  |

聽眾已知道、不必解釋的：

-

## 3. 長度

- 報告時間（分鐘）：
- 大約張數（可留空）：

## 4. 聽眾一定要帶走的一件事

一句話：

## 5. 可以沿用的簡報與元件

- 既有的簡報（檔名或網址）：
- 可沿用的元件（元件名稱，例如 `AdvStakes`）：

## 6. 數字與資料來源

投影片上每個數字的來源：檔案路徑、job id、版本或 tag。沒有實測的標「推論」。

-

## 7. 主軸與深度（研究或評估報告才需要）

- 主軸是方法設計還是結果：
- 深度（摘要、實際規則與算式、一個實例從頭走一遍、逐項證據表，可複選）：
"""


def outline_md(title, name, report=False):
    check = f'uv run --no-project python scripts/new_deck.py --check OUTLINE-{name}.md'
    more = REPORT if report else {}
    heads = ''.join(f' {name} |' for name in more)
    asks = ''.join(f'- 「{name}」：{what}。有結果的頁必填。\n' for name, what in more.items())
    return f"""# {title}：大綱

使用方式：

- 這份大綱先交使用者核准，核准後才開始做投影片。之後要增刪或調整順序，先改這份再改簡報。
- 先填「主題與任務」，再分頁：每個主題寫聽眾看完能做到什麼，以及做這件事必須同時看到的內容。必須同時看到的放同一頁，同一件事的兩種表示（圖與對應的程式）也是。完成後由沒看過簡報的讀者只看截圖做這些任務（做法在 skill 的 `references/reading-test.md`）。
- 一列是一張投影片。動畫欄寫 `animated` 或 `static: 理由`。每一頁先問「內容能不能一步一步拆開」。能，而且拆開更好懂，就標 animated 逐步出現：結論排在它依據的內容之後；標題和第一個部分（或外框）一開始就在畫面上。不能，或拆開沒有幫助，就標 static，整張連同結論一開始就完整；理由要依這一頁的內容寫（例如「例子只是三個產品名稱」），不能只寫版型。animated 的比例只供參考，沒有下限。這份表會交給 `check_slides.py --outline` 與建置出來的簡報逐張對照。
- 「變化」寫按一下時畫面怎麼變，animated 的列必填，從六個詞選一個或幾個（用「、」分開）：出現、標示、移動、成長、數值、輸入。static 的列留空。
- 最後三欄只給過程頁（版型是 figure，變化有移動、成長、數值或輸入，或標題寫流程、過程、步驟）：跟著哪一個真實的例子；資料來自哪一次執行（指令、日期、機器）；每一步什麼變成什麼，上一步的結果就是下一步的輸入。圖在講量測結果而不是過程時，第一欄寫「不是過程」，第二、三欄寫資料檔與每一步的數字。
- 過程頁必須有的步驟、檢查與失敗不寫在這裡，寫在 `FACTS-{name}.json`，由沒看過投影片的代理只依標題與聽眾寫（做法在 skill 的 `references/process-slide.md`）。建置後以 `check_facts.py` 和投影片比對。
- 「步數」寫這張的點擊次數（static 寫 0）。步數 2 以上的頁面要用排除法檢查：每一步只是同一種內容換一列且短到一眼可讀、只是同一個公式代入不同數字，或同一種內容超過六步，就合併步驟。「多步驟分析」寫保留或合併的理由。
- 「聽眾此時的問題」寫這張出現時聽眾心裡的問題，這張要回答它。
- 「首次出現的名詞」寫這張第一次用到的名詞與全名。`BRIEF-{name}.md` 第 2 節表裡的每個名詞都要在某一列出現，而且出現在第一次使用它的那張。
- 「版型與元件」先寫版型（figure、textbook、compare、focus……），再寫沿用的元件名稱，或寫「新」。
- 「資料來源」寫數字所在的檔案路徑，沒有實測數字的寫「舉例」（只寫在這裡，投影片上不標）。
{asks}- 檢查（`scripts/` 在 slidev-decks skill 的目錄裡）：`{check}`

## 主題與任務

| 主題 | 投影片 | 聽眾看完能做到什麼 | 必須同時看到什麼 |
| --- | --- | --- | --- |
|  |  |  |  |

## 投影片

| # | 標題 | 聽眾此時的問題 | 首次出現的名詞（全名） | 動畫（animated / static: 理由） | 變化（出現／標示／移動／成長／數值／輸入） | 步數（clicks） | 多步驟分析 | 版型與元件 | 資料來源 | 過程：跟著的例子 | 過程：資料來源（哪次執行） | 過程：每一步什麼變成什麼 |{heads}
| --- | --- | --- | --- | --- | --- | ---: | --- | --- | --- | --- | --- | --- |{' --- |' * len(more)}
| 1 | {title} | 這份簡報要回答什麼？ |  | static: 封面 |  | 0 |  | cover |  |  |  |  |{'  |' * len(more)}
| 2 |  |  |  |  |  |  |  |  |  |  |  |  |{'  |' * len(more)}
"""


def notes_md(title, name):
    def section(n, head):
        return f"""## 第 {n} 張：{head}

### 沒放上投影片的

來源查得到、但投影片放不下的細節。沒有就留空。不寫講稿。

### 數字與出處

每個數字的來源路徑。沒有實測的標「推論」，找不到紀錄的標「沒有記錄」。
"""
    return f"""# {title}：出處與補充

這份筆記配合 `{name}.md`，依投影片順序排列，每張投影片一節，每節分成兩部分：沒放上投影片的、數字與出處。增刪或移動投影片後，重新編號每一節並修正文中所有「第 N 張」。

數字的出處寫成檔案路徑，標「推論」的是沒有實測的解讀，標「沒有記錄」的是找不到來源。

## 名詞解釋

| 名詞 | 意思 |
| --- | --- |
|  |  |

{section(1, '封面')}
{section(2, '範例頁的標題')}"""


# ---------------------------------------------------------------- wiring

MAIN_TS = """import { defineAppSetup } from '@slidev/types'
import { applyAccent, storedAccent } from '../utils/accent'
import { trackNavDir } from '../utils/nav-dir'
import '../utils/copy.js'

// The viewer's accent (custom-nav-controls.vue), or the default 青 #027874, and the navigation
// direction for the view transitions (styles/view-transitions.css).
export default defineAppSetup(({ router }) => {
  applyAccent(storedAccent(), true)
  trackNavDir(router)
})
"""


def read_all(paths):
    return '\n'.join(p.read_text(errors='replace') for p in paths if p.is_file())


def wiring(root: Path):
    """Return (files to create as {path: content or template Path}, notices, scope classes)."""
    create, notices = {}, []
    setup_txt = read_all(sorted((root / 'setup').glob('main.*')))
    css_files = sorted((root / 'styles').glob('*.css'))
    css_txt = read_all(css_files)
    has_nav = bool(re.search(r'navDir|nav-dir|trackNavDir', setup_txt))
    has_vt = 'view-transition-name' in css_txt
    # an existing view-transition stylesheet scoped to a deck class (.adv .tb-chap { view-transition-name })
    scopes = sorted(set(re.findall(r'\.([\w-]+)\s+\.tb-chap\s*\{\s*view-transition-name', css_txt)))

    # components that animate a click, and what they import (templates/slidev/<folder>/)
    differ = []
    for d in ('utils', 'styles', 'components', 'layouts', 'scripts'):
        for src in sorted((TEMPLATES / d).iterdir()):
            target = root / d / src.name
            if not target.exists():
                create[target] = src
            elif target.read_bytes() != src.read_bytes():
                differ.append(f'{d}/{src.name}')
    if differ:
        notices.append(f'和 {TEMPLATES} 的版本不同，沒有修改：{"、".join(differ)}。'
                       '範本的元件互相依賴，請比對差異，決定要不要更新。')
    index = root / 'styles' / 'index.css'
    themed = bool(re.search(r'\.sd-foot\b', css_txt) and re.search(r'\.rt th\b', css_txt))
    if not list((root / 'styles').glob('index.*')):
        for src in sorted(p for p in TEXTBOOK.rglob('*') if p.is_file()):
            if themed and src.name == 'theme.css':
                continue  # another stylesheet here has the rules
            create[root / src.relative_to(TEXTBOOK)] = src
        create[index] = ("@import './motion.css';\n" + ("" if themed else "@import './theme.css';\n")
                         + ("" if has_vt else "@import './view-transitions.css';\n"))
        themed = True
    elif not re.search(r'import[^;\n]*motion\.css', read_all((root / 'styles').glob('index.*'))):
        notices.append(f'{index} 已存在，沒有修改。請在第一行加 @import \'./motion.css\';'
                       '（CSS 的 @import 只能放在其他規則之前）。少了它，每次點擊的變化會沒有漸變，藏起來的文字也會疊在一起。')
    if not themed:
        notices.append(f'styles/ 沒有元件需要的佈景規則（.sd、.term、.cmp、.fc、.rt 等），既有的樣式沒有修改。要用 Textbook 佈景，'
                       f'請複製 {TEXTBOOK / "styles" / "theme.css"}，並在 motion.css 之後 @import。')
    if not has_vt:
        create[root / 'styles' / 'view-transitions.css'] = TEMPLATES / 'view-transitions.css'
        if index.exists() and 'view-transitions.css' not in index.read_text(errors='replace'):
            notices.append(f'{index} 已存在，沒有修改。請在其中加一行 @import \'./view-transitions.css\';（放在佈景 CSS 之後）。')
    if not has_nav:
        create[root / 'utils' / 'nav-dir.ts'] = TEMPLATES / 'nav-dir.ts'
        main = root / 'setup' / 'main.ts'
        if not main.exists() and not setup_txt:
            create[main] = MAIN_TS
            create[root / 'utils' / 'accent.ts'] = TEMPLATES / 'accent.ts'
            create[root / 'custom-nav-controls.vue'] = TEMPLATES / 'custom-nav-controls.vue'
        else:
            notices.append('setup/main.* 已存在，沒有修改。請在其中 import { trackNavDir } from \'../utils/nav-dir\'，'
                           '並在 defineAppSetup(({ router }) => { ... }) 裡呼叫 trackNavDir(router)。')
    if setup_txt and 'utils/copy' not in setup_txt:
        notices.append("請在 setup/main.* 加一行 import '../utils/copy.js'，程式碼區塊的複製按鈕才會和其他元件一致，按完後方向鍵也才能換頁。")
    # slide search: / and the magnifier (references/wiring.md). The dialog imports virtual:slide-index, so a
    # build fails when the nav bar has it and the Vite config lacks slideIndex(): then it is left out of the nav bar.
    todo = []
    if not list(root.glob('vite.config.*')):
        create[root / 'vite.config.ts'] = TEMPLATES / 'vite.config.ts'
    elif 'slide-index' not in read_all(root.glob('vite.config.*')):
        todo.append("vite.config.* 裡 import { slideIndex } from './scripts/slide-index.mjs'，並在 plugins 加 slideIndex()（先做這項，否則 build 會失敗）")
    nav = root / 'custom-nav-controls.vue'
    if todo and nav in create and not nav.exists():
        create[nav] = ''.join(line for line in create[nav].read_text(encoding='utf-8').splitlines(True) if 'SlideSearch' not in line)
    if todo or ((nav.exists() or nav not in create) and 'SlideSearch' not in read_all([nav])):
        todo.append("custom-nav-controls.vue 裡 import SlideSearch from './components/SlideSearch.vue'，並在 template 最前面加 <SlideSearch />")
    if not list((root / 'setup').glob('shortcuts.*')):
        create[root / 'setup' / 'shortcuts.ts'] = TEMPLATES / 'setup' / 'shortcuts.ts'
    elif 'searchOpen' not in read_all((root / 'setup').glob('shortcuts.*')):
        todo.append(f'setup/shortcuts.* 加上 / 快捷鍵，寫法見 {TEMPLATES / "setup" / "shortcuts.ts"}')
    if todo:
        notices.append('搜尋投影片的接線不完整，既有的檔案沒有修改。請依序加上：' + '；'.join(todo) + '。')
    # math: KaTeX renders HTML only (no hidden MathML copy), and SVG diagrams get a tex() helper
    # for formulas inside a foreignObject (SKILL.md, Slides)
    if not list((root / 'setup').glob('katex.*')):
        create[root / 'setup' / 'katex.ts'] = TEMPLATES / 'katex.ts'
    if not list((root / 'utils').glob('tex.*')):
        create[root / 'utils' / 'tex.js'] = TEMPLATES / 'tex.js'
    # never overwrite: drop anything that already exists
    create = {p: c for p, c in create.items() if not p.exists()}
    for layout in ('cover', 'textbook'):
        target = root / 'layouts' / f'{layout}.vue'
        if not target.exists() and target not in create:
            notices.append(f'找不到 layouts/{layout}.vue：這個目錄還沒有 Textbook 版型，請從 {TEXTBOOK} 複製 layouts/、utils/split.js'
                           ' 與其他缺少的檔案。')
    if not (root / 'package.json').exists():
        notices.append('找不到 package.json：請先建立 Slidev 專案（@slidev/cli）再建置。')
    return create, notices, scopes, has_nav, has_vt


# ---------------------------------------------------------------- publishing

def site_files(root: Path, title):
    """Return (files to create as {path: content or source Path}, notices) for --site."""
    notices = []
    git = subprocess.run(['git', '-C', str(root), 'rev-parse', '--show-toplevel'], capture_output=True, text=True)
    top = Path(git.stdout.strip()).resolve() if git.returncode == 0 else None
    decks = []
    for p in sorted(root.glob('*.md')):
        text = p.read_text(encoding='utf-8-sig', errors='replace')
        if text.startswith('---') and not re.match(r'(BRIEF|OUTLINE|NOTES|FACTS)-|README', p.name, re.I):
            m = re.search(r'(?m)^title:[ \t]*(.+)$', text.split('\n---', 1)[0])
            decks.append({'title': m[1].strip().strip('\'"') if m else p.stem, 'path': p.stem + '/', 'description': ''})
    if not decks:
        notices.append('這個目錄還沒有簡報，請先建立簡報，再把它加進 site/slides.json。')
    title = title or (top or root).name
    page = (SITE / 'site' / 'index.html').read_text(encoding='utf-8').replace('SITE_TITLE', html.escape(title))
    files = {root / 'scripts' / n: SITE / 'scripts' / n for n in ('build-all.mjs', 'check-all.sh', 'decks.mjs', 'downloads.mjs')}
    files[root / 'scripts' / 'slide-index.mjs'] = TEMPLATES / 'scripts' / 'slide-index.mjs'
    for name in ('check_slides.py', 'check_facts.py', 'finish_deck.py'):
        files[root / 'scripts' / name] = HERE / name
    motion = next((d for d in (root / 'motion', root.parent / 'motion') if (d / 'package.json').is_file()), None)
    if motion:
        checker = HERE.parents[1] / 'motion-canvas' / 'scripts' / 'check_motion.py'
        files[root / 'scripts' / 'check-motion.sh'] = SITE / 'scripts' / 'check-motion.sh'
        if checker.is_file():
            files[root / 'scripts' / 'check_motion.py'] = checker
        elif not (root / 'scripts' / 'check_motion.py').exists():
            notices.append('找不到 motion-canvas skill 的 check_motion.py，請複製到 scripts/，check-motion.sh 才能執行。')
    files[root / 'site' / 'index.html'] = page
    files[root / 'site' / 'slides.json'] = json.dumps(decks, ensure_ascii=False, indent=2) + '\n'
    if top:
        where = root.relative_to(top).as_posix()
        flow = (SITE / 'pages.yml').read_text(encoding='utf-8')
        beside = motion.relative_to(top).as_posix() if motion and motion.is_relative_to(top) else 'motion'
        flow = flow.replace('SLIDES_DIR/dist', 'dist' if where == '.' else where + '/dist')
        files[top / '.github' / 'workflows' / 'pages.yml'] = flow.replace('SLIDES_DIR', where).replace('MOTION_DIR', beside)
        ignored = subprocess.run(['git', '-C', str(root), 'check-ignore', 'node_modules/x', 'dist/x', 'public/motion/x'], capture_output=True, text=True).stdout.split()
        lacking = [n for n in ['node_modules/', 'dist/'] + ['public/motion/'] * bool(motion) if n + 'x' not in ignored]
        if lacking:
            notices.append('.gitignore 要加上：' + '、'.join(lacking) + '。')
    else:
        notices.append('這個目錄不在 git repo 裡，沒有建立部署用的 .github/workflows/pages.yml。')
    if not (root / 'package-lock.json').exists():
        notices.append('找不到 package-lock.json：workflow 用 npm ci 安裝套件，請先執行 npm install 並 commit 這個檔案。')
    return files, notices


def add_site(root: Path, title):
    files, notices = site_files(root, title)
    made, differ = [], []
    for p, content in files.items():
        data = content.read_bytes() if isinstance(content, Path) else content.encode('utf-8')
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            made.append(p)
        elif p.read_bytes() != data and p.name not in ('index.html', 'slides.json'):
            differ.append(p)
    print('建立的檔案：' + ('' if made else '無'))
    for p in made:
        print(f'  {p}')
    if differ:
        notices.append('已存在而且和範本不同，沒有修改：' + '、'.join(p.name for p in differ) + '。請比對差異，決定要不要更新。')
    for n in notices:
        print('注意：' + n)
    print(f'先讀 {REFERENCES / "publish.md"}：建置、檢查與部署')
    print('\n下一步：在 site/slides.json 填每份簡報的 description，執行 bash scripts/check-all.sh 與 node scripts/build-all.mjs；'
          '在 GitHub 的 Settings > Pages 把 Source 設為 GitHub Actions。')


# ---------------------------------------------------------------- outline check

def split_row(line):
    cells = line.strip().strip('|').split('|')
    return [c.strip() for c in cells]


def ledger_problems(path: Path, need):
    """What is wrong with the ledger of the process slides {number: title}."""
    facts = path.with_name(path.stem.replace('OUTLINE', 'FACTS', 1) + '.json')
    if not facts.is_file():
        return [f'過程頁（第 {"、".join(map(str, sorted(need)))} 張）沒有事實清單 {facts.name}：交給沒看過投影片的代理寫']
    entries, problems = check_facts.load_ledger(facts.read_text(encoding='utf-8'))
    title = {e['n']: e['title'] for e in entries}
    return [f'{facts.name}：{p}' for p in problems] + [
        f'{facts.name} 沒有過程頁 {n} {t}' + (f'（清單寫的標題是「{title[n]}」）' if n in title else '')
        for n, t in sorted(need.items()) if check_facts.norm(title.get(n, '')) != check_facts.norm(t) or n not in title]


def report_problems(label, header, cells):
    """The columns of --report that a row with results leaves empty. An OUTLINE without them: nothing."""
    got = {name: cells[j] if j < len(cells) else '' for name in REPORT for j, c in enumerate(header) if name in c}
    empty = [name for name, text in got.items() if not text]
    if empty:
        return [f'{label}：有結果的頁沒有寫「{"」「".join(empty)}」']
    cause = got.get(list(REPORT)[2], '無')
    return [] if cause.startswith(CAUSES) else [f'{label}：原因要以{"、".join(CAUSES)}其中之一開頭']


def task_problems(lines):
    """Topics whose task or what must be seen together is not written. An older OUTLINE has no such table: nothing."""
    out, cols = [], None
    for i, line in enumerate(lines, 1):
        cells = split_row(line) if line.lstrip().startswith('|') else None
        if cells is None:
            cols = None
        elif cols is None:
            cols = [j for j, c in enumerate(cells) if '能做到什麼' in c or '必須同時看到' in c]
        elif cols and not (any(cells) and all(re.fullmatch(r':?-+:?', c) for c in cells if c)):
            if any(j >= len(cells) or not cells[j] for j in cols):
                out.append(f'第 {i} 行（主題 {cells[0] or "?"}）：沒有寫聽眾看完能做到什麼，或必須同時看到什麼')
    return out


def check_outline(path: Path):
    lines = path.read_text(encoding='utf-8').splitlines()
    header, col, rows = None, 0, []
    scol = mcol = vcol = lcol = None
    pcols = []
    for i, line in enumerate(lines, 1):
        if not line.lstrip().startswith('|'):
            if header is not None and rows:
                break  # end of the first table that has the column
            continue
        cells = split_row(line)
        if header is None:
            hit = [j for j, c in enumerate(cells) if ANIM_HEADER in c.lower()]
            if hit:
                header, col = cells, hit[0]
                scol = next((j for j, c in enumerate(cells) if '步數' in c or 'clicks' in c.lower()), None)
                mcol = next((j for j, c in enumerate(cells) if '多步驟' in c), None)
                vcol = next((j for j, c in enumerate(cells) if '變化' in c), None)
                lcol = next((j for j, c in enumerate(cells) if '版型' in c), None)
                pcols = [next((j for j, c in enumerate(cells) if name in c), None) for name in PROCESS]
            continue
        if all(re.fullmatch(r':?-+:?', c) for c in cells if c):
            continue  # separator
        rows.append((i, cells))
    if header is None:
        print(f'{path}: 找不到含「{ANIM_HEADER}」的欄位。')
        return 1
    problems, animated, static = task_problems(lines), 0, 0
    src = next((j for j, c in enumerate(header) if '資料來源' in c and PROCESS[1] not in c), None)
    measured = terminal = process = False
    for i, cells in rows:
        num = cells[0] if cells else '?'
        title = cells[1] if len(cells) > 1 else ''
        label = f'第 {i} 行（#{num} {title}）'.replace('（# ）', '').replace(' ）', '）')
        val = cells[col] if col < len(cells) else ''
        low = val.lower()
        source = cells[src] if src is not None and src < len(cells) else ''
        if source and not source.startswith('舉例'):
            problems += report_problems(label, header, cells)
        measured |= low == 'animated' and bool(re.search(r'\.(csv|tsv|json|jsonl|xlsx|parquet|db)\b', source, re.I))
        terminal |= bool(re.search(r'terminal|終端機|指令', ' '.join(cells), re.I))
        if low == 'animated':
            animated += 1
        elif low.startswith('static'):
            static += 1
            reason = re.sub(r'^static\s*[:：]?\s*', '', val, flags=re.I).strip()
            if not reason or reason in ('理由', '<理由>', '<reason>'):
                problems.append(f'{label}：static 沒有寫理由')
        elif not val:
            problems.append(f'{label}：沒有寫 animated 或 static')
        else:
            problems.append(f'{label}：「{val}」不是 animated 或 static: 理由')
        if not title:
            problems.append(f'{label}：沒有標題')
        elif re.search('[?？]', title) and not re.search('quiz', cells[lcol] if lcol is not None and lcol < len(cells) else '', re.I):
            # a quiz row's title is its question, which ends with a question mark
            problems.append(f'{label}：標題不能是問句')
        if low == 'animated' and scol is not None:
            st = cells[scol] if scol < len(cells) else ''
            if not st.isdigit() or int(st) < 1:
                problems.append(f'{label}：animated 的步數要寫 1 以上的數字')
            elif int(st) >= 2 and mcol is not None and (cells[mcol] if mcol < len(cells) else '') in ('', '待分析', '待定'):
                problems.append(f'{label}：多步驟的頁面沒有寫多步驟分析')
        if low == 'animated' and vcol is not None:
            cell = cells[vcol] if vcol < len(cells) else ''
            words = [w for w in re.split(r'[、,，/／;；\s]+', cell) if w]
            change = {k for k, en in CHANGES.items() if k in words or en in [w.lower() for w in words]}
            other = [w for w in words if w not in CHANGES and w.lower() not in CHANGES.values()]
            if not words:
                problems.append(f'{label}：animated 沒有寫變化（{"、".join(CHANGES)}）')
            elif other:
                problems.append(f'{label}：變化「{"、".join(other)}」不在六個詞之內（{"、".join(CHANGES)}）')
            layout = cells[lcol] if lcol is not None and lcol < len(cells) else ''
            if (change & MOVING or re.search(PROCESS_TITLE, title)) and re.search('figure|ProcessStage', layout, re.I):
                process = True
                empty = [name for name, j in zip(PROCESS, pcols) if j is None or j >= len(cells) or not cells[j]]
                if empty:
                    problems.append(f'{label}：過程頁沒有寫「{"」「".join(empty)}」')
    need = check_facts.process_slides('\n'.join(lines))
    if need:
        process = True
        problems += ledger_problems(path, need)
    total = animated + static
    for p in problems:
        print(p)
    ratio = f'{animated / total * 100:.0f} %' if total else '無'
    print(f'{len(rows)} 張：animated {animated}，static {static}，animated 比例 {ratio}（只供參考）')
    for line in reference_lines(
            [('research-report.md', '報告實驗或評估結果時')] * any(name in c for name in REPORT for c in header)
            + [('data-animation.md', '有逐步出現的實測數字')] * measured
            + [('process-slide.md', '有會動的圖，在講過程時')] * process
            + [('command-page.md', '有終端機指令，觀眾要照著打時')] * terminal):
        print(line)
    if problems:
        print('下一步：修好上面的問題，再執行一次 --check。')
    else:
        print(f'下一步：交使用者核准，核准後才開始做投影片。建置後用 check_slides.py --outline {path.name} 檢查。')
    print(f'{len(problems)} 個問題')
    return 1 if problems else 0


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=(__doc__ or "").split('\n\n')[0])
    ap.add_argument('slides_dir', nargs='?', help='the deck directory (Slidev root, where setup/ and styles/ live)')
    ap.add_argument('name', nargs='?', help='deck name: letters, digits, - and _ (becomes <name>.md)')
    ap.add_argument('--title', help='deck title (default: the name)')
    ap.add_argument('--class', dest='cls', help='deck class on every slide (default: the name)')
    ap.add_argument('--report', action='store_true', help='a report of experiments or an evaluation: the OUTLINE asks for conditions, baseline and cause')
    ap.add_argument('--check', metavar='OUTLINE', help='validate an OUTLINE file and exit')
    ap.add_argument('--site', metavar='SLIDES_DIR', help='add the build, check and publish files for every deck of a directory')
    a = ap.parse_args()

    if a.check:
        sys.exit(check_outline(Path(a.check)))
    if a.site:
        root = Path(a.site).expanduser().resolve()
        if not root.is_dir():
            ap.error(f'沒有這個目錄：{root}')
        add_site(root, a.title)
        return
    if not a.slides_dir or not a.name:
        ap.error('需要 slides_dir 與 name（或用 --check OUTLINE 檔）')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', a.name):
        ap.error('name 只能用英數字、- 與 _')
    root = Path(a.slides_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    title = a.title or a.name

    create, notices, scopes, has_nav, has_vt = wiring(root)
    classes = [a.cls or a.name]
    # never borrow another deck's class: shared rules belong in the shared stylesheet (references/publish.md)
    if scopes:
        notices.append(f'既有的 view-transition CSS 只作用在 class {", ".join("." + s for s in scopes)}，新簡報不會套用。'
                       '請拿掉這些規則前面的 class，改成全部簡報共用；不要把別份簡報的 class 加到新簡報上。')
    deck = {
        root / f'{a.name}.md': deck_md(title, ' '.join(classes)),
        root / f'BRIEF-{a.name}.md': brief_md(title, a.name),
        root / f'OUTLINE-{a.name}.md': outline_md(title, a.name, a.report),
        root / f'NOTES-{a.name}.md': notes_md(title, a.name),
    }
    exist = [p for p in deck if p.exists()]
    if exist:
        print('以下檔案已存在，沒有建立任何檔案（不覆寫）：', file=sys.stderr)
        for p in exist:
            print(f'  {p}', file=sys.stderr)
        for n in notices:
            print('注意：' + n, file=sys.stderr)
        sys.exit(1)

    for listed in (root / 'site' / 'slides.json', root / 'slides.json'):
        if listed.is_file() and f'"{a.name}/' not in listed.read_text(encoding='utf-8'):
            notices.append(f'{listed.relative_to(root)} 沒有修改。請加上 {{ "title": "{title}", "path": "{a.name}/" }}：'
                           '沒有列出的簡報不會建置，也搜尋不到。')
    other_decks = sorted(p.stem[8:] for p in root.glob('OUTLINE-*.md'))
    made = []
    for p, content in {**deck, **create}.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, Path):
            shutil.copyfile(content, p)
        else:
            with open(p, 'x', encoding='utf-8') as f:  # 'x' fails rather than overwrite
                f.write(content)
        made.append(p)

    print('建立的檔案：')
    for p in made:
        tag = '（從 templates/slidev/ 複製或產生）' if p in create else ''
        print(f'  {p.relative_to(root)}{tag}')
    print('既有的接線：' + '、'.join(x for x, ok in (('view-transition CSS', has_vt), ('導覽方向 nav-dir', has_nav)) if ok)
          if (has_vt or has_nav) else '既有的接線：無')
    for n in notices:
        print('注意：' + n)
    for line in reference_lines(
            [('research-report.md', '寫 OUTLINE 前，報告實驗或評估結果時')] * a.report
            + [('publish.md', '這個目錄已有別份簡報（' + '、'.join(other_decks) + '）')] * bool(other_decks)
            + [('wiring.md', '有接線要手動加')] * any('沒有修改' in n or 'view-transition' in n for n in notices)):
        print(line)
    print(f'\n下一步：使用者填 BRIEF-{a.name}.md，依它寫 OUTLINE-{a.name}.md 並交使用者核准，'
          f'用 --check 檢查大綱，核准後才開始做投影片。')


if __name__ == '__main__':
    main()
