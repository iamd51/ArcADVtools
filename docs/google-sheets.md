# Google Sheets 發佈設定

ArcADVtools v0.1.7 支援把目前專案單向發佈到 Google Sheets。本機 `.storyproject` 是唯一主資料；試算表用於檢視、交付與人工註記，不會反向寫回專案。

## 第一次設定

1. 在 Google Cloud Console 建立或選擇專案，啟用 **Google Sheets API**。
2. 設定 OAuth 同意畫面。若應用仍是測試狀態，將實際使用的 Google 帳戶加入測試使用者。
3. 建立 OAuth 用戶端，應用程式類型選擇 **電腦版應用程式**，下載 JSON。
4. 在 ArcADVtools 頂部按「Google Sheets」，匯入 JSON，再按「連結 Google 帳戶」。
5. 瀏覽器授權完成後回到 ArcADVtools，選擇建立新試算表，或貼上有編輯權限的既有試算表網址。

開發模式的 callback 由 Vite `/api` 代理回本機後端；安裝版則使用 `http://127.0.0.1:47653/api/google-sheets/oauth/callback`。Google 的桌面應用 OAuth 會接受 loopback redirect，不需在用戶端設定額外登錄固定連接埠。

## 資料與安全邊界

- OAuth 僅要求 OpenID 電子郵件識別與 `https://www.googleapis.com/auth/spreadsheets`，不要求 Google Drive 權限。
- refresh token 在 Windows 使用 DPAPI 加密，只能由同一台電腦的同一使用者解開；OAuth JSON 與 token 不會放入 `.storyproject` 或 `.storyzip`。
- ArcADVtools 以 RAW 模式寫入值，避免劇情文字中以 `=`、`+`、`-` 或 `@` 開頭的內容被當成公式執行。
- ArcADVtools 只清除並更新 `01_劇情大綱` 至 `07_ArcADVtools資料` 的管理欄位；既有試算表的其他工作表不會刪除。
- `07_ArcADVtools資料` 是隱藏的 UUID 對照表，讓顯示名稱改動後仍可辨識穩定實體。
- `99_人工備註` 只在建立時加入說明，後續發佈永遠不清除或覆寫。團隊自訂註記應放在這張表。
- 發佈成功後，試算表 ID、網址、revision 與時間才會寫入專案的 `publish/google-sheets.json`；遠端失敗不會改動本機主資料。

## 疑難排解

- 「Sheets API 尚未啟用」：確認目前 OAuth 用戶端所屬的 Google Cloud 專案已啟用 Google Sheets API。
- 「沒有編輯權限」：以已連結帳戶開啟目標試算表，確認可手動編輯。
- 「授權已失效」：在發布視窗中斷連結，再重新授權。
- Google 顯示應用未驗證：私人／測試用途可在 OAuth 同意畫面加入測試使用者；公開散布前需依 Google 規定完成應用驗證。
