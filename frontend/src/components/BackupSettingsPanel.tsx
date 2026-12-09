import { useEffect, useState } from 'react'
import { ArchiveRestore, Check, Clock3, Download, HardDriveDownload, LoaderCircle, RefreshCw, ShieldCheck, Trash2 } from 'lucide-react'
import { createProjectBackup, deleteProjectBackup, fetchBackupSettings, fetchProjectBackups, restoreProjectBackup, updateBackupSettings } from '../api'
import { useStoryStore } from '../store'
import type { BackupSettings, ProjectBackup } from '../types'
import { intlLocale, t } from '../i18n'

const reasonLabels: Record<ProjectBackup['reason'], string> = {
  automatic: t('自動備份'),
  manual: t('手動備份'),
  pre_restore: t('復原前保護'),
  pre_import: t('匯入前保護'),
  pre_agent: t('AI 修改前保護'),
}

function formatBytes(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function formatDate(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString(intlLocale, { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export function BackupSettingsPanel() {
  const projectId = useStoryStore((state) => state.graph?.project.id)
  const loadProject = useStoryStore((state) => state.load)
  const forceSave = useStoryStore((state) => state.forceSave)
  const [settings, setSettings] = useState<BackupSettings | null>(null)
  const [backups, setBackups] = useState<ProjectBackup[]>([])
  const [busy, setBusy] = useState('')
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const refresh = async () => {
    if (!projectId) return
    const [nextSettings, nextBackups] = await Promise.all([fetchBackupSettings(), fetchProjectBackups(projectId)])
    setSettings(nextSettings)
    setBackups(nextBackups)
  }

  useEffect(() => {
    let active = true
    if (!projectId) return
    Promise.all([fetchBackupSettings(), fetchProjectBackups(projectId)]).then(([nextSettings, nextBackups]) => {
      if (!active) return
      setSettings(nextSettings)
      setBackups(nextBackups)
    }).catch(() => { if (active) setError(t('無法讀取備份設定。')) })
    return () => { active = false }
  }, [projectId])

  const saveSettings = async (next: BackupSettings) => {
    setSettings(next)
    setError('')
    try {
      setSettings(await updateBackupSettings(next))
      setNotice(t('備份設定已更新'))
    } catch {
      setError(t('無法儲存備份設定。'))
      await refresh()
    }
  }

  const createNow = async () => {
    if (!projectId || busy) return
    setBusy('create')
    setError('')
    try {
      await forceSave()
      await createProjectBackup(projectId, 'manual', true)
      await refresh()
      setNotice(t('已建立完整專案備份'))
    } catch {
      setError(t('建立備份失敗，請確認專案位置仍可寫入。'))
    } finally { setBusy('') }
  }

  const restore = async (backup: ProjectBackup) => {
    if (!projectId || busy || !window.confirm(t('確定將「{project_name}」還原到 {v2} 的版本？\n\n目前內容會先建立一份「復原前保護」備份。', { project_name: backup.project_name, v2: formatDate(backup.created_at) }))) return
    setBusy(backup.id)
    setError('')
    try {
      await forceSave()
      await restoreProjectBackup(projectId, backup.id)
      await loadProject()
      await refresh()
      setNotice(t('備份已還原；原內容也已保留為安全快照'))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('還原失敗，原專案內容未被取代。'))
    } finally { setBusy('') }
  }

  const remove = async (backup: ProjectBackup) => {
    if (!projectId || busy || !window.confirm(t('確定永久刪除 {v1} 的備份？', { v1: formatDate(backup.created_at) }))) return
    setBusy(backup.id)
    try {
      await deleteProjectBackup(projectId, backup.id)
      await refresh()
      setNotice(t('備份已刪除'))
    } catch {
      setError(t('無法刪除這份備份。'))
    } finally { setBusy('') }
  }

  if (!settings) return <div className="backup-settings-loading"><LoaderCircle className="spin" size={18} />{t('讀取備份設定…')}</div>

  return (
    <div className="backup-settings-panel">
      <section className="backup-summary">
        <div className="backup-summary-icon"><ShieldCheck size={22} /></div>
        <div><strong>{t('專案安全備份')}</strong><p>{t('定期保存資料庫、素材與附件；只有內容變更時才建立新版本。')}</p></div>
      </section>

      <section className="backup-controls">
        <label className="backup-toggle"><span><strong>{t('自動備份')}</strong><small>{settings.enabled ? t('每 {interval_minutes} 分鐘檢查一次', { interval_minutes: settings.interval_minutes }) : t('目前已停用')}</small></span><input type="checkbox" checked={settings.enabled} onChange={(event) => void saveSettings({ ...settings, enabled: event.target.checked })} /><i /></label>
        <label><span><Clock3 size={14} />{t('備份間隔')}</span><select disabled={!settings.enabled} value={settings.interval_minutes} onChange={(event) => void saveSettings({ ...settings, interval_minutes: Number(event.target.value) })}><option value={5}>{t('5 分鐘')}</option><option value={10}>{t('10 分鐘')}</option><option value={15}>{t('15 分鐘')}</option><option value={30}>{t('30 分鐘')}</option><option value={60}>{t('60 分鐘')}</option></select></label>
        <label><span><HardDriveDownload size={14} />{t('保留版本')}</span><select value={settings.retention_count} onChange={(event) => void saveSettings({ ...settings, retention_count: Number(event.target.value) })}><option value={5}>{t('最近 5 份')}</option><option value={10}>{t('最近 10 份')}</option><option value={20}>{t('最近 20 份')}</option><option value={30}>{t('最近 30 份')}</option><option value={50}>{t('最近 50 份')}</option></select></label>
        <button className="backup-create" disabled={!!busy} onClick={() => void createNow()}>{busy === 'create' ? <LoaderCircle className="spin" size={15} /> : <HardDriveDownload size={15} />}{t('立即建立備份')}</button>
        <small className="backup-location" title={settings.backup_root}>{t('儲存於 {path}', { path: settings.backup_root })}</small>
      </section>

      <section className="backup-history">
        <header><div><strong>{t('備份記錄')}</strong><small>{t('{count} 份', { count: backups.length })}</small></div><button title={t('重新整理')} disabled={!!busy} onClick={() => void refresh()}><RefreshCw size={14} /></button></header>
        {notice && <div className="backup-notice"><Check size={13} />{notice}</div>}
        {error && <div className="backup-error">{error}</div>}
        <div className="backup-list">
          {backups.length === 0 ? <div className="backup-empty"><ArchiveRestore size={22} /><span>{t('尚無備份記錄')}</span></div> : backups.map((backup) => (
            <article key={backup.id}>
              <div className="backup-item-copy"><strong>{formatDate(backup.created_at)}</strong><span>{reasonLabels[backup.reason]} · {formatBytes(backup.size)}</span></div>
              <div className="backup-item-actions">
                <button title={t('下載 .storyzip')} onClick={() => { window.location.href = backup.download_url }}><Download size={13} /></button>
                <button title={t('還原此版本')} disabled={!!busy} onClick={() => void restore(backup)}>{busy === backup.id ? <LoaderCircle className="spin" size={13} /> : <ArchiveRestore size={13} />}</button>
                <button className="danger" title={t('刪除此備份')} disabled={!!busy} onClick={() => void remove(backup)}><Trash2 size={13} /></button>
              </div>
            </article>
          ))}
        </div>
      </section>
    </div>
  )
}
