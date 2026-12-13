# 掌心有語｜臺灣手語詞彙學習平台 v1.1

給手語初學者使用：搜尋教材詞彙，用慢速和鏡像模式看懂手語影片，再用「看影片選詞」的 3 分鐘練習記起來。資料只使用提供的 `vocabulary.csv`（277 個詞，5 冊 25 個單元）和配對的圖片、影片，不新增詞彙，也不改寫手語描述。

v1.1 的修改內容見 [`docs/修改紀錄_v1.1.md`](docs/修改紀錄_v1.1.md)。

## 功能

- **詞彙搜尋：** 搜尋 `word` 和 `aliases` 欄位，完全相符的詞排在最前面。
- **單元學習：** 依冊別分組的 25 個單元，可以從第一個詞開始，用上一個／下一個詞依序學習。
- **詞彙頁：** 影片在最上方，有 0.5×、0.75×、1× 速度、重播、循環播放、鏡像翻轉，並記住上次的設定。下方有教材圖解、動作說明和教材出處。
- **3 分鐘練習：** 看影片，從 4 個選項中選出正確的詞。影片字卡作答前會被遮住，作答後顯示答案、圖解和說明；答錯的詞自動加入複習。
- **複習：** 在本機記錄「待複習／已熟悉」，再按一次可以取消；可以只練習待複習的詞。
- **無障礙：** 觸控目標 44px 以上、有跳到主要內容連結、鍵盤 1–4 可選答案。

## 專案結構

| 路徑 | 說明 |
|---|---|
| `app.py` | Flask 路由與練習 API（每次練習有獨立的 `quiz_id`） |
| `vocabulary.py` | 讀取 CSV、驗證輸入、搜尋與排序（只用 Python 標準函式庫，可在 Colab 匯入） |
| `quiz.py` | 出題與判分：`build_quiz`、`grade_answer`、`score_quiz` |
| `ai_module.py` | AI 模組：①「句子查詞」以教材詞庫斷詞，把中文句子拆成手語詞（`/sentence`、`/api/sentence`），教材查不到時改連教育部常用手語辭典官方影片，並套用教材句型提示語序；② 同單元規則推薦。不生成手語內容 |
| `grammar_rules.json` | 教材第 9–12 冊的 40 個句型（說明、公式、官方範例連結），句子查詞用來提示手語語序 |
| `data/textbook_links.csv` | 教材第 6–12 冊 496 個詞與官方教學影片連結（不含影片），由 `tools/build_textbook_links.py` 產生 |
| `data/moe_dictionary.csv` | 教育部常用手語辭典的精簡詞表（只有詞、分類、官方連結，不含影片），由 `tools/build_moe_dictionary.py` 產生 |
| `templates/` | `base.html` 是共用的頁首頁尾，`_macros.html` 是詞卡和複習按鈕 |
| `static/app.js` | 複習紀錄、播放工具、媒體錯誤提示、下拉選單連動 |
| `static/quiz.js` | 練習流程 |
| `video_timing.json` | 每支影片示範者出現（start）與淡出（end）的秒數，網頁只播這一段，避免循環時閃爍 |
| `tools/analyze_video_timing.py` | 重新產生 `video_timing.json`（需要 ffmpeg，新增或重剪影片後執行） |
| `image_bounds.json` | 每張教材圖解真正有內容的範圍，網頁只顯示這一段（裁掉邊緣殘留） |
| `tools/analyze_image_bounds.py` | 重新產生 `image_bounds.json`（需要 numpy、scipy、Pillow） |
| `tests/` | 65 個自動化測試 |
| `docs/` | 規劃、修改紀錄、系統測試表、資料卡、AI 協作紀錄、風險與限制（風險清單.md）（使用者測試紀錄表在專案資料夾的 `05_使用者測試/`） |

## 本機啟動

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:FLASK_SECRET_KEY = 'your-local-random-value'
py app.py
```

啟動後開啟 `http://localhost:5000`。

## 自動化測試

```powershell
py -m unittest discover -s tests -v
```

## Render 部署

> 日常更新與發布的完整步驟（含檢查表、出問題時怎麼退回）見 [docs/發布流程.md](docs/發布流程.md)。以下是第一次建立 Render 服務的方式。

1. 確認教材授權後，把專案推送到 GitHub（`.gitignore` 已排除 `.venv`、`.env`）。
2. 在 Render 選擇 **New + → Blueprint**，連結 GitHub 儲存庫。
3. Render 會讀取 `render.yaml`，以單一 Gunicorn worker 啟動。練習暫存在 worker 的記憶體中，所以不要調高 worker 數。
4. `FLASK_SECRET_KEY` 由 Render 自動產生。不要提交金鑰或 `.env`。

## 資料來源與授權

> 教材來源：臺灣手語教材資源網（教育部國民及學前教育署委託，國立和美實驗學校承辦；總編輯張榮興）。授權尚待確認，動作描述待教師覆核。

詳見 [`docs/資料卡.md`](docs/資料卡.md)。「句子查詞」只做逐詞對照，不是手語翻譯；本平台不提供手勢辨識，成績和複習紀錄只存在使用者的瀏覽器。
