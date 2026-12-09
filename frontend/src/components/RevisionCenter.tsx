import { useDeferredValue, useEffect, useMemo, useState } from 'react'
import { ArrowLeft, ChevronLeft, ChevronRight, Clock3, FileClock, FileText, GitCompareArrows, Rows3, Search } from 'lucide-react'
import { fetchNodeRevision, fetchProjectRevisions } from '../api'
import { getStoryNodeType } from '../nodeTypes'
import { useStoryStore } from '../store'
import type { NodeRevisionDetail, NodeRevisionReason, ProjectRevisionPage, ProjectRevisionSummary } from '../types'
import { intlLocale, t } from '../i18n'

const PAGE_SIZE = 50

const reasonLabels: Record<NodeRevisionReason, string> = {
  automatic: t('自動版本'),
  manual: t('手動版本'),
  pre_restore: t('還原前保護'),
  restore: t('還原結果'),
}

function displayTime(value: string) {
  return new Intl.DateTimeFormat(intlLocale, {
    year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit',
  }).format(new Date(value))
}

export function RevisionCenter() {
  const graph = useStoryStore((state) => state.graph)
  const openNodePage = useStoryStore((state) => state.openNodePage)
  const closeRevisionCenter = useStoryStore((state) => state.closeRevisionCenter)
  const [query, setQuery] = useState('')
  const deferredQuery = useDeferredValue(query)
  const [reason, setReason] = useState<NodeRevisionReason | ''>('')
  const [chapterId, setChapterId] = useState('')
  const [nodeId, setNodeId] = useState('')
  const [offset, setOffset] = useState(0)
  const [page, setPage] = useState<ProjectRevisionPage>({ items: [], total: 0, limit: PAGE_SIZE, offset: 0 })
  const [selectedId, setSelectedId] = useState('')
  const [detail, setDetail] = useState<NodeRevisionDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const nodes = useMemo(() => {
    const rows = graph?.nodes ?? []
    return [...rows]
      .filter((node) => !chapterId || node.chapter_id === chapterId)
      .sort((left, right) => left.readable_id.localeCompare(right.readable_id, 'zh-TW', { numeric: true }))
  }, [chapterId, graph?.nodes])

  useEffect(() => {
    if (nodeId && !nodes.some((node) => node.id === nodeId)) {
      setNodeId('')
      setOffset(0)
    }
  }, [nodeId, nodes])

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    fetchProjectRevisions({ q: deferredQuery, reason, chapterId, nodeId, limit: PAGE_SIZE, offset })
      .then((next) => {
        if (!active) return
        setPage(next)
        setSelectedId((current) => next.items.some((item) => item.id === current) ? current : next.items[0]?.id ?? '')
      })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : t('無法載入專案版本')) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [chapterId, deferredQuery, nodeId, offset, reason])

  const selected = page.items.find((item) => item.id === selectedId) ?? null

  useEffect(() => {
    if (!selected) {
      setDetail(null)
      return
    }
    let active = true
    setDetail(null)
    fetchNodeRevision(selected.node_id, selected.id)
      .then((next) => { if (active) setDetail(next) })
      .catch(() => { if (active) setDetail(null) })
    return () => { active = false }
  }, [selected?.id, selected?.node_id])

  const pageStart = page.total ? offset + 1 : 0
  const pageEnd = Math.min(offset + page.items.length, page.total)
  const resetOffset = () => setOffset(0)

  return (
    <main className="revision-center" aria-label={t('專案版本中心')}>
      <header className="revision-center-header">
        <button className="node-page-back" type="button" onClick={closeRevisionCenter}><ArrowLeft size={16} />{t('返回路線圖')}</button>
        <div className="revision-center-title">
          <span><FileClock size={16} />{t('專案版本管理')}</span>
          <strong>{t('版本中心')}</strong>
          <small>{t('跨節點搜尋、查看並開啟版本比較')}</small>
        </div>
        <div className="revision-center-total"><strong>{page.total}</strong><span>{t('筆符合紀錄')}</span></div>
      </header>

      <section className="revision-center-filters" aria-label={t('版本篩選')}>
        <label className="revision-search"><Search size={15} /><input aria-label={t('搜尋版本')} value={query} onChange={(event) => { setQuery(event.target.value); resetOffset() }} placeholder={t('搜尋節點 ID、標題或版本摘要')} /></label>
        <label><span>{t('版本類型')}</span><select aria-label={t('版本類型')} value={reason} onChange={(event) => { setReason(event.target.value as NodeRevisionReason | ''); resetOffset() }}><option value="">{t('全部版本')}</option>{Object.entries(reasonLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <label><span>{t('章節')}</span><select aria-label={t('章節')} value={chapterId} onChange={(event) => { setChapterId(event.target.value); resetOffset() }}><option value="">{t('全部章節')}</option>{[...(graph?.chapters ?? [])].sort((a, b) => a.sort_order - b.sort_order).map((chapter) => <option key={chapter.id} value={chapter.id}>{chapter.title}</option>)}</select></label>
        <label><span>{t('節點')}</span><select aria-label={t('節點')} value={nodeId} onChange={(event) => { setNodeId(event.target.value); resetOffset() }}><option value="">{t('全部節點')}</option>{nodes.map((node) => <option key={node.id} value={node.id}>{node.readable_id}　{node.title}</option>)}</select></label>
      </section>

      <div className="revision-center-body">
        <section className="project-revision-list" aria-label={t('專案版本列表')}>
          <div className="project-revision-columns"><span>{t('節點與版本')}</span><span>{t('版本摘要')}</span><span>{t('內容')}</span><span>{t('建立時間')}</span></div>
          <div className="project-revision-scroll">
            {loading && <div className="project-revision-empty"><FileClock className="spin" size={26} /><strong>{t('正在整理版本紀錄…')}</strong></div>}
            {!loading && error && <div className="project-revision-empty error"><strong>{t('版本載入失敗')}</strong><span>{error}</span></div>}
            {!loading && !error && !page.items.length && <div className="project-revision-empty"><FileClock size={28} /><strong>{t('沒有符合條件的版本')}</strong><span>{t('調整搜尋或篩選條件；新內容儲存後會自動建立版本。')}</span></div>}
            {!loading && !error && page.items.map((revision) => <RevisionRow key={revision.id} revision={revision} selected={selectedId === revision.id} onSelect={() => setSelectedId(revision.id)} />)}
          </div>
          <footer className="project-revision-pagination">
            <span>{t('顯示 {start}–{end}，共 {total} 筆', { start: pageStart, end: pageEnd, total: page.total })}</span>
            <div><button disabled={offset === 0 || loading} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}><ChevronLeft size={14} />{t('上一頁')}</button><button disabled={pageEnd >= page.total || loading} onClick={() => setOffset(offset + PAGE_SIZE)}>{t('下一頁')}<ChevronRight size={14} /></button></div>
          </footer>
        </section>

        <aside className="project-revision-preview" aria-label={t('版本預覽')}>
          {!selected && <div className="revision-preview-empty"><GitCompareArrows size={30} /><strong>{t('選擇版本查看內容')}</strong><span>{t('版本比較與還原會在節點完整編輯頁面中進行。')}</span></div>}
          {selected && <>
            <header>
              <div><span className={`revision-dot ${selected.reason}`} /><span>{reasonLabels[selected.reason]}</span></div>
              <strong>{selected.node_readable_id}　{selected.node_title}</strong>
              <small>{selected.chapter_title} · {t('版本 {n}', { n: selected.sequence })}</small>
            </header>
            <div className="revision-preview-summary"><span>{t('版本摘要')}</span><p>{selected.summary || t('未填寫摘要')}</p></div>
            <div className="revision-preview-metrics"><span><FileText size={14} /><strong>{selected.word_count}</strong> {t('字正文')}</span><span><Rows3 size={14} /><strong>{selected.script_count}</strong> {t('行腳本')}</span><span><strong>{selected.effect_count}</strong> {t('個變數效果')}</span></div>
            <div className="revision-preview-content">
              <span>{t('版本內容預覽')}</span>
              {!detail && <p className="preview-loading">{t('讀取內容中…')}</p>}
              {detail && <>
                <h3>{String(detail.snapshot.node.title || selected.node_title)}</h3>
                <p>{detail.snapshot.document.plain_text || detail.snapshot.node.summary || t('這個版本沒有正文內容。')}</p>
              </>}
            </div>
            <footer><time><Clock3 size={13} />{displayTime(selected.created_at)}</time><button onClick={() => openNodePage(selected.node_id, selected.id)}><GitCompareArrows size={15} />{t('開啟比較與還原')}</button></footer>
          </>}
        </aside>
      </div>
    </main>
  )
}

function RevisionRow({ revision, selected, onSelect }: { revision: ProjectRevisionSummary; selected: boolean; onSelect: () => void }) {
  const nodeType = getStoryNodeType(revision.node_type)
  return (
    <button className={selected ? 'active' : ''} onClick={onSelect} aria-pressed={selected}>
      <span className="project-revision-node"><i style={{ background: nodeType.color }} /><span><strong>{revision.node_readable_id}　{revision.node_title}</strong><small>{revision.chapter_title} · {t('版本 {n}', { n: revision.sequence })}</small></span></span>
      <span className="project-revision-summary"><span className={`revision-dot ${revision.reason}`} /><span><strong>{reasonLabels[revision.reason]}</strong><small>{revision.summary || t('未填寫摘要')}</small></span></span>
      <span className="project-revision-counts"><span>{t('{count} 字', { count: revision.word_count })}</span><span>{t('{count} 行', { count: revision.script_count })}</span><span>{t('{count} 效果', { count: revision.effect_count })}</span></span>
      <time>{displayTime(revision.created_at)}</time>
    </button>
  )
}
