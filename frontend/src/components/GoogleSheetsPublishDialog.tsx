import { useEffect, useRef, useState } from 'react'
import { CheckCircle2, ExternalLink, FileJson2, FileSpreadsheet, LoaderCircle, LockKeyhole, RefreshCw, ShieldCheck, Unplug, Upload, X } from 'lucide-react'
import { disconnectGoogleSheets, fetchGoogleSheetsStatus, publishToGoogleSheets, startGoogleOAuth, uploadGoogleOAuthClient } from '../api'
import type { GoogleSheetsPublishResult, GoogleSheetsStatus } from '../types'
import { intlLocale, t } from '../i18n'

interface Props {
  projectId: string
  projectName: string
  onBeforePublish: () => Promise<void>
  onClose: () => void
}

function formatPublishedAt(value?: string) {
  if (!value) return t('尚未發佈')
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(intlLocale, { dateStyle: 'medium', timeStyle: 'short' })
}

export function GoogleSheetsPublishDialog({ projectId, projectName, onBeforePublish, onClose }: Props) {
  const [status, setStatus] = useState<GoogleSheetsStatus | null>(null)
  const [mode, setMode] = useState<'create_new' | 'update_existing'>('create_new')
  const [spreadsheetId, setSpreadsheetId] = useState('')
  const [busy, setBusy] = useState<'loading' | 'uploading' | 'connecting' | 'publishing' | 'disconnecting' | null>('loading')
  const [error, setError] = useState('')
  const [result, setResult] = useState<GoogleSheetsPublishResult | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  const loadStatus = async () => {
    setError('')
    try {
      const next = await fetchGoogleSheetsStatus(projectId)
      setStatus(next)
      if (next.spreadsheet?.spreadsheet_id) {
        setMode('update_existing')
        setSpreadsheetId(next.spreadsheet.spreadsheet_url || next.spreadsheet.spreadsheet_id)
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('無法讀取 Google Sheets 狀態。'))
    } finally {
      setBusy(null)
    }
  }

  useEffect(() => { void loadStatus() }, [projectId])

  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => { if (event.key === 'Escape' && busy !== 'publishing') onClose() }
    const receiveOAuth = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.data?.type !== 'arcadvtools-google-oauth') return
      if (event.data.ok) void loadStatus()
      else { setBusy(null); setError(event.data.message || t('Google 帳戶連結失敗。')) }
    }
    window.addEventListener('keydown', closeOnEscape)
    window.addEventListener('message', receiveOAuth)
    return () => { window.removeEventListener('keydown', closeOnEscape); window.removeEventListener('message', receiveOAuth) }
  }, [busy, onClose])

  const uploadClient = async (file?: File) => {
    if (!file) return
    setBusy('uploading')
    setError('')
    try {
      await uploadGoogleOAuthClient(file)
      await loadStatus()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('無法匯入 OAuth JSON。'))
      setBusy(null)
    } finally {
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  const connect = async () => {
    const popup = window.open('about:blank', 'arcadvtools-google-oauth', 'popup,width=560,height=720')
    setBusy('connecting')
    setError('')
    try {
      const url = await startGoogleOAuth()
      if (popup) popup.location.replace(url)
      else window.open(url, '_blank', 'noopener,noreferrer')
    } catch (reason) {
      popup?.close()
      setError(reason instanceof Error ? reason.message : t('無法開始 Google 授權。'))
      setBusy(null)
    }
  }

  const disconnect = async () => {
    if (!window.confirm(t('要中斷這台電腦上的 Google Sheets 連結嗎？已發佈的試算表不會被刪除。'))) return
    setBusy('disconnecting')
    setError('')
    try {
      await disconnectGoogleSheets()
      setResult(null)
      await loadStatus()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('無法中斷 Google 帳戶。'))
      setBusy(null)
    }
  }

  const publish = async () => {
    if (mode === 'update_existing' && !spreadsheetId.trim()) {
      setError(t('請貼上 Google Sheets 網址或 spreadsheet_id。'))
      return
    }
    setBusy('publishing')
    setError('')
    try {
      await onBeforePublish()
      const published = await publishToGoogleSheets(projectId, mode, spreadsheetId.trim())
      setResult(published)
      setStatus((current) => current ? { ...current, spreadsheet: published } : current)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('Google Sheets 發佈失敗。'))
    } finally {
      setBusy(null)
    }
  }

  const connected = Boolean(status?.connected)
  const loading = busy === 'loading'

  return <div className="project-modal-backdrop sheets-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && busy !== 'publishing') onClose() }}>
    <section className="project-modal sheets-publish-modal" role="dialog" aria-modal="true" aria-labelledby="sheets-publish-title">
      <header>
        <div className="sheets-modal-heading"><span className="sheets-brand-icon"><FileSpreadsheet size={21} /></span><div><h2 id="sheets-publish-title">{t('發佈到 Google Sheets')}</h2><p>{projectName} · {t('單向同步開發資料，不改動本機專案')}</p></div></div>
        <button aria-label={t('關閉 Google Sheets 發佈')} onClick={onClose} disabled={busy === 'publishing'}><X size={18} /></button>
      </header>

      {loading ? <div className="sheets-loading"><LoaderCircle className="spin" size={24} /><span>{t('正在檢查 Google Sheets 設定…')}</span></div> : result ? <div className="sheets-success">
        <span className="sheets-success-mark"><CheckCircle2 size={28} /></span>
        <div><h3>{result.created ? t('新的試算表已建立') : t('試算表已更新')}</h3><p>{result.spreadsheet_title}</p></div>
        <div className="sheets-result-metrics"><span><strong>{result.sheet_count}</strong> {t('張 ArcADVtools 資料表')}</span><span><strong>{result.row_count}</strong> {t('筆資料')}</span><span>{formatPublishedAt(result.published_at)}</span></div>
        <a className="button sheets-open-link" href={result.spreadsheet_url} target="_blank" rel="noreferrer"><ExternalLink size={16} />{t('開啟 Google Sheets')}</a>
        <button className="sheets-publish-again" onClick={() => { setResult(null); setMode('update_existing'); setSpreadsheetId(result.spreadsheet_url) }}><RefreshCw size={14} />{t('調整設定後再發佈')}</button>
      </div> : !status?.configured ? <div className="sheets-setup">
        <div className="sheets-step-number">1</div><div><h3>{t('匯入桌面版 OAuth 設定')}</h3><p>{t('從 Google Cloud Console 下載「電腦版應用程式」OAuth 用戶端 JSON，再匯入這台電腦。這個檔案只儲存在本機，不會放進專案或試算表。')}</p></div>
        <button className="button sheets-upload-button" disabled={busy === 'uploading'} onClick={() => fileRef.current?.click()}>{busy === 'uploading' ? <LoaderCircle className="spin" size={16} /> : <Upload size={16} />}{busy === 'uploading' ? t('匯入中…') : t('選擇 OAuth JSON')}</button>
        <input ref={fileRef} hidden type="file" accept="application/json,.json" onChange={(event) => void uploadClient(event.target.files?.[0])} />
        <div className="sheets-setup-note"><FileJson2 size={16} /><span>{t('Google Cloud 專案需先啟用 Google Sheets API，並把你的帳戶加入 OAuth 測試使用者。')}</span></div>
      </div> : !connected ? <div className="sheets-setup">
        <div className="sheets-step-number">2</div><div><h3>{t('連結 Google 帳戶')}</h3><p>{status.connection_error || t('ArcADVtools 只要求管理試算表的權限，不會讀取 Google Drive 其他檔案。授權完成後會自動回到這裡。')}</p></div>
        <button className="button primary sheets-connect-button" disabled={busy === 'connecting'} onClick={() => void connect()}>{busy === 'connecting' ? <LoaderCircle className="spin" size={16} /> : <LockKeyhole size={16} />}{busy === 'connecting' ? t('等待 Google 授權…') : t('連結 Google 帳戶')}</button>
        <button className="sheets-replace-client" onClick={() => fileRef.current?.click()}>{t('改用另一份 OAuth JSON')}</button>
        <input ref={fileRef} hidden type="file" accept="application/json,.json" onChange={(event) => void uploadClient(event.target.files?.[0])} />
      </div> : <div className="sheets-publish-body">
        <div className="sheets-account-row"><span><CheckCircle2 size={15} />{t('已連結')} {status.account_email || t('Google 帳戶')}</span><span className="sheets-secure"><ShieldCheck size={14} />{status.secure_storage ? t('Windows 加密保存授權') : t('本機保存授權')}</span><button disabled={busy === 'disconnecting'} onClick={() => void disconnect()}><Unplug size={13} />{t('中斷')}</button></div>
        <fieldset className="sheets-target-options"><legend>{t('發佈目的地')}</legend>
          <label className={mode === 'create_new' ? 'selected' : ''}><input type="radio" name="sheets-target" checked={mode === 'create_new'} onChange={() => setMode('create_new')} /><span><strong>{t('建立新的試算表')}</strong><small>{t('建立「{name}｜ArcADVtools 開發資料」', { name: projectName })}</small></span></label>
          <label className={mode === 'update_existing' ? 'selected' : ''}><input type="radio" name="sheets-target" checked={mode === 'update_existing'} onChange={() => setMode('update_existing')} /><span><strong>{t('更新既有試算表')}</strong><small>{t('只更新 ArcADVtools 管理的七張資料表')}</small></span></label>
          {mode === 'update_existing' && <div className="sheets-id-field"><label htmlFor="sheets-id">{t('Google Sheets 網址或 spreadsheet_id')}</label><input id="sheets-id" value={spreadsheetId} onChange={(event) => setSpreadsheetId(event.target.value)} placeholder="https://docs.google.com/spreadsheets/d/…" /></div>}
        </fieldset>
        <div className="sheets-table-preview"><div className="sheets-section-title"><span>{t('這次會發佈')}</span><small>{t('{count} 筆資料', { count: status.tables.reduce((sum, table) => sum + table.row_count, 0) })}</small></div><div className="sheets-table-grid">{status.tables.map((table) => <div key={table.title}><FileSpreadsheet size={14} /><span>{table.title}</span><small>{table.hidden ? t('隱藏對照表') : t('{row_count} 筆', { row_count: table.row_count })}</small></div>)}</div></div>
        <div className="sheets-safety-note"><ShieldCheck size={17} /><div><strong>{t('{sheet} 永遠保留', { sheet: status.manual_sheet })}</strong><span>{t('ArcADVtools 不會清除這張表，也不會碰觸其他自建工作表。請把團隊手動註記放在這裡。')}</span></div></div>
      </div>}

      {error && <div className="project-error sheets-error" role="alert">{error}</div>}
      <footer>
        <button className="button" onClick={onClose} disabled={busy === 'publishing'}>{result ? t('完成') : t('取消')}</button>
        {connected && !result && <button className="button primary sheets-submit" disabled={busy === 'publishing'} onClick={() => void publish()}>{busy === 'publishing' ? <LoaderCircle className="spin" size={16} /> : <FileSpreadsheet size={16} />}{busy === 'publishing' ? t('正在發佈…') : mode === 'create_new' ? t('建立並發佈') : t('更新試算表')}</button>}
      </footer>
    </section>
  </div>
}
