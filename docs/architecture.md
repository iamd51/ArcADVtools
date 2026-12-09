# 架構

## 目標

同一份結構化資料同時支援編劇的大綱與正文、企劃的流程條件，以及開發組的腳本與唯讀交付。主資料永遠留在可搬移的 `.storyproject` 資料夾。

## 執行架構

- `frontend/`：React、TypeScript、Vite、React Flow、Tiptap。
- `backend/`：FastAPI、SQLAlchemy、SQLite、Pillow、openpyxl。
- `sample-project/幽町奇譚.storyproject/`：示範專案、素材、輸出與資料庫。
- `projects/`：預設的新專案位置；使用者也能指定其他磁碟或資料夾，每個專案都有獨立 SQLite、素材、附件與輸出。
- `.storyplanner-projects.json`：外部專案登錄表，只保存專案 ID 與絕對路徑，不複製專案內容；專案內部資源仍一律使用相對路徑。
- `templates/`：使用者保存的自訂故事骨架 JSON；與任何單一專案資料庫分離。
- `backend/desktop.py`：安裝版 production 入口；在 `127.0.0.1:47653` 同時提供 API 與建置後前端，再由 Windows WebView2 原生視窗承載介面。視窗保留標準最小化、最大化、縮放與調整大小能力，關閉最後一個視窗時同步結束本機服務。
- `packaging/`：PyInstaller、Inno Setup、程式圖示與可重現的可攜版／安裝版煙霧測試。
- 前端透過 `/api` 存取後端；Vite 開發伺服器代理到 `127.0.0.1:8000`。
- production 前端將 React、React Flow、Tiptap／ProseMirror、圖示與其他供應商套件拆成可長期快取的獨立 chunk；素材選擇器以動態 import 延遲到實際開啟時載入。
- Figma 發佈不使用無法寫入任意圖層的 REST API。後端把最新快照原子寫入本機資料目錄，`figma-plugin/` 接收器再透過 loopback 端點讀取快照，使用 Plugin API 建立或更新可編輯圖層；資料不離開使用者電腦。
- Google Sheets 發佈以桌面 OAuth 2.0 + PKCE 經 loopback callback 連結帳戶，只要求 `spreadsheets` scope。refresh token 在 Windows 使用 DPAPI 綁定目前使用者加密，OAuth 用戶端與發佈對照則保存在應用程式資料目錄，不進入專案備份。

## 資料邊界

- SQLite 保存專案、章節、節點、連線、正文、腳本、變數、素材、引用與附件中繼資料。
- 圖片原檔、網頁版及縮圖保存於專案目錄，資料庫只保存相對路徑。
- 圖片標註以素材層級的 normalized JSON overlay 保存；箭頭、矩形、編號、文字與模糊區域不會寫回原始圖片，同一素材的所有引用共用標註。
- 一般附件保存於 `attachments/`；下載端點會驗證解析後路徑仍在專案目錄內。
- 節點位置於 drag end 保存；文字欄位以 debounce PATCH 保存。
- 路線圖節點與連線都由 Zustand 保存選取狀態；連線標籤與條件欄位以 debounce PATCH 保存，Delete 操作經確認後同步刪除。
- 路線圖顯示密度保存在瀏覽器本機設定，篩選只影響視圖、不修改專案資料；角色條件採節點登場人物的精確名稱，可達範圍則由前端依連線方向做圖遍歷，被隱藏節點之間的連線也同步隱藏。
- 節點以 `location_id` 與 `node_characters` 保存穩定地點／角色關聯；原有 `location`、`characters` 名稱欄同步保留，供舊專案、搜尋與既有匯出格式相容。專案圖資料一次批次載入所有關聯與反查結果，不逐節點查詢。
- 節點複製由單一 transaction 建立新節點，並複製正文、ScriptBlock、VariableEffect 與 AssetUsage；附件不自動複製，避免兩個節點共享同一可刪除檔案。
- 全專案搜尋由後端統一掃描結構化欄位、正文純文字快取、開發腳本與素材引用，前端只負責 debounce、分組呈現與定位。
- 專案版本中心由後端將 `node_revisions` 與節點、章節關聯後分頁查詢；關鍵字、版本原因、章節與節點條件都在 SQL 層套用，前端只載入目前頁面並按需讀取選中版本的完整快照。
- 所有項目使用穩定字串 ID，顯示名稱更動不影響關聯。
- 後端一次只持有一個 active project context；切換時會釋放舊 SQLite engine、重建相對路徑並持久記錄上次開啟位置。外部 `.storyproject` 必須通過副檔名、manifest、SQLite 與 project ID 驗證後才會登錄。
- 每次開啟專案先執行 Alembic migration。舊版但結構完整的資料庫會原地標記基準 revision；缺表的異常資料庫會停止開啟，不以自動建表掩蓋損壞。
- 自訂模板只保存章節、節點識別碼與類型、畫布位置、路線條件、變數及節點旗標效果。套用時會重新映射所有章節、節點、連線、變數與效果 ID，避免新舊專案產生跨專案身分碰撞；正文、腳本、角色地點、素材與附件不進入模板邊界。
- 自訂模板 JSON 目前為 format version 2。未標版本的舊模板會逐版原子升級並補上旗標效果陣列；高於應用支援版本的模板只提供檢視與刪除，不允許建立專案。

