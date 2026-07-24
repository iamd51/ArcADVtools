import { useEffect } from 'react'
import { createProjectBackup, fetchBackupSettings } from './api'
import { BottomEditor } from './components/BottomEditor'
import { Inspector } from './components/Inspector'
import { LeftSidebar } from './components/LeftSidebar'
import { NodeWorkspace } from './components/NodeWorkspace'
import { StoryCanvas } from './components/StoryCanvas'
import { TopBar } from './components/TopBar'
import { ValidationDrawer } from './components/ValidationDrawer'
import { useStoryStore } from './store'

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
  const forceSave = useStoryStore((state) => state.forceSave)

  useEffect(() => { void load() }, [load])

  useEffect(() => {
    const projectId = graph?.project.id
    if (!projectId) return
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
  }, [forceSave, graph?.project.id])

  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => {
      const element = event.target as HTMLElement
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(element.tagName) || element.isContentEditable) return
      if (event.key === 'Escape' && workspaceView === 'node') {
        event.preventDefault()
        closeNodePage()
        return
      }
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
      const message = selectedEdgeId ? '確定刪除選取的連線？' : node ? `確定刪除 ${node.readable_id} ${node.title}？相關連線也會移除。` : ''
      if (message && window.confirm(message)) void deleteSelected()
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [closeNodePage, copiedNodeId, copySelected, deleteSelected, duplicateSelected, graph, pasteCopied, selectedEdgeId, selectedNodeId, workspaceView])

  return (
    <div className="app-shell">
      <TopBar />
      <div className={'app-body ' + (workspaceView === 'node' ? 'node-page-mode' : '')}>
        {workspaceView === 'node' ? <NodeWorkspace /> : <>
          <LeftSidebar />
          <main className="workspace">
            <StoryCanvas />
            <BottomEditor />
          </main>
          <Inspector />
        </>}
      </div>
      <ValidationDrawer />
    </div>
  )
}
