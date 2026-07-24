# 遊戲劇情路線圖編輯器
Codex 開發規格書｜Local-first 遊戲劇情設計、腳本與分享工具

**規格版本：v0.1｜2026-07-22**


# 0. 給 Codex 的任務
> **核心任務**  
> 建立一套 Local-first 的遊戲劇情設計工具。使用者在本機以可視化路線圖規劃大綱，點擊節點撰寫完整劇情與開發資料；所有需要的位置都能插入圖片與附件；專案可儲存為模板，並能輸出成可直接分享的離線網頁、Excel、PDF，後續再加入 Google Sheets 更新功能。

請不要把它做成普通心智圖、單純文字編輯器或一般後台管理系統。這套工具的核心是：同一份結構化資料，同時服務編劇、企劃與開發組。


## 0.1 第一版的成功定義
- 使用者可以建立專案，建立章節與劇情節點，拖曳並連接分支。
- 點擊節點可以查看摘要，開啟後可編輯完整劇情、開發欄位、圖片與附件。
- 圖片不是單純檔案路徑，而是可重複引用、可反查使用位置的正式素材。
- 專案可另存成模板，下一個同流程遊戲能直接建立相同骨架。
- 可以輸出完整離線網頁；收件者解壓縮後直接打開 index.html，就能瀏覽路線圖、節點內容與圖片，不需安裝程式。
- 可以輸出 XLSX 與 PDF。Google Sheets 同步列為後續階段。


## 0.2 實作原則
- Local-first：主要資料與素材放在使用者電腦，不依賴雲端才能工作。
- Single source of truth：大綱、正文、分支、素材與輸出都來自同一份資料，不維護互相矛盾的副本。
- Stable IDs：章節、節點、連線、腳本區塊與素材都必須有永久 ID，改名後 ID 不變。
- Export is publishing：匯出是將專案發布成不同媒體，不允許匯出結果反向破壞主資料。
- 先完成可工作的閉環，再做多人協作、雲端登入與 AI 自動寫作。


# 1. 產品定位與使用情境
這是一套給遊戲編劇、企劃與開發組共同理解劇情的工具。編劇在路線圖中掌握章節、場景、選項與條件；企劃可查看節點目的、變數與素材需求；開發組可在唯讀網頁或表格中找到實際腳本、跳轉目標與演出資料。


## 1.1 主要使用者
| 角色 | 主要需求 |
| --- | --- |
| 編劇 | 建立路線、撰寫劇情、插入參考圖、管理伏筆與人物資訊。 |
| 企劃 | 確認流程、條件、旗標、完成狀態、素材需求與版本。 |
| 程式／開發組 | 查詢節點 ID、跳轉、條件、腳本行、背景、立繪、音效與備註。 |
| 美術／演出 | 查看場景參考、角色表情、分鏡、構圖與圖片標註。 |
| 客戶／主管 | 透過網頁或 PDF 唯讀審閱，不接觸主專案資料。 |


## 1.2 典型工作流程
1. 從模板建立新專案。
2. 建立章節，在路線圖新增劇情、選項、條件、戰鬥與結局節點。
3. 點擊節點，在右側檢視摘要；開啟節點後編輯完整內容。
4. 把場景圖、人物設計、分鏡或 UI 示意拖入任意需要的位置。
5. 執行流程檢查，確認沒有孤立節點、失效跳轉或未定義變數。
6. 輸出離線網頁交給開發組瀏覽，並視需求輸出 XLSX 或 PDF。
7. 新專案沿用同一套流程時，將原專案骨架或設定另存為模板。


# 2. 技術架構定案
> **建議架構**  
> 第一階段做成本機啟動的 Web App：React + TypeScript 前端、FastAPI 後端、SQLite 資料庫。使用啟動器在本機啟動服務並自動開啟瀏覽器。功能穩定後，再用 Tauri 2 將前端與 Python sidecar 包裝成 Windows 桌面程式。


## 2.1 前端
| 用途 | 建議 |
| --- | --- |
| 框架 | React + TypeScript + Vite |
| 路線圖 | React Flow（自訂節點、連線、縮放、框選、多選、mini map） |
| 正文／圖文編輯 | Tiptap（JSON document 格式；支援圖片 block、表格、標題、引用與自訂節點） |
| 狀態管理 | Zustand |
| 伺服器資料 | TanStack Query |
| UI | 自建簡潔設計系統；可搭配 Radix UI。避免套成制式卡片後台。 |
| 路由 | React Router；本機 App 使用 browser routing，靜態分享版使用 hash routing。 |


