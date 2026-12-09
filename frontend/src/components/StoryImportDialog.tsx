import { useMemo, useState } from 'react'
import { ArrowLeft, CheckCircle2, GitBranchPlus, LoaderCircle, ShieldCheck, Sparkles, X } from 'lucide-react'
import { commitStoryImport, previewStoryImport } from '../api'
import { computeLayout, estimateNodeSize } from '../autoLayout'
import { STORY_NODE_TYPE_OPTIONS } from '../nodeTypes'
import type { MermaidImportDiagram, MermaidImportPlan, MermaidImportResult, ProjectGraph, StoryImportFormat, StoryNodeType } from '../types'
import { listSeparator, locale, t, type Locale } from '../i18n'

interface Props {
  graph: ProjectGraph
  onBeforeImport: () => Promise<void>
  onImported: (result: MermaidImportResult) => Promise<void>
  onClose: () => void
}

const FORMAT_OPTIONS: { value: StoryImportFormat; label: string }[] = [
  { value: 'auto', label: t('自動判斷') },
  { value: 'outline', label: t('章節大綱') },
  { value: 'mermaid', label: t('Mermaid 流程圖') },
]

const FORMAT_LABELS: Record<MermaidImportPlan['format'], string> = { outline: t('章節大綱'), mermaid: t('Mermaid 流程圖') }

// Example plans shown as placeholders, one per UI language. The importer understands the
// field labels used in each (see FIELD_ALIASES in backend/app/story_import.py).
const OUTLINE_EXAMPLES: Record<Locale, string> = {
  'zh-TW': `## 第 1 章：怪事
**登場角色：** 主角、鈴蘭
### 1-1 委託上門
**本節登場角色：** 主角、鈴蘭
**時間：** 深夜
鈴蘭帶來委託，兩人決定前往藥鋪。
### 1-2 藥鋪遇襲
**本節登場角色：** 主角、鈴蘭
怪異包圍藥鋪。
**戰鬥敵人：** 躁動的怪異
（戰鬥）`,
  en: `## Chapter 1: Strange Happenings
**Characters:** Hero, Lily
### 1-1 A Request Arrives
**Characters:** Hero, Lily
**Time:** Midnight
Lily brings a request, and the two head for the apothecary.
### 1-2 Ambush at the Apothecary
**Characters:** Hero, Lily
Spirits surround the shop.
**Enemies:** Restless spirits
(Battle)`,
  ja: `## 第1章：怪事
**登場人物：** 主人公、鈴蘭
### 1-1 依頼
**登場人物：** 主人公、鈴蘭
**時間：** 深夜
鈴蘭が依頼を持ち込み、二人は薬屋へ向かう。
### 1-2 薬屋の襲撃
**登場人物：** 主人公、鈴蘭
怪異が薬屋を取り囲む。
**敵：** 騒ぐ怪異
（戦闘）`,
}

const MERMAID_EXAMPLES: Record<Locale, string> = {
  'zh-TW': `## 第一章｜車站
\`\`\`mermaid
flowchart LR
  S["抵達車站<br/>主角與站長初次見面"] --> Q{"要不要進入隧道？"}
  Q -->|進入| T["隧道深處"]
  Q -->|離開| INN["回到旅館"]
  T --> B["迎戰隧道怪異"] --> END["結局：脫出"]
  INN -.-> T
\`\`\``,
  en: `## Chapter 1 | The Station
\`\`\`mermaid
flowchart LR
  S["Arrive at the station<br/>The hero meets the stationmaster"] --> Q{"Enter the tunnel?"}
  Q -->|Enter| T["Deep in the tunnel"]
  Q -->|Leave| INN["Back to the inn"]
  T --> B["Battle: the tunnel spirit"] --> END["Ending: Escape"]
  INN -.-> T
\`\`\``,
  ja: `## 第1章｜駅
\`\`\`mermaid
flowchart LR
  S["駅に到着<br/>主人公が駅長と出会う"] --> Q{"トンネルに入る？"}
  Q -->|入る| T["トンネルの奥"]
  Q -->|離れる| INN["宿に戻る"]
  T --> B["戦闘：トンネルの怪異"] --> END["エンディング：脱出"]
  INN -.-> T
\`\`\``,
}

