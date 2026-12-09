# AI 代理連線（MCP）

敘事工坊內建 [Model Context Protocol](https://modelcontextprotocol.io/) 伺服器。Grok Build、Codex、Claude、WorkBuddy、Cursor 等支援 MCP 的 AI 代理連上後，可以讀取路線圖，或把你丟給它的大綱整理成新的章節匯入。

## 開啟

1. 開啟敘事工坊。
2. 左側「設定 → AI 代理連線（MCP）」選擇權限：
   - **關閉**（預設）：代理看不到任何工具。
   - **只能查詢**：讀取專案、路線圖、節點、搜尋、流程檢查，以及預覽匯入。
   - **可以修改**：另外可以寫入匯入結果。
3. 設定面板會依你的電腦產生連線設定，按「複製」貼到代理工具即可。

連線只接受本機（127.0.0.1／localhost），會拒絕其他網站從瀏覽器發出的請求。

## 連線方式

| 方式 | 位址 | 適用 |
| --- | --- | --- |
| 網址（Streamable HTTP） | `http://127.0.0.1:47653/mcp`（安裝版） | Grok Build、Codex、Claude Code、Cursor 與多數新工具 |
| 指令啟動（stdio） | `ArcADVtools-mcp.exe`（與 `ArcADVtools.exe` 同資料夾） | Claude Desktop 等只能啟動本機指令的工具 |

開發模式（`npm run dev`）的網址是 `http://127.0.0.1:8000/mcp`，指令是 `python -m backend.mcp_stdio`（工作目錄為專案根目錄，環境變數 `ARCADVTOOLS_MCP_URL=http://127.0.0.1:8000/mcp`）。設定面板會直接顯示正確的值。

指令啟動版只是轉接器：它把訊息轉給正在執行的敘事工坊，所以敘事工坊需要先開著；沒開時代理會看到「無法連線到敘事工坊」的提示。

### 常見工具設定範例

Grok Build（xAI 的程式代理，原生支援 MCP）：

```bash
grok mcp add --transport http arcadvtools http://127.0.0.1:47653/mcp
```

或加到 `~/.grok/config.toml`：

```toml
[mcp_servers.arcadvtools]
url = 'http://127.0.0.1:47653/mcp'
```

加好後執行 `grok mcp list`（或在 Grok Build 中輸入 `/mcps`）確認已連線，再對它說「把這份大綱拉成流程圖，用 explore_routes 檢查後回報」。

Codex（`~/.codex/config.toml`）：

```toml
[mcp_servers.arcadvtools]
url = 'http://127.0.0.1:47653/mcp'
```

Claude Code：

```bash
claude mcp add --transport http arcadvtools http://127.0.0.1:47653/mcp
```

Claude Desktop、WorkBuddy 等使用 `mcpServers` JSON 的工具（路徑請換成你的安裝位置，設定面板會自動填好）：

```json
{
  "mcpServers": {
    "arcadvtools": { "command": "C:\\Users\\你\\AppData\\Local\\Programs\\ArcADVtools\\ArcADVtools-mcp.exe", "args": [] }
  }
}
```

可以用網址的 `mcpServers` 工具（例如 Cursor）：

```json
{ "mcpServers": { "arcadvtools": { "url": "http://127.0.0.1:47653/mcp" } } }
```

各家工具的設定檔位置與欄位名稱可能不同；只要支援「Streamable HTTP 網址」或「本機指令（stdio）」其中一種即可連線。

## 代理可以用的工具

| 工具 | 權限 | 用途 |
| --- | --- | --- |
| `get_project_overview` | 查詢 | 章節、角色、地點、變數與寫法規則 |
| `get_route` | 查詢 | 路線圖節點與連線（可指定章節） |
| `get_node` | 查詢 | 單一節點的完整內容（摘要、正文、腳本、旗標、前後連線） |
| `search` | 查詢 | 全專案搜尋 |
| `validate_flow` | 查詢 | 流程檢查 |
| `preview_import` | 查詢 | 預覽匯入（結構化 plan，或章節大綱／Mermaid 文字），回傳 `preview_id` 與問題清單 |
| `commit_import` | 修改 | 寫入預覽結果 |
| `preview_changes` | 查詢 | 預覽對既有路線圖的一批修改（新增／修改／刪除節點與連線、旗標、變數），回傳變更清單與會新增或解決的流程問題 |
| `apply_changes` | 修改 | 套用 `preview_changes` 的結果 |
| `simulate_route` | 查詢 | 用試玩引擎走一條指定路線，回傳每一步、旗標變化與停下的原因 |
| `explore_routes` | 查詢 | 自動走遍所有分支與旗標組合，回報到得了／到不了的結局、死路、從未走到的節點、永遠選不到的選項、無法判斷的條件，以及到指定節點的最短路線 |

另外提供資源 `arcadvtools://guide`（寫法說明）與提示範本 `build_route_from_outline`（從大綱建立路線圖）。

### plan 格式

```json
{
  "chapters": [
    {
      "title": "第 1 章：怪事",
      "nodes": [
        { "key": "c1_open", "title": "委託上門", "type": "scene", "summary": "……", "characters": ["主角", "皇甫玲"], "time": "深夜" },
        { "key": "c1_ask", "title": "要不要接下委託？", "type": "choice" },
        { "key": "c1_yes", "title": "接下委託", "effects": [{ "variable": "accepted", "value": true, "timing": "enter" }] },
        { "key": "c1_no", "title": "婉拒" },
        { "key": "c1_gate", "title": "接過委託？", "type": "condition", "condition": "accepted == true" }
      ],
      "edges": [
        { "from": "c1_open", "to": "c1_ask" },
        { "from": "c1_ask", "to": "c1_yes", "label": "接下" },
        { "from": "c1_ask", "to": "c1_no", "label": "婉拒" },
        { "from": "c1_yes", "to": "c1_gate" },
        { "from": "c1_no", "to": "c1_gate" },
        { "from": "c1_gate", "to": "c2_start", "label": "是" }
      ]
    }
  ],
  "variables": [{ "name": "accepted", "type": "boolean" }],
  "connect_chapters": false
}
```

- `key` 在整份 plan 內唯一，連線可以跨章。
- `type`：scene、choice、condition、battle、minigame、cutscene、junction、ending、note。
- 連線 `type`：normal、condition、choice、reference（虛線關聯，不算流程）；有 `condition` 時預設為 condition。
- `effects`：`operation` 為 set／toggle／add／subtract，`timing` 為 enter 或 exit（預設）。使用的變數必須已存在或在 `variables` 宣告。
- 沒有提供座標，敘事工坊會自動分層排版並放在既有路線圖下方；之後也可以在畫布按「自動排版」。

### 修改既有路線圖（changes）

`preview_changes` 接受依序套用的 `changes` 陣列，後面的項目可以引用前面 `add_node` 的 `key`：

| op | 欄位 |
| --- | --- |
| `add_node` | `key`、`title`、`type`、`summary`、`characters`、`location`、`time`、`condition`、`notes`、`chapter`、`after`（放在哪個節點旁） |
| `update_node` | `node`，加上要改的欄位：`title`、`type`、`summary`、`purpose`、`status`、`characters`、`location`、`time`、`condition`、`notes`、`chapter` |
| `delete_node` | `node`（連同相連的連線、正文與腳本；有附件的節點必須由使用者手動刪除） |
| `add_edge` | `from`、`to`、`label`、`type`、`condition` |
| `update_edge` | `from`、`to`、`match_label`（多條時用原標籤指定），以及 `new_to`、`label`、`type`、`condition` |
| `delete_edge` | `from`、`to`、`match_label` |
| `set_effects` | `node`、`effects`（取代該節點全部旗標效果，空陣列為清除） |
| `add_variable` | `name`、`type`、`initial`、`description` |

例：把 SC010 後面改成兩個選項

```json
{ "changes": [
  { "op": "add_node", "key": "ask", "type": "choice", "title": "要不要追上去？", "after": "SC010" },
  { "op": "delete_edge", "from": "SC010", "to": "SC011" },
  { "op": "add_edge", "from": "SC010", "to": "ask" },
  { "op": "add_edge", "from": "ask", "to": "SC011", "label": "追" },
  { "op": "add_node", "key": "stay", "title": "留在原地" },
  { "op": "add_edge", "from": "ask", "to": "stay", "label": "不追" }
] }
```

新節點會自動放在 `after` 或第一條連進來的節點右側，並避開既有節點。

### 驗證路線

`simulate_route` 與 `explore_routes` 使用與畫面試玩模式完全相同的引擎（`backend/app/playthrough_engine.mjs`），由敘事工坊內附的 Node.js（Playwright 隨附）執行，不需要另外安裝。

- `simulate_route {choices: ["CH001", "否"]}`：從起點出發，只有一個出口的節點自動往下走，遇到岔路依序套用 choices（選項標籤、目標節點編號或第幾個選項）。條件不成立時停下並說明原因與當下旗標值。
- `explore_routes {goal?: "ED02"}`：廣度優先走遍所有「節點 × 旗標狀態」（預設上限 5000 種），適合在匯入或修改後讓代理自己檢查。例如範例專案會回報「SC002 → IF002 永遠選不到」，因為 `investigated_inn` 要到離開 SC011 才設定。

建議的代理流程：匯入或修改 → `validate_flow` → `explore_routes` → 用 `preview_changes` 提出修正 → 再驗證一次。

## 安全與復原

- `commit_import` 只會新增章節；修改既有內容只能透過 `preview_changes`／`apply_changes`。
- 每次寫入前自動建立備份（匯入為「匯入前保護」、修改為「AI 修改前保護」），整批寫入在同一個資料庫交易中完成。
- 被修改的節點會先保存一份「AI 代理修改前」版本，修改後再記錄「由 AI 代理修改」，可在版本紀錄中比對或還原。
- 預覽後若專案被人修改過，`apply_changes` 會拒絕並要求重新預覽，不會覆蓋使用者剛做的變更。
- 代理寫入時，畫面只會先送出你尚未儲存的那一筆編輯，不會用舊畫面覆蓋代理的修改。
- 寫入後，開著的敘事工坊會立即重新載入、移到新節點，並顯示「AI 代理新增了……」通知，按「復原」即可還原到匯入前。
- 資料庫處於安全復原模式時，所有工具都會停用。
