# 臺灣手語學習平台 v1.0 規劃

## 使用者與目標

以 23 歲、幾乎零基礎的大學生為主要使用者。因曾遇到需要協助的聽障者，使用者希望利用零碎時間查找教材詞彙、觀看影像並持續複習。平台只呈現提供的 `vocabulary.csv`（84 筆）及其配對素材；CSV 中的描述、來源、影片時間與覆核狀態均沿用原資料。

## v1.0 範圍

- 詞彙查詢：依 CSV 的 `word` 與 `aliases` 欄位搜尋。
- 圖片及影片：顯示 CSV 指定的圖片與影片，不改編素材內容。
- 單元瀏覽：依 CSV 的冊別、單元與單元名稱瀏覽。
- 本機複習紀錄：用瀏覽器 `localStorage` 標示待複習／已熟悉；資料留在目前裝置。
- 每日 3 分鐘測驗：每次最多隨機抽 5 筆有可用圖片或影片的 CSV 詞彙；正解與干擾選項均取自詞彙資料。作答後立即顯示正解、圖片／影片、原始描述、來源與覆核狀態。錯題加入本機複習清單，成績只存在瀏覽器。
- 詞彙詳情：顯示原始 `verification_status`、影片來源、圖片來源及頁碼。
- 受控推薦：v1.0 使用規則式 AI 預留模組，僅從 CSV 挑選同單元／同分類既有詞目；不生成手語詞彙、動作、描述或翻譯。推薦須標示「AI 生成」及「待教師覆核」。無資料可推薦時固定回覆「查無資料」。

特徵檢索、情境課程、句子卡與 LLM 整合均不屬於 v1.0。

## 系統架構圖

```mermaid
flowchart LR
    STUDENT[學生] --> BROWSER[響應式瀏覽器介面]
    BROWSER --> SEARCH[詞彙查詢與單元瀏覽]
    BROWSER --> DETAIL[詞彙詳情／圖片／影片播放]
    BROWSER --> REVIEW[本機複習紀錄與測驗成績 localStorage]
    SEARCH --> FLASK[Python Flask Web Service]
    DETAIL --> FLASK

    subgraph SERVER[Render Web Service]
        FLASK --> CORE[獨立 Python 核心模組 vocabulary.py]
        FLASK --> QUIZ[獨立出題判分模組 quiz.py]
        CORE --> CSV[(vocabulary.csv · 84 筆)]
        FLASK --> AI[受控規則式推薦模組 ai_module.py]
        AI --> CSV
        FLASK --> MEDIA[提供的 images／videos 素材]
    end

    GH[GitHub 原始碼與素材] --> RENDER[Render Web Service 部署]
    RENDER --> SERVER
    ENV[Render 環境變數] -. Flask 金鑰／未來 LLM 金鑰 .-> FLASK
    AI -. v1.0 不呼叫外部 LLM .-> ENV
```

## 使用者流程圖

```mermaid
flowchart TD
    A[開啟平台] --> B{選擇入口}
    B -->|輸入詞彙| C[檢查空白與輸入格式]
    B -->|選冊別／單元| D[讀取 CSV 中的單元清單]
    B -->|每日測驗| Q[隨機抽出最多 5 題]
    Q --> Q1[觀看題目圖片或影片並選詞]
    Q1 --> Q2[伺服器判分並立即回傳正解與原始教材內容]
    Q2 --> Q3{答錯？}
    Q3 -->|是| Q4[錯題寫入本機複習清單]
    Q3 -->|否| Q5[前往下一題]
    Q4 --> Q5
    Q5 -->|尚有題目| Q1
    Q5 -->|全部完成| Q6[結果頁：得分與待複習詞]
    Q6 --> Q7[測驗紀錄寫入 localStorage]
    C -->|格式錯誤| E[顯示友善提示並保留輸入]
    C -->|有效| F[查詢 CSV 詞目／別名／描述]
    D -->|有效選擇| G[列出該單元既有詞彙]
    D -->|無效選擇| E
    F --> H{找到詞彙？}
    H -->|否| I[顯示查無資料]
    H -->|是| J[結果卡：原始圖片、影片與詞彙]
    G --> J
    J --> K[開啟詞彙詳情]
    K --> L[查看 verification_status 與來源]
    K --> M[播放影片／查看圖片]
    K --> N[查看資料庫內相近詞推薦]
    N --> O[顯示 AI 生成／待教師覆核標籤]
    J --> P[加入待複習或標記已熟悉]
    K --> P
    P --> Q[寫入瀏覽器 localStorage]
    Q --> R[在本機複習紀錄查看／移除]
```

## 資料與 AI 流程圖

