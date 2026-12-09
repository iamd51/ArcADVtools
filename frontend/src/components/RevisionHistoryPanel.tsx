import { useEffect, useMemo, useState } from 'react'
import { Clock3, FileClock, FileText, GitCompareArrows, Plus, RotateCcw, Rows3 } from 'lucide-react'
import { createNodeRevision, fetchNodeRevision, fetchNodeRevisions, restoreNodeRevision } from '../api'
import type { NodeRevisionDetail, NodeRevisionReason, NodeRevisionSnapshot, NodeRevisionSummary, StoryNodeData } from '../types'
import { intlLocale, t } from '../i18n'

type Props = {
  nodeId: string
  initialRevisionId?: string
  onBeforeAction: () => Promise<void>
  onRestored: () => Promise<void>
}

const reasonLabels: Record<NodeRevisionReason, string> = {
  automatic: t('自動版本'),
  manual: t('手動版本'),
  pre_restore: t('還原前保護'),
  restore: t('還原結果'),
}

const fieldLabels: Partial<Record<keyof StoryNodeData, string>> = {
  readable_id: t('節點 ID'), node_type: t('類型'), title: t('標題'), summary: t('劇情摘要'), purpose: t('場景目的'),
  status: t('狀態'), location: t('地點@field'), time: t('時間'), characters: t('登場人物'), developer_notes: t('開發備註'),
  cover_url: t('封面圖片'), condition_expression: t('條件運算式'), chapter_id: t('章節'),
}