## 2.2 後端
| 用途 | 建議 |
| --- | --- |
| API | FastAPI |
| ORM | SQLAlchemy 2.x 或 SQLModel；建議 SQLAlchemy 2.x + Alembic。 |
| 資料庫 | MVP 使用 SQLite；保留未來切換 PostgreSQL 的可能。 |
| 圖片處理 | Pillow：產生縮圖、讀取尺寸、旋轉修正、轉換網頁版圖片。 |
| XLSX | openpyxl |
| PDF | 先渲染共用 HTML 模板，再由 Playwright Chromium 列印成 PDF。 |
| 靜態網頁輸出 | 生成完整離線 SPA，資料使用 data.js 或 inline JSON，不依賴 file:// fetch。 |


## 2.3 第一版啟動方式
```text
story-planner.exe 或 run_story_planner.bat
        ↓
啟動 FastAPI（localhost 隨機可用 port）
        ↓
確認健康檢查成功
        ↓
自動開啟預設瀏覽器
        ↓
使用者關閉啟動器後，安全停止本機服務
```

第一版不要先處理 Tauri、登入、雲端部署。先用可重複啟動的本機 Web App 驗證產品流程，桌面封裝排在功能穩定之後。


# 3. 專案儲存格式
每個專案是一個可搬移、可備份的資料夾。資料庫只存結構化資料與相對路徑，不把大型原圖直接塞進 SQLite BLOB。

```text
幽町奇譚.storyproject/
├─ project.db
├─ manifest.json
├─ assets/
│  ├─ originals/
│  ├─ web/
│  └─ thumbnails/
├─ attachments/
├─ exports/
└─ backups/
```


## 3.1 manifest.json
- project_id、名稱、格式版本、建立時間、最後開啟時間。
- 最低相容 App 版本與資料庫 schema 版本。
- 預設輸出設定與專案語言。
- 不得儲存絕對磁碟路徑；所有路徑以專案根目錄為基準。


## 3.2 專案交換格式
完整專案可壓縮成 .storyzip。匯入時解壓到使用者選定位置，檢查 manifest 與 schema，必要時執行 migration。


# 4. 核心資料模型
以下模型先以關聯式資料表實作。Tiptap 正文可存 JSON，但流程、素材與引用關係不可藏在無法查詢的大 JSON 裡。

| 模型 | 必要欄位／用途 |
| --- | --- |
| Project | id、name、description、language、settings_json、created_at、updated_at |
| Chapter | id、project_id、title、summary、sort_order、status |
| StoryNode | id、chapter_id、node_type、title、summary、purpose、status、position_x/y、cover_asset_id、metadata_json |
| StoryEdge | id、source_node_id、target_node_id、label、edge_type、condition_expression、sort_order |
| NodeDocument | node_id、tiptap_json、plain_text_cache、updated_at |
| ScriptBlock | id、node_id、sort_order、block_type、speaker_id、text、expression、command、metadata_json |
| Choice | id、node_id、label、condition_expression、target_node_id、sort_order |
| Variable | id、project_id、name、data_type、initial_value、description |
| VariableEffect | id、node_id、variable_id、operation、value、timing |
| Character | id、name、aliases、description、default_asset_id、metadata_json |
| Location | id、name、description、default_asset_id、metadata_json |
| Asset | id、project_id、kind、name、relative_path、web_path、thumbnail_path、mime_type、width、height、hash、status、metadata_json |
| AssetUsage | id、asset_id、entity_type、entity_id、usage_role、sort_order、caption |
| Attachment | id、project_id、name、relative_path、mime_type、size、entity_type、entity_id |
| Template | 獨立模板資料，包含章節骨架、節點類型、欄位、狀態、輸出 profile 與命名規則。 |
| Revision | 第二階段：entity_type、entity_id、snapshot/diff、created_at、author。 |


## 4.1 ID 規則
- 資料庫主鍵使用 UUID。
- 另提供使用者可讀編號，例如 SC001、CH001、CG003；編號可重新排序，但 UUID 永遠不變。
- 匯出網頁與 Sheets 以可讀編號為主，並保留 UUID 作為隱藏或資料層識別。