## 匯入與自動排版

- `backend/app/story_import.py` 是不碰資料庫的純解析器：從 Markdown（含 Notion 匯出）找出 ` ```mermaid ` 區塊，或直接讀取 `flowchart`／`graph` 原始碼；沒有流程圖時改讀章節大綱（`##` 章、`###` 節、粗體欄位、「（戰鬥）」標記）。兩種格式都轉成同一種「章節 → 節點 → 連線」匯入計畫，節點可附帶登場角色名稱、時間與地點。
- `POST /api/projects/{id}/imports/preview` 依格式（auto／mermaid／outline）解析，並比對專案中缺少的角色與地點卡；`POST /api/projects/{id}/imports` 寫入計畫，可選擇建立缺少的角色卡、以章節首尾連線串接各章。舊的 `/imports/mermaid` 端點保留為固定 Mermaid 格式的別名。
- `POST /api/projects/{id}/imports/mermaid/preview` 只回傳計畫；前端讓使用者勾選流程圖、改章名與節點類型，再以 ELK 計算座標，`POST /api/projects/{id}/imports/mermaid` 重新驗證整份計畫後，在單一 transaction 中建立新章節、節點（含首個版本快照）與連線。寫入前先建立 `pre_import` 專案備份。
- 可讀編號沿用既有前綴（SC、CH、IF…），接續專案中各前綴的最大號碼，避免與既有節點重複。
- 連線新增 `reference`（關聯／待確認）類型，對應 Mermaid 虛線；流程檢查略過此類連線，HTML 匯出以淺灰虛線呈現。
- 自動排版在前端執行：`frontend/src/autoLayout.ts` 以 elkjs 的 layered 演算法排列節點，依章節分組後依序堆疊；節點尺寸優先使用 React Flow 實際量測值。elkjs 打包在獨立的 `layout` chunk，只有第一次排版或匯入時才下載。
- `PUT /api/projects/{id}/node-positions` 在單一 transaction 中批次更新座標，確認所有節點都屬於該專案；座標變更不產生節點版本，與拖曳節點一致。

## AI 代理連線（MCP）

