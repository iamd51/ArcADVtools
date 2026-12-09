import { useEffect, useRef, useState } from 'react'
import { Bot, LoaderCircle, Undo2, X } from 'lucide-react'
import { fetchAgentEvents, restoreProjectBackup } from '../api'
import { useStoryStore } from '../store'
import type { AgentEvent } from '../types'
import { t } from '../i18n'

const POLL_MS = 2500

/** Watches for changes made by AI agents over MCP, refreshes the canvas and offers a one-click undo. */
export function AgentChangeWatcher() {
  const projectId = useStoryStore((state) => state.graph?.project.id)
  const load = useStoryStore((state) => state.load)
  const flushPendingEdits = useStoryStore((state) => state.flushPendingEdits)
  const selectNode = useStoryStore((state) => state.selectNode)
  const requestCanvasFocus = useStoryStore((state) => state.requestCanvasFocus)
  const [notice, setNotice] = useState<AgentEvent | null>(null)
  const [undoing, setUndoing] = useState(false)
  const [message, setMessage] = useState('')
  const since = useRef<number | null>(null)
  const busy = useRef(false)

  useEffect(() => {
    if (!projectId) return
    since.current = null
    let stopped = false
    const poll = async () => {
      if (busy.current || document.visibilityState === 'hidden') return
      busy.current = true
      try {
        const result = await fetchAgentEvents(projectId, since.current ?? -1)
        if (stopped) return
        if (since.current !== null && result.events.length) {
          const latest = result.events[result.events.length - 1]
          await flushPendingEdits()
          await load()
          const nodeIds = result.events.flatMap((event) => event.node_ids)
          if (nodeIds.length) {
            selectNode(nodeIds[0])
            requestCanvasFocus(nodeIds)
          }
          setMessage('')
          setNotice(latest)
        }
        since.current = result.latest
      } catch {
        // The API may be briefly unavailable while switching projects; try again on the next tick.
      } finally {
        busy.current = false
      }
    }
    void poll()
    const timer = window.setInterval(() => void poll(), POLL_MS)
    return () => { stopped = true; window.clearInterval(timer) }
  }, [flushPendingEdits, load, projectId, requestCanvasFocus, selectNode])

  if (!notice) return null

  const undo = async () => {
    if (!projectId || !notice.backup_id || undoing) return
    if (!window.confirm(t('要復原 AI 代理這次的變更嗎？\n\n專案會還原到 AI 代理寫入前的備份；目前內容也會先保留一份「復原前保護」備份。'))) return
    setUndoing(true)
    try {
      busy.current = true
      await flushPendingEdits()
      await restoreProjectBackup(projectId, notice.backup_id)
      await load()
      setNotice(null)
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : t('復原失敗，專案沒有變更。'))
    } finally {
      busy.current = false
      setUndoing(false)
    }
  }

  return <div className="agent-change-toast" role="status" aria-live="polite">
    <span className="agent-change-icon"><Bot size={16} /></span>
    <div><strong>{notice.summary}</strong><small>{message || t('已顯示在路線圖上；不滿意可以一鍵復原。')}</small></div>
    {notice.backup_id && <button type="button" className="agent-change-undo" disabled={undoing} onClick={() => void undo()}>{undoing ? <LoaderCircle className="spin" size={13} /> : <Undo2 size={13} />}{t('復原')}</button>}
    <button type="button" className="agent-change-close" aria-label={t('關閉通知')} onClick={() => setNotice(null)}><X size={14} /></button>
  </div>
}
