import { useMemo, useState } from 'react'
import { ArrowLeft, CheckCircle2, GitBranchPlus, LoaderCircle, ShieldCheck, Sparkles, X } from 'lucide-react'
import { commitMermaidImport, previewMermaidImport } from '../api'
import { computeLayout, estimateNodeSize } from '../autoLayout'
import { STORY_NODE_TYPE_OPTIONS } from '../nodeTypes'
import type { MermaidImportDiagram, MermaidImportPlan, MermaidImportResult, ProjectGraph, StoryNodeType } from '../types'

interface Props {
  graph: ProjectGraph
  onBeforeImport: () => Promise<void>
  onImported: (result: MermaidImportResult) => Promise<void>
  onClose: () => void
}

const EXAMPLE = `## 第一章｜車站
\`\`\`mermaid
flowchart LR
  S["抵達車站<br/>主角與站長初次見面"] --> Q{"要不要進入隧道？"}
  Q -->|進入| T["隧道深處"]
  Q -->|離開| INN["回到旅館"]
  T --> B["迎戰隧道怪異"] --> END["結局：脫出"]
  INN -.-> T
\`\`\``

const EDGE_TYPE_LABELS: Record<string, string> = { normal: '一般', condition: '條件', reference: '虛線關聯' }

/** Places each diagram as its own band below the existing route map. */
async function layoutPlan(plan: MermaidImportPlan, graph: ProjectGraph): Promise<MermaidImportPlan> {
  const hasNodes = graph.nodes.length > 0
  const originX = hasNodes ? Math.min(...graph.nodes.map((node) => node.position_x)) : 0
  let cursorY = hasNodes ? Math.max(...graph.nodes.map((node) => node.position_y)) + 320 : 0
  const diagrams: MermaidImportDiagram[] = []
  for (const diagram of plan.diagrams) {
    if (!diagram.include) { diagrams.push(diagram); continue }
    const sizes = new Map(diagram.nodes.map((node) => [node.key, estimateNodeSize(node.node_type, 'rich')]))
    const positions = await computeLayout(
      diagram.nodes.map((node) => ({ id: node.key, size: sizes.get(node.key)! })),
      diagram.edges,
      { direction: diagram.direction, origin: { x: originX, y: cursorY } },
    )
    let bottom = cursorY
    const nodes = diagram.nodes.map((node) => {
      const position = positions.get(node.key) ?? { x: originX, y: cursorY }
      bottom = Math.max(bottom, position.y + (sizes.get(node.key)?.height ?? 120))
      return { ...node, position_x: position.x, position_y: position.y }
    })
    diagrams.push({ ...diagram, nodes })
    cursorY = bottom + 260
  }
  return { ...plan, diagrams }
}