const OUTLINE_EXAMPLE = OUTLINE_EXAMPLES[locale]
const MERMAID_EXAMPLE = MERMAID_EXAMPLES[locale]

const EDGE_TYPE_LABELS: Record<string, string> = { normal: t('一般'), condition: t('條件'), reference: t('虛線關聯') }

/** Places each chapter as its own band below the existing route map. */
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

function nodeDetail(diagram: MermaidImportDiagram, node: MermaidImportDiagram['nodes'][number]) {
  const parts: string[] = []
  if (node.character_names?.length) parts.push(t('登場：{v1}', { v1: node.character_names.join('、') }))
  if (node.time) parts.push(t('時間：{time}', { time: node.time }))
  if (node.location_name) parts.push(t('地點：{location_name}', { location_name: node.location_name }))
  if (node.summary) parts.push(node.summary.replace(/\n/g, ' '))
  if (parts.length) return parts.join('　')
  const outgoing = diagram.edges.filter((edge) => edge.source === node.key)
  return outgoing.length
    ? `→ ${outgoing.map((edge) => `${edge.label ? `${edge.label}：` : ''}${edge.target}${edge.edge_type !== 'normal' ? `（${EDGE_TYPE_LABELS[edge.edge_type]}）` : ''}`).join('、')}`
    : t('沒有後續連線')
}

