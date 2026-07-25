# 敘事工坊接收器

這個 Figma／FigJam 外掛會從本機執行中的敘事工坊讀取最近一次 Figma 發佈，建立可編輯的節點卡片、封面、章節資訊與路線連線。

## 第一次安裝

1. 使用 Figma 桌面版開啟任一 Figma Design 或 FigJam 檔案。
2. 選擇「Plugins → Development → Import plugin from manifest…」。
3. 選擇本資料夾的 `manifest.json`。
4. 回到敘事工坊按頂部的「Figma」，再到 Figma 執行「敘事工坊接收器」。

同一專案再次接收時，外掛會以專案 ID 找到並替換舊路線圖。敘事工坊必須保持執行，因為快照只透過 `127.0.0.1` 傳輸，不會上傳到第三方伺服器。

## 開發建置

```powershell
npm install
npm run check
npm run build
```

`manifest.json` 內的 ID 可用於本機開發。若要發布到 Figma Community，請先在 Figma 建立正式外掛並換成 Figma 指派的 ID。
