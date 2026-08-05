# 決策與假設

1. 參考圖是已接受的主要視覺規格；不重新設計資訊架構，只將其轉成可操作的 Web App。
2. 程式啟動時讀取 `.storyplanner-active.json` 開啟上次使用的 `.storyproject`；若記錄失效則安全退回「幽町奇譚」示範專案。
3. 正文使用 Tiptap JSON；開發腳本仍為可查詢的結構化 `ScriptBlock`，不承諾雙向無損轉換。
4. PDF 使用 Playwright 驅動 Windows 既有的 Edge 或 Chrome，並在系統瀏覽器不可用時才嘗試 Playwright 自帶 Chromium；兼顧規格要求與安裝包體積。
5. Google Sheets 採明確的單向發佈，不實作看似方便但無法可靠處理衝突的雙向同步；多人協作仍留待後續。
6. 三張示範場景圖由影像生成工具建立並放入專案；正式使用時可從素材區替換。
7. `.storyzip` 還原一律輸出到 `restored-projects/` 新位置，不在執行中的 API 內直接覆蓋目前 SQLite。這避免資料庫連線尚未釋放時造成損毀；後續由專案選擇器開啟還原版本。
8. 離線 HTML 將一般附件轉成 data URL，確保單檔交付可下載；大型附件會增加 HTML 體積，未來的多檔輸出 profile 可改用相對檔案。
9. 第一版多專案模式採單一 active project context，切換時釋放舊資料庫連線。這符合本機單人桌面工具範圍；多人同時開啟多專案時再改為 request-scoped context。
10. Windows 啟動器記錄自己建立的 API/Web PID，停止器只處理該記錄中的程序，避免以名稱批次關閉其他 Python 或 Node 工作。
11. 自訂模板定位為可重複使用的「故事骨架」，不是專案複製或備份。它只保存結構、路線、條件、位置與變數；內容和素材一律排除，套用時所有關聯 ID 重新產生。需要完整副本時應使用 `.storyzip` 備份還原。
12. schema version 1 的既有資料庫採「完整表集合驗證後 stamp」接管，不重建資料表。後續版本一律跑 Alembic upgrade；若舊庫缺表則停止並要求從備份還原，避免自動補表掩蓋資料毀損。
13. 自訂模板使用獨立的整數 `format_version`，不與 SQLite schema revision 綁定。無版本的舊 JSON 可無損升級；未來版本採 fail-closed，不猜測欄位語意或降級寫回。
14. 外部專案採「原地開啟」而非匯入複製；`.storyplanner-projects.json` 只保存 ID 與路徑。搬移後重新選擇資料夾會更新同一 ID 的失效登錄，若舊位置仍存在則拒絕同 ID 的第二份副本，避免 active context 指向不確定資料。
15. 安裝版以 PyInstaller onedir 封裝 Python/FastAPI 與 production 前端，再由 Inno Setup 安裝到使用者層級目錄，不要求管理員權限。程式資料與安裝檔分離存於 `%LOCALAPPDATA%\ArcADVtools`，更新或解除安裝不主動刪除專案。
16. 安裝版使用固定 localhost 連接埠 47653，並以 pywebview 的 Windows EdgeChromium／WebView2 外殼顯示獨立桌面視窗。視窗使用持久化本機儲存、允許標準縮放與調整大小；關閉主視窗時同步結束由該程序啟動的 localhost 服務。
17. 專案版本中心沿用節點快照，不建立第二套版本資料。跨節點列表只回傳摘要與計數，完整快照在選取後才讀取；開啟比較時回到既有節點版本頁，確保比較與還原規則只有一個實作來源。
18. 角色與可達路線篩選都是前端的視圖運算，不寫回 SQLite。路線起點以完整專案連線圖計算前置、後續或無向關聯，再與章節、類型、狀態、角色及封面條件取交集；因此聚焦大型路線不會改動或遺失節點資料。
19. 圖片標註綁定素材而非單一節點引用，座標與尺寸以 0–1 比例保存為版本化 JSON overlay。這讓替換同一素材時仍能保留標註，也確保原圖、網頁版與縮圖完全不被覆寫；HTML、PDF 與 Figma 快照都讀取同一份圖層資料。
20. Google Sheets 只要求試算表 scope，不要求 Drive 存取。七張固定表與欄位屬於 ArcNote 管理範圍；`99_人工備註`、其他自建表與額外欄位屬於使用者範圍。只有整次遠端寫入成功後才原子更新專案內的發佈對照，失敗時本機專案不受影響。
