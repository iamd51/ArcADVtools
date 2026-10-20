import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, CheckCircle2, Clock3, DatabaseBackup, FolderOpen, LoaderCircle, LockKeyhole, RefreshCw, ShieldAlert } from 'lucide-react'
import { fetchProjects, fetchRecoveryStatus, openProject, restoreProjectBackup } from '../api'
import type { ProjectBackup, ProjectSummary, RecoveryStatus } from '../types'

const reasonLabels: Record<ProjectBackup['reason'], string> = {
  automatic: '自動備份',
  manual: '手動備份',
  pre_restore: '復原前保護',
  pre_import: '匯入前保護',
  pre_agent: 'AI 修改前保護',
}

function formatDate(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value || '時間不明' : date.toLocaleString('zh-TW', { dateStyle: 'medium', timeStyle: 'short' })
}

function formatBytes(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

interface RestoreResult {
  restored_backup_id: string
  preserved_path: string
}

export function DatabaseRecoveryScreen({ initialStatus }: { initialStatus: RecoveryStatus }) {
  const [status, setStatus] = useState(initialStatus)
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [restored, setRestored] = useState<RestoreResult | null>(null)
  const alternatives = useMemo(() => projects.filter((project) => project.id !== status.project_id), [projects, status.project_id])

  const refresh = async () => {
    setBusy('refresh')
    setError('')
    try {
      const [nextStatus, nextProjects] = await Promise.all([fetchRecoveryStatus(), fetchProjects()])
      if (!nextStatus.safe_mode) {
        window.location.reload()
        return
      }
      setStatus(nextStatus)
      setProjects(nextProjects)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '無法重新檢查復原資料。')
    } finally {
      setBusy('')
    }
  }

  useEffect(() => {
    let active = true
    fetchProjects().then((items) => { if (active) setProjects(items) }).catch(() => undefined)
    return () => { active = false }
  }, [])

  const restore = async (backup: ProjectBackup) => {
    if (backup.valid !== true) return
    setBusy(backup.id)
    setError('')
    try {
      const result = await restoreProjectBackup(status.project_id, backup.id)
      setRestored(result)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '安全備份無法還原。原始損壞專案未被覆蓋。')
    } finally {
      setBusy('')
    }
  }

  const switchProject = async (project: ProjectSummary) => {
    setBusy(`project-${project.id}`)
    setError('')
    try {
      await openProject(project.id)
      window.location.reload()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '選擇的專案也無法安全開啟。')
      setBusy('')
    }
  }

  if (restored) {
    return <main className="safe-recovery-screen safe-recovery-complete" aria-labelledby="safe-recovery-title">
      <section className="safe-recovery-card">
        <div className="safe-recovery-success"><CheckCircle2 size={34} /></div>
        <span className="safe-recovery-eyebrow">安全復原完成</span>
        <h1 id="safe-recovery-title">備份已通過驗證並完成還原</h1>
        <p>程式已重新連接復原後的資料庫。原始損壞專案沒有刪除，已完整保留在：</p>
        <code>{restored.preserved_path}</code>
        <button type="button" className="safe-recovery-primary" onClick={() => window.location.reload()}>重新開啟已復原專案</button>
      </section>
    </main>
  }

  return <main className="safe-recovery-screen" aria-labelledby="safe-recovery-title">
    <section className="safe-recovery-card">
      <header>
        <div className="safe-recovery-shield"><ShieldAlert size={28} /></div>
        <div><span className="safe-recovery-eyebrow">唯讀安全模式</span><h1 id="safe-recovery-title">專案資料庫需要復原</h1></div>
        <div className="safe-recovery-lock"><LockKeyhole size={15} />已停止寫入</div>
      </header>

      <div className="safe-recovery-warning">
        <AlertTriangle size={19} />
        <div><strong>「{status.project_name}」未通過啟動前安全檢查</strong><span>程式沒有執行 migration，也不會改寫目前的 project.db。</span></div>
      </div>

      <dl className="safe-recovery-details">
        <div><dt>專案位置</dt><dd title={status.project_path}>{status.project_path}</dd></div>
        <div><dt>檢查結果</dt><dd>{status.database_error || 'SQLite 完整性檢查未通過'}</dd></div>
      </dl>

      <div className="safe-recovery-section-heading">
        <div><DatabaseBackup size={18} /><span><strong>可用安全備份</strong><small>每一份都已驗證專案身分與資料庫完整性</small></span></div>
        <button type="button" disabled={!!busy} onClick={() => void refresh()}>{busy === 'refresh' ? <LoaderCircle className="spin" size={15} /> : <RefreshCw size={15} />}重新檢查</button>
      </div>

      <div className="safe-backup-list">
        {status.backups.length === 0 && <div className="safe-recovery-empty"><DatabaseBackup size={25} /><strong>目前找不到安全備份</strong><span>你仍可先開啟下方其他專案；損壞專案會保留在原位置。</span></div>}
        {status.backups.map((backup) => <article className={backup.valid ? 'is-valid' : 'is-invalid'} key={backup.id}>
          <div className="safe-backup-state">{backup.valid ? <CheckCircle2 size={18} /> : <AlertTriangle size={18} />}</div>
          <div><strong>{formatDate(backup.created_at)}</strong><span><Clock3 size={12} />{reasonLabels[backup.reason]} · {formatBytes(backup.size)}</span>{!backup.valid && <small>{backup.validation_error || '備份驗證失敗'}</small>}</div>
          <button type="button" disabled={!!busy || !backup.valid} onClick={() => void restore(backup)}>{busy === backup.id ? <LoaderCircle className="spin" size={15} /> : <DatabaseBackup size={15} />}{backup.valid ? '還原這份備份' : '不可使用'}</button>
        </article>)}
      </div>

      {alternatives.length > 0 && <div className="safe-recovery-alternatives">
        <div><FolderOpen size={17} /><span><strong>暫時開啟其他專案</strong><small>不會移動或修改目前的損壞專案</small></span></div>
        <div>{alternatives.map((project) => <button type="button" disabled={!!busy} key={`${project.id}-${project.path}`} onClick={() => void switchProject(project)}>{busy === `project-${project.id}` ? <LoaderCircle className="spin" size={14} /> : <FolderOpen size={14} />}{project.name}</button>)}</div>
      </div>}

      {error && <div className="safe-recovery-error" role="alert">{error}</div>}
    </section>
  </main>
}