## 4.2 節點類型
| 類型 | 用途 |
| --- | --- |
| scene | 一般劇情／對話場景 |
| choice | 玩家選項與多出口 |
| condition | 依旗標、數值或條件分流 |
| battle | 戰鬥前後劇情或關卡節點 |
| minigame | 小遊戲或互動事件 |
| cutscene | 過場、動畫、演出 |
| junction | 純流程匯合，不承載正文 |
| ending | 結局 |
| note | 不參與正式流程的設計備註 |


# 5. 主要介面與資訊架構

## 5.1 App Shell
| 區域 | 主要內容 | 互動重點 |
| --- | --- | --- |
| 頂部工具列 | 專案名稱、搜尋、儲存狀態、預覽、檢查、匯出 | 重要狀態始終可見 |
| 左側 | 章節／資料樹、角色、地點、變數、素材庫 | 拖曳排序、收合與定位 |
| 中央 | 劇情路線圖 Canvas | 新增、連線、縮放、框選、多選 |
| 右側 | 節點檢視器、摘要、欄位、圖片、附件 | 選到節點後即時顯示 |
| 底部狀態列 | 縮放比例、選取數、未儲存狀態、流程警告 | 不打斷操作的即時回饋 |


## 5.2 左側資料樹
- 章節與節點階層。
- 角色、地點、變數、素材庫、模板與匯出紀錄入口。
- 支援拖曳排序、收合、搜尋與狀態圖示。
- 點擊節點時，中央路線圖聚焦該節點。


## 5.3 中央路線圖
- 新增、拖曳、複製、刪除、框選與多選節點。
- 連線時驗證來源與目標，不允許無效自連線。
- 節點可顯示封面縮圖、標題、編號、摘要、狀態、角色數與素材數。
- 可切換「縮圖＋摘要」「純文字」「緊湊」三種密度。
- 支援章節分組、mini map、Fit View、鎖定位置與自動排列。自動排列可列第二階段。


## 5.4 右側節點檢視器
| 區塊 | 內容 |
| --- | --- |
| 基本 | 編號、標題、類型、章節、狀態、負責人 |
| 摘要 | 劇情摘要、本段目的、玩家已知資訊、揭露資訊 |
| 流程 | 前置、出口、選項、條件、旗標變更 |
| 場景 | 時間、地點、登場人物 |
| 開發 | 背景、立繪、CG、BGM、SE、演出與程式備註 |
| 圖片 | 節點封面、內文圖片、參考圖與附件 |


## 5.5 節點完整頁
雙擊節點或按「開啟」進入完整頁面。頁面採頁籤或分區，至少包含「設計」「劇情正文」「開發腳本」「圖片與附件」「流程與變數」。返回路線圖時保留原本縮放與視角。


# 6. 劇情正文與開發腳本

## 6.1 設計層
- 場景目的。
- 玩家進入本段前知道什麼。
- 本段新增／隱藏的資訊。
- 情緒、節奏與演出意圖。
- 伏筆、回收與禁止提前揭露的內容。
- 前置條件與完成結果。


## 6.2 正文層
使用 Tiptap 編輯器，支援段落、標題、角色台詞、旁白、指令、引用、表格、圖片、附件連結與自訂 block。儲存格式使用 Tiptap JSON，同時產生純文字快取供搜尋與匯出。


## 6.3 開發腳本層
| 欄位 | 例 |
| --- | --- |
| 行號 | SC014-004 |
| 類型 | TALK / NARRATION / ACT / BG / BGM / SE / CHOICE / COMMAND |
| 角色 | 房東 |
| 表情／姿勢 | 微笑／面向左 |
| 內容 | 你昨天不是已經送過來了嗎？ |
| 背景／素材 | BG_INN_01 |
| 演出 | 淡入、鏡頭微推 |
| 備註 | 語氣平靜，不要做成威脅感 |

第一版可允許使用者手動建立 ScriptBlock。正文與表格是否完全雙向轉換，先不要承諾；最穩妥的做法是讓兩者共用結構化 block，正文只是一種呈現模式。


# 7. 圖片與附件系統
> **必要要求**  
> 任何合理需要圖片的位置都能插圖：路線圖節點封面、摘要、設計說明、正文中間、開發腳本、角色、地點、素材項目與一般附件區。圖片必須以 Asset 引用，不是把絕對路徑直接寫進內容。