```mermaid
flowchart TD
    IN[輸入：查詢文字或詞彙 ID] --> CHECK{輸入檢查}
    CHECK -->|空白／格式錯誤| INPUTERR[輸出友善錯誤訊息]
    CHECK -->|通過| LOAD[讀取並驗證 vocabulary.csv]
    LOAD -->|檔案不存在／欄位或 CSV 格式錯誤| CSVERR[輸出資料錯誤訊息；停止推薦]
    LOAD -->|有效| MATCH[核心模組依 CSV 欄位查詢]
    MATCH -->|無匹配| NOMATCH[輸出：查無資料]
    MATCH -->|匹配資料| SEED[輸入：既有詞彙列及其 book／unit／category]
    SEED --> AI[AI 介入：規則式相近詞推薦]
    AI --> RULE{只用 CSV 的同單元或同分類關係}
    RULE -->|無法判定／無候選| NOMATCH
    RULE -->|有候選| PICK[僅回傳候選 CSV 詞目與 ID]
    PICK --> LABEL[標示：AI 生成／待教師覆核]
    LABEL --> OUT[輸出：推薦詞目、來源、verification_status、原始圖片／影片]
    OUT --> REVIEW[人工覆核：臺灣手語教師確認推薦關聯與原始教材]
    OUT --> MEDIAERR{媒體是否可載入？}
    MEDIAERR -->|否| MEDIAFALLBACK[顯示媒體載入錯誤與重試提示]
    MEDIAERR -->|是| DISPLAY[顯示查詢結果與媒體]
    NOMATCH --> DISPLAY
```

AI 模組不得產生手勢動作、詞義、描述或翻譯。後續若接 LLM，金鑰只能由環境變數讀取；輸入與可用參考資料仍限於核准的 CSV，輸出需經人工覆核。未來如無法從資料證明關聯，一律回覆「查無資料」。

## Codex 開發提示詞

```text
請在目前 GitHub 專案中完成臺灣手語學習平台 v1.0。先讀取專案檔案與 docs/v1-planning.md，再依既有架構實作。

### 資料約束
- 唯一詞彙資料來源是根目錄 vocabulary.csv，預期 84 筆；保留原文、來源、verification_status 與相對媒體路徑。
- 不自行新增、改寫、推測、翻譯或補完任何手語詞彙與動作描述。
- CSV 欄位錯誤、檔案缺少、媒體不存在時要顯示友善訊息，不得讓網站直接崩潰。

### v1.0 僅實作
1. 僅以 CSV 的 word 與 aliases 欄位查詢。
2. 顯示 CSV 配對圖片與 MP4 影片。
3. 依 CSV book、unit、unit_name 瀏覽單元。
4. 詞彙詳情頁顯示原始 verification_status、來源欄位與 AI 使用標示。
5. 使用 localStorage 保存待複習／已熟悉狀態，明確告知資料只存在本機。
6. 每日 3 分鐘測驗：每次由有可用圖片或影片的資料中隨機抽最多 5 題；題目呈現圖片／影片，選項僅使用 CSV 中的詞目。答題後立即回傳正誤、原詞圖片／影片、原始說明、來源和覆核狀態；錯題加入本機複習清單。題庫少於 5 筆時以現有題數進行並顯示提示；無題可用時提供返回入口，不崩潰。測驗結果與紀錄只存瀏覽器 localStorage。
7. 受控 AI 預留模組目前使用規則式邏輯，僅由 CSV 同單元或同分類挑選既有詞目作為相近推薦／優先干擾選項；不生成詞義、描述、手語動作、句子或翻譯。無候選或無法判斷時回覆「查無資料」。畫面標示「AI 生成」及「待教師覆核」。

### 技術與安全
- 後端使用 Python Flask，部署目標為 Render Web Service，採用 Gunicorn 啟動。
- 將讀取 CSV、輸入檢查、詞彙查詢寫在獨立的 vocabulary.py，只依賴 Python 標準函式庫，至少提供 load_vocabulary、validate_query、search_vocabulary 三個函式，能在 Google Colab 從 CSV 路徑匯入使用。將出題、單題判分和總分計算寫在獨立 quiz.py，至少提供 build_quiz、grade_answer、score_quiz 三個函式；可從 Colab 載入 CSV 後匯入執行。
- API 金鑰與 Flask secret 一律讀取環境變數。不得寫入程式、前端、範例資料或 GitHub；加入 .gitignore 忽略 .env，範例檔只放空值／非秘密佔位字串。
- 不實作特徵檢索、情境課程、句子卡、手語辨識、外部 LLM 呼叫或其他未列功能。
- 加上空白輸入、過長或控制字元查詢、查無資料、CSV 格式錯誤、單元選擇錯誤、題庫不足及影片／圖片載入失敗的友善處理。

### 部署與文件
- 提供 requirements.txt、render.yaml、.gitignore 與繁體中文 README。
- README 說明本機啟動、Colab 匯入、Render Web Service 設定、環境變數及教材／媒體授權確認事項。
- 補上資料與 AI Mermaid 流程圖，包含輸入、處理、輸出、AI 介入、人工覆核及錯誤路徑。
- 加上 unittest，自動驗證 84 筆來源資料、查詢、出題選項資料來源、判分、題庫不足與 Flask 頁面/API 主要流程。
- 完成時列出實作檔案與需由臺灣手語教師覆核的部分。不得擅自推送 GitHub 或部署公開服務。
```