export function StoryImportDialog({ graph, onBeforeImport, onImported, onClose }: Props) {
  const [text, setText] = useState('')
  const [format, setFormat] = useState<StoryImportFormat>('auto')
  const [plan, setPlan] = useState<MermaidImportPlan | null>(null)
  const [busy, setBusy] = useState<'preview' | 'import' | null>(null)
  const [error, setError] = useState('')
  const [expanded, setExpanded] = useState<Set<number>>(() => new Set([0]))

  const included = useMemo(() => plan?.diagrams.filter((diagram) => diagram.include) ?? [], [plan])
  const nodeCount = included.reduce((sum, diagram) => sum + diagram.nodes.length, 0)
  const edgeCount = included.reduce((sum, diagram) => sum + diagram.edges.length, 0) + (plan?.connect_chapters ? Math.max(0, included.length - 1) : 0)
  const referenceCount = included.reduce((sum, diagram) => sum + diagram.edges.filter((edge) => edge.edge_type === 'reference').length, 0)
  const includedNames = useMemo(() => new Set(included.flatMap((diagram) => diagram.nodes.flatMap((node) => node.character_names ?? []))), [included])
  const missingCharacters = plan?.missing_characters.filter((name) => includedNames.has(name)) ?? []

  const preview = async () => {
    if (!text.trim()) { setError(t('請先貼上章節大綱、Mermaid 流程圖，或整頁 Notion 內容。')); return }
    setBusy('preview')
    setError('')
    try {
      const next = await previewStoryImport(text, format)
      setPlan({ ...next, create_missing_characters: next.missing_characters.length > 0 })
      setExpanded(new Set(next.diagrams.length === 1 ? [0] : []))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('無法解析內容。'))
    } finally {
      setBusy(null)
    }
  }

  const updatePlan = (updates: Partial<MermaidImportPlan>) => setPlan((current) => current ? { ...current, ...updates } : current)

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
    if (included.some((diagram) => !diagram.title.trim())) { setError(t('每個要匯入的章節都需要名稱。')); return }
    setBusy('import')
    setError('')
    try {
      await onBeforeImport()
      const positioned = await layoutPlan(plan, graph)
      const result = await commitStoryImport(positioned)
      await onImported(result)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t('匯入失敗，專案沒有變更。'))
      setBusy(null)
    }
  }

  return <div className="project-modal-backdrop import-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) onClose() }}>
    <section className="project-modal import-modal" role="dialog" aria-modal="true" aria-labelledby="story-import-title">
      <header>
        <div className="import-modal-heading"><span className="import-brand-icon"><GitBranchPlus size={21} /></span><div><h2 id="story-import-title">{t('從規劃產生路線圖')}</h2><p>{t('貼上章節大綱、Mermaid 流程圖或整頁 Notion 內容，自動建立章節、節點與連線並排好位置。')}</p></div></div>
        <button aria-label={t('關閉匯入')} onClick={onClose} disabled={Boolean(busy)}><X size={18} /></button>
      </header>

      {!plan ? <div className="import-body">
        <div className="import-source-label"><label htmlFor="story-import-source">{t('規劃內容')}</label>
          <div className="import-format" role="radiogroup" aria-label={t('內容格式')}>{FORMAT_OPTIONS.map((option) => <button key={option.value} type="button" role="radio" aria-checked={format === option.value} className={format === option.value ? 'active' : ''} onClick={() => setFormat(option.value)}>{option.label}</button>)}</div>
        </div>
        <textarea id="story-import-source" className="import-source" value={text} onChange={(event) => setText(event.target.value)} placeholder={format === 'mermaid' ? MERMAID_EXAMPLE : OUTLINE_EXAMPLE} spellCheck={false} autoFocus />
        {format === 'mermaid' ? <div className="import-tips">
          <div><strong>{t('節點類型')}</strong><code>{'{ }'}</code> {t('菱形為條件判定、')}<code>(( ))</code> {t('為流程匯合；標題含「戰鬥」「小遊戲」「結局」會自動判斷，預覽時仍可修改。')}</div>
          <div><strong>{t('連線')}</strong>{t('實線為劇情流程，')}<code>-.-&gt;</code> {t('虛線匯入為「關聯／待確認」，不列入流程檢查；')}<code>{t('|是|')}</code> {t('會成為連線標籤。')}</div>
          <div><strong>{t('章節')}</strong>{t('每個')} <code>```mermaid</code> {t('區塊各自成為一章，章名取自它上方最近的標題；')}<code>&lt;br/&gt;</code> {t('後的文字會放進摘要。')}</div>
        </div> : <div className="import-tips">
          <div><strong>{t('章節與小節')}</strong><code>##</code> {t('標題成為章節、')}<code>###</code> {t('成為劇情節點，內文放進摘要；依順序連線，章與章首尾相接。只有一層標題時，每個標題各成一個節點。')}</div>
          <div><strong>{t('登場角色')}</strong>{t('「本節登場角色」會連到同名角色卡，括號備註（如「通訊」）保留在開發備註；找不到的角色可在預覽時一併建立。')}</div>
          <div><strong>{t('戰鬥與其他欄位')}</strong>{t('寫了「戰鬥敵人」或「（戰鬥）」的小節後面會自動接一個戰鬥節點；「時間」「地點」會填入節點，其他粗體欄位放進開發備註。')}</div>
        </div>}
      </div> : <div className="import-body">
        <div className="import-summary">
          <span>{t('偵測為')} <strong>{FORMAT_LABELS[plan.format]}</strong>{t('：將建立')} <strong>{included.length}</strong> {t('個章節、')}<strong>{nodeCount}</strong> {t('個節點、')}<strong>{edgeCount}</strong> {t('條連線')}{referenceCount > 0 && <>{t('（其中 {count} 條虛線關聯）', { count: referenceCount })}</>}</span>
          <button disabled={Boolean(busy)} onClick={() => setPlan(null)}><ArrowLeft size={11} />{t('修改原始內容')}</button>
        </div>
        {(plan.format === 'outline' || includedNames.size > 0) && <div className="import-options">
          {included.length > 1 && <label><input type="checkbox" checked={plan.connect_chapters} onChange={(event) => updatePlan({ connect_chapters: event.target.checked })} /><span><strong>{t('章節之間首尾相接')}</strong><small>{t('上一章最後一個節點連到下一章第一個節點')}</small></span></label>}
          {includedNames.size > 0 && <label><input type="checkbox" disabled={!missingCharacters.length} checked={Boolean(plan.create_missing_characters) && missingCharacters.length > 0} onChange={(event) => updatePlan({ create_missing_characters: event.target.checked })} /><span>
            <strong>{missingCharacters.length ? t('為 {count} 位新角色建立角色卡', { count: missingCharacters.length }) : t('所有登場角色都已有角色卡')}</strong>
            <small>{plan.matched_character_count > 0 && t('{count} 位已連到現有角色卡。', { count: plan.matched_character_count })}{missingCharacters.length > 0 && t('新角色：{names}', { names: missingCharacters.join(listSeparator) })}{missingCharacters.length > 0 && !plan.create_missing_characters && t('（不建立時只保留名稱文字）')}</small>
          </span></label>}
          {plan.missing_locations.length > 0 && <p className="import-option-note">{t('找不到地點資料卡：{names}。這些地點會以文字保留，之後可在地點頁建立並重新選取。', { names: plan.missing_locations.join(listSeparator) })}</p>}
        </div>}
        {plan.warnings.length > 0 && <ul className="import-warnings">{plan.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>}
        {plan.diagrams.map((diagram, index) => <article key={diagram.index} className={`import-diagram ${diagram.include ? '' : 'excluded'}`}>
          <header>
            <input type="checkbox" aria-label={t('匯入 {title}', { title: diagram.title })} checked={diagram.include} onChange={(event) => updateDiagram(index, { include: event.target.checked })} />
            <input type="text" aria-label={t('章節名稱')} value={diagram.title} onChange={(event) => updateDiagram(index, { title: event.target.value })} />
            <span>{t('{nodes} 節點 · {edges} 連線', { nodes: diagram.nodes.length, edges: diagram.edges.length })} · {diagram.direction === 'RIGHT' ? t('左→右') : t('上→下')}</span>
            <button onClick={() => toggleExpanded(index)}>{expanded.has(index) ? t('收合') : t('檢查節點')}</button>
          </header>
          {expanded.has(index) && <div className="import-node-list">{diagram.nodes.map((node) => <div className="import-node-row" key={node.key}>
            <code title={node.key}>{node.key}</code>
            <div><strong>{node.title}</strong><small title={nodeDetail(diagram, node)}>{nodeDetail(diagram, node)}</small></div>
            <select aria-label={t('{title} 的節點類型', { title: node.title })} value={node.node_type} disabled={!diagram.include} onChange={(event) => updateNodeType(index, node.key, event.target.value as StoryNodeType)}>{STORY_NODE_TYPE_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.prefix}　{option.label}</option>)}</select>
          </div>)}</div>}
          {diagram.warnings.length > 0 && <ul className="import-warnings">{diagram.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>}
        </article>)}
        <div className="import-safety"><ShieldCheck size={16} /><span>{t('匯入前會自動建立「匯入前保護」備份；新內容一律放在新章節，不會修改既有節點。不滿意時可在備份中心一鍵復原。')}</span></div>
      </div>}

      {error && <div className="project-error" role="alert">{error}</div>}
      <footer>
        <button className="button" onClick={onClose} disabled={Boolean(busy)}>{t('取消')}</button>
        {!plan
          ? <button className="button primary" disabled={busy === 'preview' || !text.trim()} onClick={() => void preview()}>{busy === 'preview' ? <LoaderCircle className="spin" size={16} /> : <Sparkles size={16} />}{busy === 'preview' ? t('解析中…') : t('解析並預覽')}</button>
          : <button className="button primary" disabled={busy === 'import' || !nodeCount} onClick={() => void runImport()}>{busy === 'import' ? <LoaderCircle className="spin" size={16} /> : <CheckCircle2 size={16} />}{busy === 'import' ? t('正在建立路線圖…') : t('匯入 {count} 個節點', { count: nodeCount })}</button>}
      </footer>
    </section>
  </div>
}