## 7.1 圖片輸入方式
- 檔案選擇。
- 拖曳檔案進入編輯器或節點。
- 從剪貼簿貼上圖片。
- 從素材庫選擇既有圖片。
- 同一張圖可被多個節點引用，不重複複製。


## 7.2 圖片在內容中的設定
| 設定 | 說明 |
| --- | --- |
| 用途 | 場景、角色、表情、服裝、CG、分鏡、地圖、道具、UI、特效、開發截圖、其他 |
| 標題／說明 | 顯示在圖片下方，支援「只參考構圖，不參考色調」等具體備註。 |
| 替代文字 | 供搜尋、無障礙與圖片載入失敗時使用。 |
| 版面 | 左／中／右、寬度比例、原尺寸、滿版。 |
| 是否為節點封面 | 設為封面後顯示於路線圖節點。 |
| 是否包含於輸出 | 可針對 Web、PDF、Sheets 分別設定。 |


## 7.3 素材處理流程
```text
匯入原圖
  ↓ 計算 SHA-256，避免重複
保存 assets/originals
  ↓
產生 web 版本（限制長邊、保留合理品質）
  ↓
產生 thumbnail（例如 320px）
  ↓
建立 Asset 記錄與 AssetUsage 引用
```

- 保留原圖，不覆寫使用者檔案。
- 修正 EXIF 方向。
- 透明 PNG 保持透明；照片類可產生 WebP 或壓縮 JPEG。
- 路線圖只載入縮圖，避免大型專案卡頓。
- 刪除素材前必須列出使用位置；被引用的素材不可直接永久刪除。


## 7.4 素材庫
- 依類型、狀態、角色、章節與標籤篩選。
- 格狀與列表檢視。
- 查看原圖、尺寸、來源、版本、負責人、備註與使用位置。
- 替換原圖後，所有引用處自動更新。
- 可將某素材標為「定稿」「草稿」「待替換」「僅內部」。


## 7.5 圖片標註（第二階段）
提供非破壞式標註：箭頭、矩形、編號、文字與簡單模糊。標註資料另存 JSON overlay，原圖不變。第一版只需保留資料模型與 UI 擴充位置，不必先做畫布編輯器。


# 8. 模板系統
模板不是複製一份完整舊專案，而是保存可重複使用的工作流程與骨架。建立模板時，預設不包含劇情正文與專案特有素材。

| 模板內容 | 例 |
| --- | --- |
| 章節骨架 | 序章、共通線、角色 A、角色 B、真結局 |
| 節點類型 | 場景、選項、好感度條件、戰鬥前、戰鬥後、結局 |
| 欄位設定 | 是否顯示伏筆、素材、BGM、語音 ID 等欄位 |
| 狀態流程 | 草稿 → 內部確認 → 客戶確認 → 定稿 |
| 編號規則 | SC{000}、CH{000}、CG{000} |
| 預設變數 | 好感度、章節進度、共通旗標 |
| 輸出 profile | Sheets 分頁、PDF 樣式、網頁顯示欄位 |


## 8.1 內建模板
- 視覺小說／多角色分支。
- 手遊活動劇情。
- 恐怖探索／道具條件與多結局。
- 空白專案。


# 9. 匯出與分享

## 9.1 離線網頁：第一優先
離線網頁是開發組主要瀏覽方式。輸出結果應能直接壓縮傳送，解壓後雙擊 index.html 即可使用，不要求 Node、Python、伺服器或網路。

```text
幽町奇譚_開發版/
├─ index.html
├─ app.js
├─ app.css
├─ data.js
├─ assets/
│  ├─ images/
│  ├─ thumbnails/
│  └─ attachments/
└─ README.txt
```

- 不要在 file:// 環境使用 fetch(project.json)，以免瀏覽器 CORS／本機檔案限制。資料輸出成 data.js：window.__PROJECT_DATA__ = {...}，或直接 inline 到 HTML。
- 靜態版採 hash routing，例如 index.html#/node/SC014，避免需要伺服器 rewrite。
- 可查看路線圖、章節、節點摘要、完整正文、開發腳本、圖片與附件。
- 圖片燈箱、縮放、搜尋、章節篩選、狀態篩選。
- 唯讀，不包含編輯 API、資料庫或未被授權輸出的內部素材。
- 更新時重新輸出整包；可在首頁顯示專案版本與匯出時間。


