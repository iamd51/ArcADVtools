# 資料庫 Schema 摘要

目前 schema version：`5`；Alembic revision：`0005_node_resource_links`。

| 資料表 | 用途 |
| --- | --- |
| `projects` | 專案基本資料與設定 |
| `chapters` | 章節、順序與狀態 |
| `story_nodes` | 劇情、選項、條件與結局節點；`location_id` 關聯地點，名稱欄保留供舊版與匯出相容 |
| `story_edges` | 節點連線、標籤與條件 |
| `node_documents` | Tiptap JSON 與可搜尋純文字 |
| `script_blocks` | 結構化開發腳本行 |
| `variables` | 專案變數與旗標 |
| `variable_effects` | 節點進入／完成時依序套用的變數操作與值 |
| `node_revisions` | 節點屬性、正文、腳本與變數效果的版本快照 |
| `characters`／`locations` | 專案角色與地點資料卡 |
| `node_characters` | 節點與角色的多對多穩定 ID 關聯及顯示順序 |
| `assets` | 圖片素材及相對路徑、尺寸、hash，以及不改寫原圖的 JSON 標註圖層 |
| `asset_usages` | 素材引用實體與用途，可反查與整體替換 |
| `attachments` | 節點一般附件的名稱、相對路徑、大小與 hash |

新專案由 Alembic migration 建立資料表。既有 schema version 1 至 4 專案第一次開啟時會原地升級並補上缺少的資料表或欄位；角色與地點名稱能精確對應資料卡時會自動建立穩定關聯，無法對應的舊文字仍會保留。未標記 revision 的舊專案會先核對必要資料表，再依現有 schema 安全標記並升級。若缺少必要資料表則拒絕開啟，避免把損壞的資料庫誤判為可升級版本。

開發新 migration：

```powershell
python -m alembic -c backend/alembic.ini revision --autogenerate -m "change description"
python -m alembic -c backend/alembic.ini upgrade head
```