export function MermaidImportDialog({ graph, onBeforeImport, onImported, onClose }: Props) {
  const [text, setText] = useState('')
  const [plan, setPlan] = useState<MermaidImportPlan | null>(null)
  const [busy, setBusy] = useState<'preview' | 'import' | null>(null)
  const [error, setError] = useState('')
  const [expanded, setExpanded] = useState<Set<number>>(() => new Set([0]))

  const included = useMemo(() => plan?.diagrams.filter((diagram) => diagram.include) ?? [], [plan])
  const nodeCount = included.reduce((sum, diagram) => sum + diagram.nodes.length, 0)
  const edgeCount = included.reduce((sum, diagram) => sum + diagram.edges.length, 0)
  const referenceCount = included.reduce((sum, diagram) => sum + diagram.edges.filter((edge) => edge.edge_type === 'reference').length, 0)

  const preview = async () => {
    if (!text.trim()) { setError('請先貼上 Mermaid 流程圖或含 ```mermaid 區塊的 Notion 內容。'); return }
    setBusy('preview')
    setError('')
    try {
      const next = await previewMermaidImport(text)
      setPlan(next)
      setExpanded(new Set(next.diagrams.length === 1 ? [0] : []))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '無法解析內容。')
    } finally {
      setBusy(null)
    }
  }

  const updateDiagram = (index: number, updates: Partial<MermaidImportDiagram>) => {
    setPlan((current) => current ? { ...current, diagrams: current.diagrams.map((diagram, position) => position === index ? { ...diagram, ...updates } : diagram) } : current)
  }

  const updateNodeType = (diagramIndex: number, key: string, nodeType: StoryNodeType) => {
    setPlan((current) => current ? {
      ...current,
      diagrams: current.diagrams.map((diagram, position) => position !== diagramIndex ? diagram : {
        ...diagram,
        nodes: diagram.nodes.map((node) => node.key === key ? { ...node, node_type: nodeType } : node),
      }),
    } : current)
  }

  const toggleExpanded = (index: number) => setExpanded((current) => {
    const next = new Set(current)
    if (next.has(index)) next.delete(index)
    else next.add(index)
    return next
  })

  const runImport = async () => {
    if (!plan || !included.length) return
    if (included.some((diagram) => !diagram.title.trim())) { setError('每個要匯入的章節都需要名稱。'); return }
    setBusy('import')
    setError('')
    try {
      await onBeforeImport()
      const positioned = await layoutPlan(plan, graph)
      const result = await commitMermaidImport(positioned)
      await onImported(result)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '匯入失敗，專案沒有變更。')
      setBusy(null)
    }
  }

  return <div className="project-modal-backdrop import-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) onClose() }}>
    <section className="project-modal import-modal" role="dialog" aria-modal="true" aria-labelledby="mermaid-import-title">
      <header>
        <div className="import-modal-heading"><span className="import-brand-icon"><GitBranchPlus size={21} /></span><div><h2 id="mermaid-import-title">從 Mermaid 流程圖產生路線圖</h2><p>貼上 Notion 頁面或 Mermaid 原始碼，每張流程圖會變成一個新章節，並自動排好位置。</p></div></div>
        <button aria-label="關閉匯入" onClick={onClose} disabled={Boolean(busy)}><X size={18} /></button>
      </header>

      {!plan ? <div className="import-body">
        <label className="import-source-label" htmlFor="mermaid-source">流程圖內容<small>可直接貼上整頁 Notion 內容，其他文字會被忽略</small></label>
        <textarea id="mermaid-source" className="import-source" value={text} onChange={(event) => setText(event.target.value)} placeholder={EXAMPLE} spellCheck={false} autoFocus />
        <div className="import-tips">
          <div><strong>節點類型</strong><code>{'{ }'}</code> 菱形為條件判定、<code>(( ))</code> 為流程匯合；標題含「戰鬥」「小遊戲」「結局」會自動判斷，預覽時仍可修改。</div>
          <div><strong>連線</strong>實線為劇情流程，<code>-.-&gt;</code> 虛線匯入為「關聯／待確認」，不列入流程檢查；<code>|是|</code> 會成為連線標籤。</div>
          <div><strong>章節</strong>每個 <code>```mermaid</code> 區塊各自成為一章，章名取自它上方最近的標題；<code>&lt;br/&gt;</code> 後的文字會放進摘要。</div>
        </div>
      </div> : <div className="import-body">
        <div className="import-summary">
          <span>將建立 <strong>{included.length}</strong> 個章節、<strong>{nodeCount}</strong> 個節點、<strong>{edgeCount}</strong> 條連線{referenceCount > 0 && <>（其中 {referenceCount} 條虛線關聯）</>}</span>
          <button disabled={Boolean(busy)} onClick={() => setPlan(null)}><ArrowLeft size={11} />修改原始內容</button>
        </div>
        {plan.warnings.length > 0 && <ul className="import-warnings">{plan.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>}
        {plan.diagrams.map((diagram, index) => <article key={diagram.index} className={`import-diagram ${diagram.include ? '' : 'excluded'}`}>
          <header>
            <input type="checkbox" aria-label={`匯入 ${diagram.title}`} checked={diagram.include} onChange={(event) => updateDiagram(index, { include: event.target.checked })} />
            <input type="text" aria-label="章節名稱" value={diagram.title} onChange={(event) => updateDiagram(index, { title: event.target.value })} />
            <span>{diagram.nodes.length} 節點 · {diagram.edges.length} 連線 · {diagram.direction === 'RIGHT' ? '左→右' : '上→下'}</span>
            <button onClick={() => toggleExpanded(index)}>{expanded.has(index) ? '收合' : '檢查節點'}</button>
          </header>
          {expanded.has(index) && <div className="import-node-list">{diagram.nodes.map((node) => {
            const outgoing = diagram.edges.filter((edge) => edge.source === node.key)
            return <div className="import-node-row" key={node.key}>
              <code title={node.key}>{node.key}</code>
              <div><strong>{node.title}</strong><small>{node.summary || (outgoing.length ? `→ ${outgoing.map((edge) => `${edge.label ? `${edge.label}：` : ''}${edge.target}${edge.edge_type !== 'normal' ? `（${EDGE_TYPE_LABELS[edge.edge_type]}）` : ''}`).join('、')}` : '沒有後續連線')}</small></div>
              <select aria-label={`${node.title} 的節點類型`} value={node.node_type} disabled={!diagram.include} onChange={(event) => updateNodeType(index, node.key, event.target.value as StoryNodeType)}>{STORY_NODE_TYPE_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.prefix}　{option.label}</option>)}</select>
            </div>
          })}</div>}
          {diagram.warnings.length > 0 && <ul className="import-warnings">{diagram.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>}
        </article>)}
        <div className="import-safety"><ShieldCheck size={16} /><span>匯入前會自動建立「匯入前保護」備份；新內容一律放在新章節，不會修改既有節點。不滿意時可在備份中心一鍵復原。</span></div>
      </div>}

      {error && <div className="project-error" role="alert">{error}</div>}
      <footer>
        <button className="button" onClick={onClose} disabled={Boolean(busy)}>取消</button>
        {!plan
          ? <button className="button primary" disabled={busy === 'preview' || !text.trim()} onClick={() => void preview()}>{busy === 'preview' ? <LoaderCircle className="spin" size={16} /> : <Sparkles size={16} />}{busy === 'preview' ? '解析中…' : '解析並預覽'}</button>
          : <button className="button primary" disabled={busy === 'import' || !nodeCount} onClick={() => void runImport()}>{busy === 'import' ? <LoaderCircle className="spin" size={16} /> : <CheckCircle2 size={16} />}{busy === 'import' ? '正在建立路線圖…' : `匯入 ${nodeCount} 個節點`}</button>}
      </footer>
    </section>
  </div>
}