## 9.2 XLSX
| 工作表 | 內容 |
| --- | --- |
| 01_劇情大綱 | 節點 ID、章節、標題、摘要、前置、出口、狀態 |
| 02_完整腳本 | 節點 ID、行號、類型、角色、表情、內容、演出、備註 |
| 03_選項與分支 | 選項、條件、跳轉目標 |
| 04_變數與旗標 | 名稱、型別、初始值、設定位置、使用位置 |
| 05_素材需求 | 素材 ID、類型、名稱、節點、狀態、負責人、參考圖 |
| 06_修改資訊 | 專案版本、匯出時間；第二階段加入正式 revision log |

XLSX 中圖片預設使用縮圖或檔名＋節點連結，不要把所有原圖塞入工作簿。


## 9.3 Google Sheets（第二階段）
- 使用 Google OAuth，建立新試算表或更新既有 spreadsheet_id。
- 由主專案單向發布到 Sheets；第一版不要雙向同步。
- 保留人工備註欄的需求可在後續設計成「受保護輸出欄位＋人工欄位」，避免更新時覆蓋。
- 圖片先放縮圖 URL 或指向唯讀網頁的節點連結。若要上傳圖片到 Drive，列為獨立功能。


## 9.4 PDF
- 使用與靜態網頁共用的 HTML 渲染層，再由 Chromium 列印成 PDF。
- 輸出 profile：劇情企劃書、章節大綱、完整劇本、單一路線、角色台詞集、素材需求表。
- 圖片選項：不含、每節點一張主要圖、所有內文圖、素材附錄。
- 大型流程圖輸出為 A3 橫式或獨立圖片；不要硬塞進 A4 正文。


# 10. 流程與資料檢查機制
| 檢查項目 | 判定 |
| --- | --- |
| 孤立節點 | 沒有任何入口，且不是起始節點或 note。 |
| 死路 | 非 ending 節點沒有任何出口。 |
| 失效跳轉 | Edge 或 Choice 指向不存在節點。 |
| 不可達結局 | 從起始節點無法走到 ending。 |
| 未定義變數 | 條件或效果引用不存在的 Variable。 |
| 變數未被設定 | 條件使用某變數，但流程中沒有初始化或修改。 |
| 循環 | 偵測 cycle；允許但要警告，並標示循環路徑。 |
| 缺少素材 | 節點狀態為完成／定稿，但必填素材欄位缺失。 |
| 編號重複 | 同一專案可讀編號重複。 |
| 遺失檔案 | Asset 記錄存在，但實體檔案不存在或 hash 不符。 |

檢查結果可點擊，直接聚焦對應節點或素材。警告不應阻止儲存；只有資料損壞或無法匯出的錯誤才阻止發布。


# 11. 儲存、備份與版本

## 11.1 自動儲存
- 欄位輸入 debounce 儲存；拖曳節點在 drag end 儲存。
- 畫面顯示「已儲存／儲存中／儲存失敗」。
- 後端 API 使用 transaction，避免只寫入一半。
- 關閉頁面前若仍有未送出變更，顯示警告。


## 11.2 備份
- 手動「建立備份」：將資料庫與必要檔案壓成 timestamp .storyzip。
- 自動備份：每日第一次開啟專案，或達到設定的間隔時建立。
- 保留數量可設定，預設 10 份。


## 11.3 修訂歷史
第二階段加入節點 revision、版本比較與發布版本。MVP 先確保自動儲存與完整備份可靠，不要一開始實作 Google Docs 等級的逐字協作歷史。


# 12. 搜尋、篩選與導覽
- 全專案搜尋：節點標題、摘要、正文純文字、角色、地點、素材名稱與備註。
- 結果依類型分組，點擊後定位節點或開啟內容。
- 路線圖篩選：章節、節點類型、狀態、角色、地點、是否有圖片、是否有警告。
- 支援「只顯示某角色相關路線」與「只顯示從某節點可達的後續」。後者可列第二階段。


# 13. API 草案
以下只是起始契約，可依實作調整，但不要讓前端直接讀寫 SQLite。

