import { lazy, Suspense, useEffect, useState } from 'react'
import { createProjectBackup, fetchBackupSettings, fetchRecoveryStatus, heartbeatRecoverySession } from './api'
import { AgentChangeWatcher } from './components/AgentChangeWatcher'
import { BottomEditor } from './components/BottomEditor'
import { Inspector } from './components/Inspector'
import { LeftSidebar } from './components/LeftSidebar'
import { NodeWorkspace } from './components/NodeWorkspace'
import { StoryCanvas } from './components/StoryCanvas'
import { TopBar } from './components/TopBar'
import { ValidationDrawer } from './components/ValidationDrawer'
import { useStoryStore } from './store'
import type { RecoveryStatus } from './types'
import { t } from './i18n'

const RevisionCenter = lazy(() => import('./components/RevisionCenter').then((module) => ({ default: module.RevisionCenter })))
const RecoveryDialog = lazy(() => import('./components/RecoveryDialog').then((module) => ({ default: module.RecoveryDialog })))
const DatabaseRecoveryScreen = lazy(() => import('./components/DatabaseRecoveryScreen').then((module) => ({ default: module.DatabaseRecoveryScreen })))

export default function App() {
  const load = useStoryStore((state) => state.load)
  const deleteSelected = useStoryStore((state) => state.deleteSelected)
  const graph = useStoryStore((state) => state.graph)
  const selectedNodeId = useStoryStore((state) => state.selectedNodeId)
  const selectedEdgeId = useStoryStore((state) => state.selectedEdgeId)
  const copiedNodeId = useStoryStore((state) => state.copiedNodeId)
  const copySelected = useStoryStore((state) => state.copySelected)
  const pasteCopied = useStoryStore((state) => state.pasteCopied)
  const duplicateSelected = useStoryStore((state) => state.duplicateSelected)
  const workspaceView = useStoryStore((state) => state.workspaceView)
  const closeNodePage = useStoryStore((state) => state.closeNodePage)
  const closeRevisionCenter = useStoryStore((state) => state.closeRevisionCenter)
  const forceSave = useStoryStore((state) => state.forceSave)
  const [recoveryPending, setRecoveryPending] = useState(false)
  const [startupRecovery, setStartupRecovery] = useState<RecoveryStatus | null | undefined>(undefined)

  useEffect(() => {
    let active = true
    fetchRecoveryStatus().then((status) => {
      if (!active) return
      if (status.safe_mode) setStartupRecovery(status)
      else {
        setStartupRecovery(null)
        void load()
      }
    }).catch(() => {
      if (!active) return
      setStartupRecovery(null)
      void load()
    })
    return () => { active = false }
  }, [load])

  useEffect(() => {
    const projectId = graph?.project.id
    if (!projectId || recoveryPending) return
    let active = true
    let running = false
    const backup = async () => {
      if (!active || running) return
      running = true
      try {
        const settings = await fetchBackupSettings()
        if (!settings.enabled) return
        await forceSave()
        await createProjectBackup(projectId, 'automatic', false)
      } catch {
        // Auto backup retries on the next minute without interrupting writing.
      } finally {
        running = false
      }
    }
    const firstBackup = window.setTimeout(() => void backup(), 8000)
    const interval = window.setInterval(() => void backup(), 60_000)
    const handleVisibility = () => { if (document.visibilityState === 'hidden') void backup() }
    document.addEventListener('visibilitychange', handleVisibility)
    return () => {
      active = false
      window.clearTimeout(firstBackup)
      window.clearInterval(interval)
      document.removeEventListener('visibilitychange', handleVisibility)
    }
  }, [forceSave, graph?.project.id, recoveryPending])

  useEffect(() => {
    if (!graph?.project.id) return
    const heartbeat = () => void heartbeatRecoverySession().catch(() => undefined)
    heartbeat()
    const interval = window.setInterval(heartbeat, 30_000)
    return () => window.clearInterval(interval)
  }, [graph?.project.id])

  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => {
      const element = event.target as HTMLElement
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(element.tagName) || element.isContentEditable) return
      if (event.key === 'Escape' && workspaceView === 'node') {
        event.preventDefault()
        closeNodePage()
        return
      }
      if (event.key === 'Escape' && workspaceView === 'revisions') {
        event.preventDefault()
        closeRevisionCenter()
        return
      }
      if (workspaceView === 'revisions') return
      const modifier = event.ctrlKey || event.metaKey
      if (modifier && event.key.toLowerCase() === 'c' && selectedNodeId) {
        event.preventDefault()
        copySelected()
        return
      }
      if (modifier && event.key.toLowerCase() === 'v' && copiedNodeId) {
        event.preventDefault()
        void pasteCopied()
        return
      }
      if (modifier && event.key.toLowerCase() === 'd' && selectedNodeId) {
        event.preventDefault()
        void duplicateSelected()
        return
      }
      if (event.key !== 'Delete') return
      const node = graph?.nodes.find((item) => item.id === selectedNodeId)
      const message = selectedEdgeId ? t('確定刪除選取的連線？') : node ? t('確定刪除 {readable_id} {title}？相關連線也會移除。', { readable_id: node.readable_id, title: node.title }) : ''
      if (message && window.confirm(message)) void deleteSelected()
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [closeNodePage, closeRevisionCenter, copiedNodeId, copySelected, deleteSelected, duplicateSelected, graph, pasteCopied, selectedEdgeId, selectedNodeId, workspaceView])

  if (startupRecovery === undefined) {
    return <div className="app-startup" role="status">{t('正在檢查專案資料…')}</div>
  }

  if (startupRecovery?.safe_mode) {
    return <Suspense fallback={<div className="app-startup" role="status">{t('正在載入安全復原模式…')}</div>}><DatabaseRecoveryScreen initialStatus={startupRecovery} /></Suspense>
  }

  return (
    <div className="app-shell">
      <TopBar />
      <div className={'app-body ' + (workspaceView !== 'canvas' ? 'node-page-mode' : '')}>
        {workspaceView === 'node' ? <NodeWorkspace /> : workspaceView === 'revisions' ? <Suspense fallback={<div className="revision-center-loading">{t('載入版本中心…')}</div>}><RevisionCenter /></Suspense> : <>
          <LeftSidebar />
          <main className="workspace">
            <StoryCanvas />
            <BottomEditor />
          </main>
          <Inspector />
        </>}
      </div>
      <ValidationDrawer />
      <AgentChangeWatcher />
      {graph && <Suspense fallback={null}><RecoveryDialog projectId={graph.project.id} projectName={graph.project.name} onPendingChange={setRecoveryPending} /></Suspense>}
    </div>
  )
}