- `backend/app/mcp_server.py` 以不依賴第三方套件的方式實作 MCP 的 JSON-RPC（initialize、tools、prompts、resources），由 `main.py` 以 Streamable HTTP 掛在 `/mcp`：每個請求直接回 JSON，不開 SSE 串流，也不保存 session。
- `/mcp` 只接受 Host 為 127.0.0.1／localhost、且沒有 Origin 或 Origin 為本機的請求，防止 DNS rebinding 與網頁跨站呼叫。權限（off／read／write）存在資料目錄的 `.storyplanner-mcp-settings.json`。
- 寫入工具不提供逐一建立節點：代理送出整份 plan，`preview_import` 驗證並快取（一小時、最多 20 份），`commit_import` 交給與畫面匯入相同的 `commit_story_import`（自動備份、單一 transaction、只新增章節）。匯入計畫支援連線條件、變數宣告、節點旗標效果與跨章連線；沒有座標時由 `story_layout.py` 做簡易分層排版。
- 寫入後記錄 agent event；前端 `AgentChangeWatcher` 每 2.5 秒輪詢，偵測到新事件就先儲存未送出的編輯、重新載入並聚焦新節點，通知中的「復原」會還原該次的 `pre_import` 備份。
- 修改既有路線圖由 `backend/app/agent_edits.py` 規劃：在 `graph_data` 的副本上依序套用 changes、解析 readable_id 與新節點 key、為新節點找不重疊的位置，並比較套用前後的流程問題。`apply_agent_changes` 先比對預覽時的路線圖指紋，不同就拒絕，再建立 `pre_agent` 備份並在單一 transaction 中重播操作；被修改的節點前後各記一個版本。
- 前端收到代理事件時呼叫 `flushPendingEdits`：只送出尚未儲存的正文草稿、最後一筆 debounce 中的節點／連線與旗標，而不是像 `forceSave` 重送全部節點，避免用舊畫面覆蓋代理的修改。
- 路線驗證工具（`simulate_route`、`explore_routes`）透過 `playthrough_runner.mjs` 呼叫同一份試玩引擎：後端把 `graph_data` 與任務以 JSON 傳給 Node.js 子程序。Node.js 優先使用 Playwright 隨附的執行檔（安裝包本來就為 PDF 匯出而包含），其次是 `ARCADVTOOLS_NODE` 或系統 Node。`explore_routes` 以「節點 + 旗標值」為狀態做廣度優先搜尋，記錄每條連線是否曾經可選。
- `backend/mcp_stdio.py` 是只用標準函式庫的 stdio 轉接器，封裝為主控台程式 `ArcADVtools-mcp.exe`，把每行 JSON-RPC 轉送到執行中的 `/mcp`；敘事工坊未開啟時仍完成 initialize，工具呼叫則回報需要先開啟程式。

## 試玩模式

- `backend/app/playthrough_engine.mjs` 是不依賴任何套件的試玩引擎：建立流程模型（排除 `reference` 連線與設計備註）、決定起點、列出選項、計算條件、套用旗標效果與上一步。所有 session 都是不可變物件，上一步只是回到前一個物件。
- 桌面版透過 `frontend/src/playthrough.ts` 直接 import 這個檔案（Vite `server.fs.allow` 允許讀取上一層），型別由同目錄的 `playthrough_engine.d.mts` 提供。
- 離線 HTML 匯出時，`playthrough_engine_script()` 把每個 `export function` 轉成 `ArcPlaythrough` 物件的成員後內嵌，因此兩邊的規則只有一份實作；PyInstaller spec 會把引擎檔一起打包。
- 條件語法支援變數、數字、字串、true／false、`== != > < >= <=`、`and／or／not`（或 `&& || !`）與括號；無法解析或引用未定義變數時視為「無法判斷」，選項仍可選但會標示原因。
- 試玩只改變畫面狀態（節點樣式、鏡頭、面板），不寫入任何專案資料。

## 匯出

- HTML：單一 `index.html` 內嵌 CSS、JS 與 JSON，能直接以 `file://` 開啟；節點封面的圖片標註會在閱讀頁疊加呈現。
- XLSX：由與 Google Sheets 發佈共用的資料模型產生七張工作表，第七張為隱藏 UUID 對照資料。
- PDF：與離線網頁共用 `export_payload` 與 Tiptap HTML 轉換，再由 Playwright 驅動本機 Edge／Chrome 輸出含封面、路線總覽、圖片標註及逐節點內容的 A4 文件。
- STORYZIP：以 SQLite backup API 取得一致資料庫快照，再與 manifest、素材及附件封裝；還原前檢查必要檔案與 zip-slip 路徑。
- FIGMA：保存版本化 JSON 快照，包含節點座標、封面、圖片標註、摘要、章節、連線、變數與旗標效果；接收器以專案 ID／revision 標記根 Frame，同一專案再次匯入時替換舊 Frame。
- GOOGLE SHEETS：以 `values.batchClear` 只清除七張受管表的固定欄範圍，再用 `values.batchUpdate` 的 RAW 模式寫入。缺少的受管表會建立，但不刪除任何既有表；`99_人工備註` 只在首次建立時寫入說明，之後不讀取、不清除、不覆寫。

## 下一階段

可遊玩的劇情預覽、素材資料區深化、靜態版獨立 build target 與 Windows 程式碼簽章。
