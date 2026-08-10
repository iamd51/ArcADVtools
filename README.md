# 敘事工坊 Story Planner

[![CI](https://github.com/iamd51/ArcNote/actions/workflows/ci.yml/badge.svg)](https://github.com/iamd51/ArcNote/actions/workflows/ci.yml)

Local-first 的遊戲劇情路線圖、正文與開發腳本編輯器。它把章節、分支、正文、腳本、角色、地點、變數與素材放在同一份可搬移的專案資料中，讓編劇、企劃與開發組可以使用同一個資料來源協作。

第一版以 React + TypeScript、React Flow、FastAPI 與 SQLite 實作，內含「幽町奇譚」恐怖探索示範專案。應用程式預設只在本機執行，不需要登入或雲端服務即可工作。

## 功能總覽

- 可視化劇情路線圖：拖曳、縮放、框選、聚焦、鎖定、連線、複製與刪除，並可依角色或指定節點的前後可達範圍聚焦
- 九種節點：普通劇情、玩家選項、條件判定、戰鬥／關卡、小遊戲／互動、過場演出、流程匯合、結局、設計備註
- 節點編輯：摘要、段落目的、地點、時間、角色、開發備註、封面與附件
- 非破壞式圖片標註：在素材原圖上疊加箭頭、矩形、編號、文字與模糊區域，並隨離線 HTML、PDF 與 Figma 快照交付
- 正文與開發腳本：Tiptap 圖文編輯器、表格、腳本行、角色／表情、背景、音效與演出備註
- 流程與變數：進入／完成節點時設定、增加、減少或切換旗標，並在流程檢查與匯出中保留
- 版本管理：自動與手動快照、跨節點搜尋／篩選、欄位／正文／腳本差異比較，以及還原前保護版本
- 專案管理：多個 `.storyproject`、章節、角色、地點、變數、素材庫、自訂模板與 `.storyzip` 備份
- 分享與交付：含互動式路線圖的離線 HTML、XLSX、PDF、Google Sheets 單向發佈，以及透過 Figma 接收器建立可編輯的路線圖圖層
- 流程檢查：孤立節點、死路、失效跳轉、不可達結局、循環、未定義變數與未知節點類型
- 無障礙閱讀：全介面可切換標準、舒適、大字與特大四種字體大小，設定會在重新啟動後保留

## 啟動

Windows 可直接雙擊 [啟動敘事工坊.bat](啟動敘事工坊.bat)。程式會以可最小化、最大化、調整大小與縮放內容的桌面視窗開啟；關閉視窗即可結束，需要強制關閉時也可雙擊 [停止敘事工坊.bat](停止敘事工坊.bat)。第一次啟動會自動補齊必要套件。

若啟動失敗，命令視窗會保留錯誤訊息；詳細原因會寫入根目錄的 `launcher-error.log`，API 與網頁服務的輸出則分別位於 `api-error.log`、`web-error.log`。

`0.1.6` 正式候選安裝版位於 `packaging/installer/ArcADVtools-Setup-0.1.6.exe`。安裝後不需要另外安裝 Python 或 Node；啟動時會使用 Windows WebView2 顯示獨立桌面視窗，不會開啟瀏覽器分頁。安裝版資料保存在 `%LOCALAPPDATA%\ArcADVtools`，解除安裝不會刪除使用者專案。完整更新內容見 [v0.1.6 更新說明](docs/releases/v0.1.6.md)。

開發模式也可使用：

```powershell
python -m pip install -r backend/requirements.txt
npm install
npm --prefix frontend install
npm run dev
```

開啟 <http://127.0.0.1:5173>。API 文件位於 <http://127.0.0.1:8000/docs>。

### 開發環境需求

- Windows 10／11
- Python 3.11 或更新版本
- Node.js 20 或更新版本
- PowerShell 5.1 或 PowerShell 7

根目錄的 `npm run dev` 會同時啟動 API（8000）與前端（5173）。正式使用建議直接使用 Windows 安裝版，避免手動維護 Python 與 Node 依賴。

## 建立 Windows 安裝程式

```powershell
.\packaging\build_windows.ps1
.\packaging\test_portable.ps1
.\packaging\test_installer.ps1
```

建置腳本會使用隔離的 `.build-venv`，將 production 前端、FastAPI、SQLite、示範專案與系統匣程式封裝成單一安裝檔。第一次建置若尚未安裝 Inno Setup，可加上 `-InstallInnoSetup`。

## 已完成的核心閉環

- 章節樹與 `Ctrl+F` 全專案搜尋；可搜尋節點、正文、腳本、角色、地點、變數、素材與附件並直接定位
- 建立、列出與切換多個 `.storyproject`，可選擇任意儲存位置、開啟外部專案，並記住上次開啟位置
- 可攜式 Windows 執行檔、系統匣控制、每位使用者獨立資料目錄，以及 Inno Setup 安裝／解除安裝流程
- production 前端依 React、路線圖、正文編輯器、圖示與共用套件拆分快取；素材選擇器只在第一次開啟時下載
- 一鍵建立本機 Figma 發佈快照；搭配內附的「敘事工坊接收器」，可把封面、節點卡片與路線連線更新成 Figma Design／FigJam 可編輯圖層
- 一鍵建立或更新 Google 試算表；七張 ArcNote 管理資料表使用 RAW 單向寫入，隱藏 UUID 對照表保留穩定關聯，`99_人工備註` 與其他自建工作表不會被覆寫
- 空白、視覺小說、手遊活動劇情與恐怖探索四種內建模板
- 可將目前專案另存為自訂故事骨架，之後建立專案時套用或刪除；套用會產生全新 ID，且不帶入正文、腳本、角色地點、圖片、素材與附件
- 自訂模板帶有格式版本；舊版自動升級，較新且不相容的模板會明確停用但仍可刪除
- 可拖曳、縮放、框選、聚焦、鎖定、連線與新增節點的路線圖；支援普通劇情、玩家選項、條件判定、戰鬥／關卡、小遊戲／互動、過場演出、流程匯合、結局與設計備註九種節點，以及三種顯示密度與章節、類型、狀態、封面、登場角色篩選
- 路線聚焦可用目前節點或任意節點作為起點，只顯示後續、前置或前後所有可達節點；可與其他篩選條件疊加、聚焦結果並一鍵重設
- 可從畫布工具列或雙擊節點進入完整編輯頁面，在正文、腳本、流程、素材與屬性之間工作；返回時保留原本畫布縮放與位置
- 節點可用工具列或 `Ctrl+D` 複製，正文、開發腳本與素材引用會一併複製；一般附件維持節點獨立管理
- 連線可選取、編輯條件與刪除
- 九種節點以不同編號前綴與畫布卡片呈現：`SC`、`CH`、`IF`、`BT`、`MG`、`CS`、`JN`、`ED`、`NT`
- 節點屬性、設計欄位、正文與開發腳本編輯
- 節點「流程與變數」編輯：可依進入／完成時機設定布林、整數與文字旗標操作，支援排序、型別驗證、複製、流程檢查與各格式匯出
- debounce 自動儲存與 SQLite 永久保存；切換節點或離開完整頁面前會送出尚未完成的正文與腳本儲存，避免快速操作遺失內容
- 桌面程式記錄工作階段是否正常關閉；正文或腳本尚未送入資料庫時會保留本機復原草稿，下次開啟可選擇恢復、捨棄或稍後處理
- 啟動時會在 migration 前以唯讀模式檢查目前 `project.db`；若資料庫損壞，程式改以阻斷式安全復原畫面啟動，停止所有專案寫入並允許改開其他健康專案
- 內建專案安全備份中心：預設每 10 分鐘檢查變更、只在內容改動時建立新版本，可調整間隔與保留數量，並支援下載、刪除及原地復原
- 復原任何備份前會先驗證安全路徑、專案身分、SQLite 完整性與專案資料列；一般復原會建立「復原前保護」快照，損壞復原則把原始專案完整保留為 `.corrupt-日期-時間` 資料夾
- 每個節點保留最多 100 個內容版本，涵蓋節點屬性、正文、開發腳本與變數效果；可建立手動檢查點、比較差異並安全還原
- 專案版本中心可依關鍵字、版本類型、章節與節點搜尋所有版本，預覽內容後直接開啟指定節點與版本比較
- Alembic schema migration；既有專案安全接管版本，新專案從 migration 建庫
- 節點封面素材、素材引用與本機圖片匯入
- 素材與節點封面的非破壞式圖片標註；座標以圖片比例保存，替換素材仍保留標註，原圖不會被覆寫
- 一般附件上傳、下載、刪除，並內嵌到離線 HTML
- 素材庫引用位置反查與「替換所有引用」
- 一鍵建立 `.storyzip` 備份，以及安全還原到新位置
- 孤立節點、死路、不可達結局、循環與未定義變數檢查
- 離線 HTML（內含可縮放、拖曳與節點跳轉的 SVG 路線圖）、XLSX，以及由 Chromium 產生的 A4 PDF 匯出

架構、假設與階段性取捨請見 [docs/architecture.md](docs/architecture.md) 與 [docs/decisions.md](docs/decisions.md)。

## 備份與還原

從頂部「匯出」選單選擇「建立 .storyzip 備份」。還原時選擇備份檔，系統會驗證封包與路徑，並解壓到 `restored-projects/` 的新資料夾，不會覆寫目前專案。

## 發佈到 Figma

Figma 的 REST API 不提供任意畫布圖層寫入，因此敘事工坊採用官方 Plugin API 接收可編輯路線圖。第一次使用時，在 Figma 桌面版選擇「Plugins → Development → Import plugin from manifest…」，並選取 [figma-plugin/manifest.json](figma-plugin/manifest.json)。安裝版可從開始功能表的「敘事工坊 → Figma 接收器」直接開啟接收器資料夾。

之後在敘事工坊按頂部的「Figma」即可儲存並準備最新快照，再到 Figma 執行「敘事工坊接收器」。同一專案會更新既有路線圖，不會重複堆疊。資料只在本機 `127.0.0.1` 傳輸，不需要 Figma token。

## 發佈到 Google Sheets

第一次使用需在 Google Cloud 建立「電腦版應用程式」OAuth 用戶端：啟用 Google Sheets API、設定 OAuth 同意畫面、把實際使用帳戶加入測試使用者，再下載 JSON。從敘事工坊頂部按「Google Sheets」，匯入該 JSON 並完成 Google 授權；詳細設定與安全邊界見 [docs/google-sheets.md](docs/google-sheets.md)。

發佈時可以建立新試算表，或貼上既有 Google Sheets 網址更新。ArcNote 只管理 `01_劇情大綱` 至 `07_ArcNote資料` 的固定欄位，並使用 RAW 值避免文字被當成公式；`99_人工備註`、其他工作表，以及 ArcNote 欄位以外的內容都會保留。本機 `.storyproject` 永遠是主資料，不支援從 Sheets 反向同步。

## 驗證

```powershell
npm test
npx playwright install chromium
npm run test:e2e
npm run test:performance
```

目前包含 42 項後端與桌面測試，涵蓋資料讀取、九種節點類型、節點與連線 CRUD、節點旗標效果與型別驗證、節點完整複製、版本快照比較與還原、全專案搜尋、流程檢查、正文、附件、素材引用、非破壞式圖片標註、HTML/XLSX/PDF、Figma 發佈快照、Google OAuth 設定與安全單向試算表更新、`.storyzip` 備份還原、自動備份中心、異常關閉工作階段偵測、損壞資料庫唯讀安全模式與驗證式復原、跨版本資料庫 migration、內建與自訂模板、自訂位置建立、跨資料夾搬移後重新開啟、錯誤專案拒絕，以及大量素材查詢不會退化成 N+1 查詢。

另有 11 項 Playwright 瀏覽器測試，會在隔離的臨時專案中驗證全介面字體縮放、底部編輯區收合、完整節點頁快速切換仍會儲存正文、無法寫入資料庫的正文草稿可於重開後恢復、損壞資料庫會阻斷編輯並只允許還原已驗證備份、返回時保留畫布位置、900px 視窗下建立備份與更新設定、建立節點版本並比較／還原、從專案版本中心跨節點篩選後開啟指定版本、組合路線起點／方向／角色篩選、建立五種圖片標註後儲存／重開／匯出，以及 Google Sheets 目的地選擇、資料表預覽與人工備註保護提示。

`npm run test:performance` 會另外建立一次性的 200 節點、至少 195 條有效連線、500 素材／縮圖測試專案，量測圖資料與素材 API、首屏畫布、全文搜尋、素材庫載入及捲動到最後一張縮圖的時間。測試資料只建立在儲存庫根目錄下的 `.performance-data-*` 暫存資料夾，結束後會驗證路徑並自動清除。GitHub Actions 會在每次推送與 Pull Request 執行 API、production build、一般瀏覽器測試，通過後再於 Windows runner 建置並實際安裝／解除安裝測試安裝包。失敗時會保留 Playwright trace 與截圖；通過的安裝包可直接從該次 Actions 執行下載。

建立 `v*` 標籤並推送後，`Windows Release` workflow 會重新建置及驗證安裝包，然後建立附帶版本說明的 GitHub Release：

```powershell
git tag v0.1.6
git push origin v0.1.6
```

## 專案資料與安全性

每個專案是一個 `.storyproject` 資料夾，包含 `manifest.json`、SQLite 資料庫與相對路徑素材。資料庫主鍵使用 UUID，可讀節點編號則用於畫布、腳本與匯出。刪除節點時會同步移除相關連線、變數效果與素材引用。匯入外部 `.storyzip` 會解壓到新的資料夾；備份中心的版本復原則會先建立「復原前保護」快照、驗證資料庫完整性，再安全替換目前專案。

## 開發狀態與下一步

目前已完成第一版核心閉環、Windows 安裝包、Figma 與 Google Sheets 單向發佈、九種節點類型、進階路線聚焦、單節點與跨節點版本工具，以及非破壞式圖片標註。下一步是強化素材／角色／地點資料區、靜態版獨立 build target，以及 Windows 程式碼簽章。