function displayTime(value: string) {
  return new Intl.DateTimeFormat(intlLocale, { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(value))
}

function scriptText(snapshot: NodeRevisionSnapshot) {
  return snapshot.scripts.map((block, index) => `${index + 1}. ${block.speaker ? `${block.speaker}：` : ''}${block.text || block.command || block.block_type}`).join('\n')
}

function stableValue(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(stableValue)
  if (value && typeof value === 'object') {
    return Object.keys(value as Record<string, unknown>).sort().reduce<Record<string, unknown>>((result, key) => {
      result[key] = stableValue((value as Record<string, unknown>)[key])
      return result
    }, {})
  }
  return value
}

function isEqual(left: unknown, right: unknown) {
  return JSON.stringify(stableValue(left)) === JSON.stringify(stableValue(right))
}

export function RevisionHistoryPanel({ nodeId, initialRevisionId = '', onBeforeAction, onRestored }: Props) {
  const [revisions, setRevisions] = useState<NodeRevisionSummary[]>([])
  const [selectedId, setSelectedId] = useState('')
  const [detail, setDetail] = useState<NodeRevisionDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [working, setWorking] = useState(false)
  const [error, setError] = useState('')

  const refresh = async (preferredId = '') => {
    setLoading(true)
    setError('')
    try {
      const next = await fetchNodeRevisions(nodeId)
      setRevisions(next)
      setSelectedId(preferredId && next.some((item) => item.id === preferredId) ? preferredId : next[0]?.id ?? '')
      if (!next.length) setDetail(null)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('無法載入版本紀錄'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { void refresh(initialRevisionId) }, [initialRevisionId, nodeId])

  useEffect(() => {
    if (!selectedId) return
    let active = true
    setDetail(null)
    fetchNodeRevision(nodeId, selectedId)
      .then((next) => { if (active) setDetail(next) })
      .catch((reason) => { if (active) setError(reason instanceof Error ? reason.message : t('無法讀取版本')) })
    return () => { active = false }
  }, [nodeId, selectedId])

  const nodeChanges = useMemo(() => {
    if (!detail) return []
    return Object.entries(fieldLabels).flatMap(([key, label]) => {
      const before = detail.snapshot.node[key]
      const current = detail.current_snapshot.node[key]
      return isEqual(before ?? '', current ?? '') ? [] : [{ key, label, before: String(before ?? ''), current: String(current ?? '') }]
    })
  }, [detail])

  const documentChanged = detail ? detail.snapshot.document.plain_text !== detail.current_snapshot.document.plain_text : false
  const scriptsChanged = detail ? !isEqual(detail.snapshot.scripts, detail.current_snapshot.scripts) : false
  const effectsChanged = detail ? !isEqual(detail.snapshot.variable_effects, detail.current_snapshot.variable_effects) : false
  const hasChanges = nodeChanges.length > 0 || documentChanged || scriptsChanged || effectsChanged

  const createCheckpoint = async () => {
    setWorking(true)
    setError('')
    try {
      await onBeforeAction()
      const created = await createNodeRevision(nodeId)
      await refresh(created.id)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('建立版本失敗'))
    } finally {
      setWorking(false)
    }
  }

  const restore = async () => {
    if (!detail || !confirm(t('確定還原到版本 {sequence}？目前內容會先建立保護版本。', { sequence: detail.sequence }))) return
    setWorking(true)
    setError('')
    try {
      await onBeforeAction()
      const restored = await restoreNodeRevision(nodeId, detail.id)
      await onRestored()
      await refresh(restored.id)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('還原版本失敗'))
    } finally {
      setWorking(false)
    }
  }

  return (
    <div className="revision-history">
      <aside className="revision-list-pane">
        <header>
          <div><FileClock size={17} /><strong>{t('版本紀錄')}</strong></div>
          <button className="revision-create" disabled={working} onClick={() => void createCheckpoint()}><Plus size={14} />{t('建立版本')}</button>
        </header>
        {error && <p className="revision-error">{error}</p>}
        <div className="revision-list" aria-label={t('節點版本列表')}>
          {loading && <div className="revision-empty">{t('讀取版本中…')}</div>}
          {!loading && !revisions.length && <div className="revision-empty"><FileClock size={24} /><strong>{t('尚未建立版本')}</strong><span>{t('儲存內容時會自動記錄，也可建立手動版本。')}</span></div>}
          {revisions.map((revision) => (
            <button key={revision.id} className={selectedId === revision.id ? 'active' : ''} onClick={() => setSelectedId(revision.id)}>
              <span className={`revision-dot ${revision.reason}`} />
              <span className="revision-list-copy"><strong>{t('版本 {n}', { n: revision.sequence })}</strong><small>{revision.summary}</small><time><Clock3 size={11} />{displayTime(revision.created_at)}</time></span>
              <span className="revision-kind">{reasonLabels[revision.reason]}</span>
            </button>
          ))}
        </div>
      </aside>

      <section className="revision-detail-pane">
        {!selectedId && <div className="revision-detail-empty"><GitCompareArrows size={28} /><strong>{t('選擇一個版本進行比較')}</strong><span>{t('你可以查看節點屬性、正文、腳本與變數效果的差異。')}</span></div>}
        {selectedId && !detail && <div className="revision-detail-empty">{t('準備比較內容…')}</div>}
        {detail && <>
          <header className="revision-detail-header">
            <div><span>{t('版本 {n}', { n: detail.sequence })}</span><strong>{detail.summary}</strong><small>{new Date(detail.created_at).toLocaleString(intlLocale)} · {reasonLabels[detail.reason]}</small></div>
            <button className="revision-restore" disabled={working || !hasChanges} onClick={() => void restore()}><RotateCcw size={14} />{working ? t('處理中…') : t('還原此版本')}</button>
          </header>
          <div className="revision-metrics"><span><FileText size={13} />{t('{count} 字', { count: detail.word_count })}</span><span><Rows3 size={13} />{t('{count} 行腳本', { count: detail.script_count })}</span><span>{t('{count} 個變數效果', { count: detail.effect_count })}</span></div>
          <div className="revision-diff-scroll">
            {!hasChanges && <div className="revision-same"><GitCompareArrows size={20} /><strong>{t('此版本與目前內容相同')}</strong></div>}
            {nodeChanges.map((change) => <article className="revision-diff" key={change.key}><h4>{change.label}</h4><div><section><span>{t('版本內容')}</span><p>{change.before || t('（空白）')}</p></section><section><span>{t('目前內容')}</span><p>{change.current || t('（空白）')}</p></section></div></article>)}
            {documentChanged && <article className="revision-diff revision-text-diff"><h4>{t('劇情正文')}</h4><div><section><span>{t('版本內容')}</span><pre>{detail.snapshot.document.plain_text || t('（空白）')}</pre></section><section><span>{t('目前內容')}</span><pre>{detail.current_snapshot.document.plain_text || t('（空白）')}</pre></section></div></article>}
            {scriptsChanged && <article className="revision-diff revision-text-diff"><h4>{t('開發腳本')}</h4><div><section><span>{t('版本內容 · {count} 行', { count: detail.snapshot.scripts.length })}</span><pre>{scriptText(detail.snapshot) || t('（沒有腳本）')}</pre></section><section><span>{t('目前內容 · {count} 行', { count: detail.current_snapshot.scripts.length })}</span><pre>{scriptText(detail.current_snapshot) || t('（沒有腳本）')}</pre></section></div></article>}
            {effectsChanged && <article className="revision-diff"><h4>{t('流程與變數')}</h4><div><section><span>{t('版本內容')}</span><p>{t('{count} 個效果', { count: detail.snapshot.variable_effects.length })}</p></section><section><span>{t('目前內容')}</span><p>{t('{count} 個效果', { count: detail.current_snapshot.variable_effects.length })}</p></section></div></article>}
          </div>
        </>}
      </section>
    </div>
  )
}
