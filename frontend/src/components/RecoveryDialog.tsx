import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, Clock3, DatabaseBackup, LoaderCircle, RotateCcw, ShieldAlert, X } from 'lucide-react'
import { applyRecoveryDrafts, discardRecoveryDrafts, dismissRecoveryNotice, fetchRecoveryStatus, restoreProjectBackup } from '../api'
import { getRecoveryDraftSummary } from '../recoveryDrafts'
import type { RecoveryStatus } from '../types'
import { intlLocale, t } from '../i18n'

function formatDate(value: string) {
  if (!value) return t('時間不明')
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(intlLocale, { dateStyle: 'medium', timeStyle: 'short' })
}

export function RecoveryDialog({ projectId, projectName, onPendingChange }: { projectId: string; projectName: string; onPendingChange: (pending: boolean) => void }) {
  const [status, setStatus] = useState<RecoveryStatus | null>(null)
  const [draftSummary, setDraftSummary] = useState(() => getRecoveryDraftSummary(projectId))
  const [visible, setVisible] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    const summary = getRecoveryDraftSummary(projectId)
    setDraftSummary(summary)
    fetchRecoveryStatus().then((nextStatus) => {
      if (!active) return
      setStatus(nextStatus)
      setVisible(nextStatus.required || summary.hasDrafts)
    }).catch(() => {
      if (active && summary.hasDrafts) setVisible(true)
    })
    return () => { active = false }
  }, [projectId])

  useEffect(() => {
    onPendingChange(draftSummary.hasDrafts || status?.required === true)
  }, [draftSummary.hasDrafts, onPendingChange, status?.required])

  if (!visible) return null

  const restoreDrafts = async () => {
    setBusy('drafts')
    setError('')
    try {
      await applyRecoveryDrafts(projectId)
      await dismissRecoveryNotice().catch(() => undefined)
      window.location.reload()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('未完成內容暫時無法恢復。'))
      setBusy('')
    }
  }

  const restoreBackup = async () => {
    if (!status?.backup) return
    setBusy('backup')
    setError('')
    try {
      await restoreProjectBackup(status.project_id, status.backup.id)
      discardRecoveryDrafts(projectId)
      await dismissRecoveryNotice().catch(() => undefined)
      window.location.reload()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('安全備份暫時無法還原。'))
      setBusy('')
    }
  }

  const keepCurrent = async () => {
    setBusy('dismiss')
    setError('')
    try {
      discardRecoveryDrafts(projectId)
      await dismissRecoveryNotice()
      setDraftSummary(getRecoveryDraftSummary(projectId))
      setStatus((current) => current ? { ...current, required: false } : current)
      setVisible(false)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('暫時無法清除復原通知。'))
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="recovery-backdrop">
      <section className="recovery-dialog" role="dialog" aria-modal="true" aria-labelledby="recovery-title">
        <header>
          <div className="recovery-icon"><ShieldAlert size={24} /></div>
          <div><span>{t('專案安全復原')}</span><h2 id="recovery-title">{t('發現可復原的編輯')}</h2></div>
          <button type="button" aria-label={t('稍後處理復原內容')} title={t('稍後處理')} onClick={() => setVisible(false)}><X size={18} /></button>
        </header>

        <div className="recovery-body">
          <p><strong>{projectName}</strong> {t('的上次工作可能尚未完整寫入。程式不會自行覆蓋內容，請選擇要採取的動作。')}</p>

          <div className="recovery-findings">
            {status?.required && <article><AlertTriangle size={17} /><div><strong>{t('上次工作階段未正常關閉')}</strong><span>{t('最後活動時間：')}{formatDate(status.previous_last_seen_at || status.previous_started_at)}</span></div></article>}
            {draftSummary.hasDrafts && <article><Clock3 size={17} /><div><strong>{t('找到尚未寫入的內容')}</strong><span>{t('{documents} 個劇情正文、{scripts} 組開發腳本', { documents: draftSummary.documentCount, scripts: draftSummary.scriptCount })} · {formatDate(draftSummary.updatedAt)}</span></div></article>}
            {status && <article className={status.database_ok ? 'is-safe' : 'is-warning'}>{status.database_ok ? <CheckCircle2 size={17} /> : <AlertTriangle size={17} />}<div><strong>{status.database_ok ? t('目前專案資料庫檢查正常') : t('目前專案資料庫檢查未通過')}</strong><span>{status.database_ok ? t('可以先恢復未完成內容，或繼續使用目前版本。') : t('建議還原最近的安全備份後再繼續編輯。')}</span></div></article>}
            {status?.backup && <article><DatabaseBackup size={17} /><div><strong>{t('最近安全備份')}</strong><span>{formatDate(status.backup.created_at)}</span></div></article>}
          </div>

          {error && <div className="recovery-error">{error}</div>}
        </div>

        <footer>
          <button type="button" disabled={!!busy} onClick={() => setVisible(false)}>{t('稍後處理')}</button>
          {draftSummary.hasDrafts && <button type="button" className="recovery-discard" disabled={!!busy} onClick={() => void keepCurrent()}>{t('捨棄未完成內容')}</button>}
          {!draftSummary.hasDrafts && status?.backup && <button type="button" disabled={!!busy} onClick={() => void restoreBackup()}>{busy === 'backup' ? <LoaderCircle className="spin" size={15} /> : <DatabaseBackup size={15} />}{t('還原最近備份')}</button>}
          <button type="button" className="primary" disabled={!!busy} onClick={() => void (draftSummary.hasDrafts ? restoreDrafts() : keepCurrent())}>
            {busy === 'drafts' || busy === 'dismiss' ? <LoaderCircle className="spin" size={15} /> : draftSummary.hasDrafts ? <RotateCcw size={15} /> : <CheckCircle2 size={15} />}
            {draftSummary.hasDrafts ? t('恢復未完成內容') : t('繼續使用目前內容')}
          </button>
        </footer>
      </section>
    </div>
  )
}