```text
GET    /api/projects
POST   /api/projects
GET    /api/projects/{project_id}
PATCH  /api/projects/{project_id}

GET    /api/projects/{project_id}/chapters
POST   /api/projects/{project_id}/chapters
PATCH  /api/chapters/{chapter_id}

GET    /api/projects/{project_id}/graph
POST   /api/projects/{project_id}/nodes
PATCH  /api/nodes/{node_id}
DELETE /api/nodes/{node_id}
POST   /api/projects/{project_id}/edges
PATCH  /api/edges/{edge_id}
DELETE /api/edges/{edge_id}

GET    /api/nodes/{node_id}/document
PUT    /api/nodes/{node_id}/document
GET    /api/nodes/{node_id}/script-blocks
PUT    /api/nodes/{node_id}/script-blocks

POST   /api/projects/{project_id}/assets/import
GET    /api/projects/{project_id}/assets
PATCH  /api/assets/{asset_id}
POST   /api/assets/{asset_id}/replace
GET    /api/assets/{asset_id}/usages

POST   /api/projects/{project_id}/validate
POST   /api/projects/{project_id}/exports/html
POST   /api/projects/{project_id}/exports/xlsx
POST   /api/projects/{project_id}/exports/pdf

GET    /api/templates
POST   /api/templates
POST   /api/projects/from-template
```


# 14. 建議的程式碼結構
```text
story-planner/
├─ frontend/
│  ├─ src/
│  │  ├─ app/
│  │  ├─ features/graph/
│  │  ├─ features/node-editor/
│  │  ├─ features/assets/
│  │  ├─ features/templates/
│  │  ├─ features/exports/
│  │  ├─ components/
│  │  ├─ lib/
│  │  └─ styles/
│  └─ vite.config.ts
├─ backend/
│  ├─ app/
│  │  ├─ api/
│  │  ├─ models/
│  │  ├─ schemas/
│  │  ├─ services/
│  │  │  ├─ project_service.py
│  │  │  ├─ asset_service.py
│  │  │  ├─ validation_service.py
│  │  │  └─ export_service.py
│  │  ├─ exporters/
│  │  ├─ migrations/
│  │  └─ main.py
│  └─ tests/
├─ static-export-app/
│  └─ 唯讀分享版的獨立前端
├─ launcher/
├─ sample-project/
└─ docs/
```

靜態分享版最好是獨立 build target，重用前端的顯示元件與設計 tokens，但不包含編輯功能、API client 與管理介面。


# 15. 分階段開發計畫

## Phase 0：骨架與資料安全
- 建立 monorepo、FastAPI、React、SQLite、Alembic。
- 完成專案建立／開啟、manifest、相對路徑與基本備份。
- 提供 sample project 與基本測試。


## Phase 1：可工作的核心閉環（最高優先）
- 章節樹。
- React Flow 路線圖、節點與連線 CRUD。
- 右側節點檢視器與完整節點頁。
- Tiptap 正文儲存。
- 素材匯入、縮圖、節點封面、內文圖片與附件。
- 自動儲存與基本流程檢查。
- 離線 HTML 匯出。


## Phase 2：交付與重複使用
- 模板建立與套用。
- XLSX 與 PDF 匯出。
- 素材庫反查與替換。
- 搜尋、篩選、匯出 profile。
- Windows 啟動器與安裝包。


## Phase 3：協作與進階能力
- Google Sheets 單向更新。
- Revision、版本比較、發布版本。
- 圖片標註。
- 留言、權限、雲端部署。
- AI 輔助拆腳本、檢查設定與翻譯。


# 16. MVP 驗收標準
| 情境 | 必須通過 |
| --- | --- |
| 建立專案 | 可指定名稱與儲存位置，建立完整 .storyproject 結構。 |
| 路線圖 | 可建立 30 個以上節點、連線、拖曳、縮放、儲存後重開位置不變。 |
| 節點內容 | 摘要、正文、開發欄位可儲存；重新開啟內容一致。 |
| 圖片 | 可拖入、貼上、從素材庫引用；路線圖顯示縮圖；替換素材後引用同步更新。 |
| 附件 | 可附加一般檔案，網頁輸出後可開啟或下載。 |
| 流程檢查 | 能指出孤立節點、死路、失效跳轉與未定義變數。 |
| HTML 輸出 | 在無網路、無本機服務的另一台 Windows 電腦上，雙擊 index.html 可查看內容與圖片。 |
| 資料搬移 | 整個專案資料夾移到其他磁碟後仍能開啟，沒有絕對路徑失效。 |
| 備份 | 能建立 .storyzip，並在新位置匯入恢復。 |
| 效能 | 200 節點、500 張縮圖的測試專案仍可基本操作；路線圖不載入原尺寸圖片。 |


