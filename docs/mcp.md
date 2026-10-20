# AI 代理連線（MCP）

敘事工坊內建 [Model Context Protocol](https://modelcontextprotocol.io/) 伺服器。Codex、Claude、WorkBuddy、Cursor 等支援 MCP 的 AI 代理連上後，可以讀取路線圖，或把你丟給它的大綱整理成新的章節匯入。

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
| 網址（Streamable HTTP） | `http://127.0.0.1:47653/mcp`（安裝版） | Codex、Claude Code、Cursor 與多數新工具 |
| 指令啟動（stdio） | `ArcADVtools-mcp.exe`（與 `ArcADVtools.exe` 同資料夾） | Claude Desktop 等只能啟動本機指令的工具 |

開發模式（`npm run dev`）的網址是 `http://127.0.0.1:8000/mcp`，指令是 `python -m backend.mcp_stdio`（工作目錄為專案根目錄，環境變數 `ARCNOTE_MCP_URL=http://127.0.0.1:8000/mcp`）。設定面板會直接顯示正確的值。

指令啟動版只是轉接器：它把訊息轉給正在執行的敘事工坊，所以敘事工坊需要先開著；沒開時代理會看到「無法連線到敘事工坊」的提示。

### 常見工具設定範例

Codex（`~/.codex/config.toml`）：

```toml
[mcp_servers.arcnote]
url = 'http://127.0.0.1:47653/mcp'
```

Claude Code：

```bash
claude mcp add --transport http arcnote http://127.0.0.1:47653/mcp
```

Claude Desktop、WorkBuddy 等使用 `mcpServers` JSON 的工具（路徑請換成你的安裝位置，設定面板會自動填好）：

```json
{
  "mcpServers": {
    "arcnote": { "command": "C:\\Users\\你\\AppData\\Local\\Programs\\ArcADVtools\\ArcADVtools-mcp.exe", "args": [] }
  }
}
```

可以用網址的 `mcpServers` 工具（例如 Cursor）：

```json
{ "mcpServers": { "arcnote": { "url": "http://127.0.0.1:47653/mcp" } } }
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

另外提供資源 `arcnote://guide`（寫法說明）與提示範本 `build_route_from_outline`（從大綱建立路線圖）。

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

## 安全與復原

- 寫入只會新增章節，不會修改或刪除既有內容。
- 每次寫入前自動建立「匯入前保護」備份，整批寫入在同一個資料庫交易中完成。
- 寫入後，開著的敘事工坊會立即重新載入、移到新節點，並顯示「AI 代理新增了……」通知，按「復原」即可還原到匯入前。
- 資料庫處於安全復原模式時，所有工具都會停用。