# 17. 第一版明確不做
- 多人即時共同編輯。
- Google Sheets 雙向同步。
- 完整雲端帳號與權限系統。
- Unity／Unreal 直接匯入。
- AI 自動寫完整劇本。
- Photoshop 等級的圖片編輯。
- 手機版完整編輯。
- 複雜排版桌面出版功能。

這些功能不是永遠不做，而是不得阻塞第一版核心閉環。


# 18. UI 與互動方向
- 整體像專業的編輯工作台，不像企業後台或滿畫面卡片的 dashboard。
- 路線圖是視覺中心；左側樹與右側 inspector 保持穩定，不頻繁跳動。
- 資訊密度中等偏高，但文字尺寸、層級與留白必須清楚。
- 圖片節點要能帶出視覺節奏，但縮圖不能搶走標題與流程。
- 危險操作需二次確認；自動儲存不使用打斷式通知。
- 鍵盤操作：Delete、Ctrl/Cmd+S、Ctrl/Cmd+Z、複製貼上、搜尋、Fit View。


# 19. 測試要求

## 19.1 後端
- 資料庫 migration。
- 專案搬移後相對路徑。
- 素材重複 hash、替換與使用反查。
- 刪除節點時連線、選項與素材引用的處理。
- 流程檢查圖演算法。
- HTML／XLSX／PDF 匯出資料完整性。


## 19.2 前端
- 節點建立、連線、拖曳與重新載入。
- 正文與圖片 block 儲存。
- 素材拖放、節點封面與燈箱。
- 搜尋、篩選與警告定位。
- 大專案操作效能。


## 19.3 端對端
建立 sample project → 編輯節點 → 插入圖片 → 建立分支 → 執行檢查 → 匯出離線網頁 → 以 file:// 開啟並點進節點。這條流程必須有自動化或至少可重複的 smoke test。


# 20. 建議的 Codex 執行順序
1. 先讀完本規格，建立 docs/architecture.md 與 docs/decisions.md，列出任何必要假設。不要先寫大量 UI。
2. 建立最小專案骨架與 sample project，確認建立、儲存、重開與搬移都可靠。
3. 完成 StoryNode／StoryEdge API 與 React Flow 基本路線圖。
4. 完成節點 inspector 與完整節點頁，再加入 Tiptap。
5. 建立 Asset／AssetUsage 與圖片處理；確認同一素材可多處引用。
6. 完成靜態唯讀網頁輸出，先證明 file:// 能直接開啟。
7. 補流程檢查、搜尋、模板、XLSX、PDF。
8. 功能穩定後才處理 Windows 包裝與 Google Sheets。

> **不要偷換產品**  
> 若實作途中遇到複雜度，不要把圖片退化成檔案路徑、把節點內容退化成一大段文字、把離線網頁退化成需要啟動伺服器的網站，也不要把模板做成單純複製舊資料夾。這四項是產品價值的核心。


# 21. 建議的示範專案
建立一個小型恐怖探索遊戲作為 seed data，用來驗證路線圖、圖片、條件與輸出。

```text
序章：抵達民宿
  ↓
SC001 車站
  ↓
SC002 民宿（插入場景圖）
  ↓
CH001 是否相信房東
  ├─ 相信 → SC003 留在房間
  └─ 不信 → SC004 外出調查
                ↓
           COND001 是否取得鑰匙
              ├─ 是 → END_TRUE
              └─ 否 → END_NORMAL
```

- 至少 8 個節點、2 個選項、1 個條件、2 個結局。
- 至少 3 張圖片：節點封面、正文插圖、角色素材。
- 至少 2 個變數與 1 個未定義變數警告案例。
- 輸出 HTML、XLSX 與 PDF 的測試資料。


# 22. 最終交付期待
第一個可交付版本不是概念 mockup，而是一套能真正建立專案、寫內容、插圖、保存、重開與輸出離線網頁的工具。UI 可以先保持克制，但資料安全、專案可搬移、圖片引用與輸出完整性不能是假功能。

每完成一個 Phase，更新 README、資料庫 schema、API 文件、測試方式與已知限制。任何偏離本規格的決定，請寫入 docs/decisions.md，包含原因與替代方案。


---

規格結束。
