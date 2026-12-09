import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import {
  addEdge as addFlowEdge,
  applyNodeChanges,
  Background,
  BackgroundVariant,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  SelectionMode,
  type Connection,
  type Edge,
  type Node,
  type NodeChange,
  type ReactFlowInstance,
} from '@xyflow/react'
import { Check, Copy, Focus, GitBranch, Hand, Layers3, ListFilter, LoaderCircle, LockKeyhole, Maximize2, MousePointer2, Network, Play, Plus, RotateCcw, Scan, Undo2 } from 'lucide-react'
import { buildPlaythroughModel, choose as choosePath, defaultStartNodeId, getChoices, startPlaythrough, stepBack, type PlaythroughSession } from '../playthrough'
import { PlaythroughPanel } from './PlaythroughPanel'
import { computeLayout, estimateNodeSize, type LayoutDirection, type LayoutPosition } from '../autoLayout'
import { getStoryNodeType, STORY_NODE_TYPE_OPTIONS } from '../nodeTypes'
import { useStoryStore } from '../store'
import type { GraphDensity, ProjectGraph, StoryNodeViewData } from '../types'
import { storyNodeTypes } from './StoryNodes'
import '@xyflow/react/dist/style.css'
import { t } from '../i18n'

type RouteDirection = 'downstream' | 'upstream' | 'connected'

const LAYOUT_DIRECTION_KEY = 'story-planner-layout-direction'
// Must keep a stable identity: React Flow copies this prop into the same store field that queued
// fitView() calls use, so a fresh object on every render would overwrite a pending focus request.
const INITIAL_FIT_OPTIONS = { padding: 0.06, minZoom: 0.6, maxZoom: 1 }

function readLayoutDirection(): LayoutDirection {
  try { return localStorage.getItem(LAYOUT_DIRECTION_KEY) === 'DOWN' ? 'DOWN' : 'RIGHT' } catch { return 'RIGHT' }
}

function edgeAppearance(edgeType: string) {
  if (edgeType === 'reference') return { type: 'default', animated: false, stroke: '#a3adbb', dash: '3 5' }
  if (edgeType === 'condition') return { type: 'smoothstep', animated: true, stroke: '#64748b', dash: '5 5' }
  if (edgeType === 'choice') return { type: 'smoothstep', animated: false, stroke: '#b7791f', dash: undefined }
  return { type: 'default', animated: false, stroke: '#4b5563', dash: undefined }
}

const ROUTE_DIRECTION_LABELS: Record<RouteDirection, string> = {
  downstream: t('起點與後續'),
  upstream: t('起點與前置'),
  connected: t('前後所有關聯'),
}

function splitCharacterNames(value: string) {
  return value.split(/[、,，;；\n]+/).map((name) => name.trim()).filter(Boolean)
}

function collectRouteNodeIds(graph: ProjectGraph, startNodeId: string, direction: RouteDirection) {
  const adjacent = new Map<string, Set<string>>()
  const connect = (source: string, target: string) => {
    const targets = adjacent.get(source) ?? new Set<string>()
    targets.add(target)
    adjacent.set(source, targets)
  }

  for (const edge of graph.edges) {
    if (direction !== 'upstream') connect(edge.source_node_id, edge.target_node_id)
    if (direction !== 'downstream') connect(edge.target_node_id, edge.source_node_id)
  }

  const visited = new Set([startNodeId])
  const pending = [startNodeId]
  for (let index = 0; index < pending.length; index += 1) {
    const current = pending[index]
    for (const next of adjacent.get(current) ?? []) {
      if (visited.has(next)) continue
      visited.add(next)
      pending.push(next)
    }
  }
  return visited
}

export function StoryCanvas() {
  const graph = useStoryStore((state) => state.graph)
  const selectedNodeId = useStoryStore((state) => state.selectedNodeId)
  const selectedEdgeId = useStoryStore((state) => state.selectedEdgeId)
  const selectNode = useStoryStore((state) => state.selectNode)
  const selectEdge = useStoryStore((state) => state.selectEdge)
  const moveNode = useStoryStore((state) => state.moveNode)
  const addEdge = useStoryStore((state) => state.addEdge)
  const addNode = useStoryStore((state) => state.addNode)
  const duplicateSelected = useStoryStore((state) => state.duplicateSelected)
  const openNodePage = useStoryStore((state) => state.openNodePage)
  const canvasViewport = useStoryStore((state) => state.canvasViewport)
  const setCanvasViewport = useStoryStore((state) => state.setCanvasViewport)
  const [nodes, setNodes] = useState<Node<StoryNodeViewData>[]>([])
  const [edges, setEdges] = useState<Edge[]>([])
  const [locked, setLocked] = useState(false)
  const [mode, setMode] = useState<'pan' | 'select' | 'box'>('pan')
  const [density, setDensity] = useState<GraphDensity>(() => (localStorage.getItem('story-planner-density') as GraphDensity) || 'rich')
  const [chapterFilter, setChapterFilter] = useState('all')
  const [typeFilter, setTypeFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')
  const [characterFilter, setCharacterFilter] = useState('all')
  const [routeOriginId, setRouteOriginId] = useState('')
  const [routeDirection, setRouteDirection] = useState<RouteDirection>('downstream')
  const [coverOnly, setCoverOnly] = useState(false)
  const [openMenu, setOpenMenu] = useState<'density' | 'filter' | 'layout' | null>(null)
  const [layoutDirection, setLayoutDirection] = useState<LayoutDirection>(readLayoutDirection)
  const [layoutByChapter, setLayoutByChapter] = useState(false)
  const [layoutBusy, setLayoutBusy] = useState(false)
  const [layoutUndo, setLayoutUndo] = useState<Map<string, LayoutPosition> | null>(null)
  const [layoutError, setLayoutError] = useState('')
  const applyNodePositions = useStoryStore((state) => state.applyNodePositions)
  const canvasFocusRequest = useStoryStore((state) => state.canvasFocusRequest)
  const requestCanvasFocus = useStoryStore((state) => state.requestCanvasFocus)
  const [pendingFit, setPendingFit] = useState(false)
  const [playSession, setPlaySession] = useState<PlaythroughSession | null>(null)
  const [playStartId, setPlayStartId] = useState('')
  const [ignoreConditions, setIgnoreConditions] = useState(false)
  const playing = Boolean(playSession)
  const playModel = useMemo(() => graph ? buildPlaythroughModel(graph) : null, [graph])
  const playChoices = useMemo(() => playModel && playSession ? getChoices(playModel, playSession) : [], [playModel, playSession])
  const shellRef = useRef<HTMLElement>(null)
  // Only fit on first mount; later fits are explicit, so a reload of the graph cannot override a requested focus.
  const [initialFit] = useState(() => !canvasViewport)
  const toolbarRef = useRef<HTMLDivElement>(null)
  const [flowInstance, setFlowInstance] = useState<ReactFlowInstance<Node<StoryNodeViewData>, Edge> | null>(null)

  const characterOptions = useMemo(() => {
    if (!graph) return []
    const names = new Set(graph.characters.map((character) => character.name.trim()).filter(Boolean))
    graph.nodes.forEach((node) => splitCharacterNames(node.characters).forEach((name) => names.add(name)))
    return [...names].sort((left, right) => left.localeCompare(right, 'zh-Hant'))
  }, [graph])

  const routeNodeIds = useMemo(() => {
    if (!graph || !routeOriginId || !graph.nodes.some((node) => node.id === routeOriginId)) return null
    return collectRouteNodeIds(graph, routeOriginId, routeDirection)
  }, [graph, routeDirection, routeOriginId])

  const filteredGraphNodes = useMemo(() => graph?.nodes.filter((node) => (
    (chapterFilter === 'all' || node.chapter_id === chapterFilter)
    && (typeFilter === 'all' || node.node_type === typeFilter)
    && (statusFilter === 'all' || node.status === statusFilter)
    && (characterFilter === 'all' || splitCharacterNames(node.characters).includes(characterFilter))
    && (!routeNodeIds || routeNodeIds.has(node.id))
    && (!coverOnly || Boolean(node.cover_url))
  )) ?? [], [chapterFilter, characterFilter, coverOnly, graph, routeNodeIds, statusFilter, typeFilter])

  const activeFilterCount = [chapterFilter !== 'all', typeFilter !== 'all', statusFilter !== 'all', characterFilter !== 'all', Boolean(routeOriginId), coverOnly].filter(Boolean).length
  const selectedGraphNode = graph?.nodes.find((node) => node.id === selectedNodeId)

  useEffect(() => { localStorage.setItem('story-planner-density', density) }, [density])

  useEffect(() => {
    if (routeOriginId && graph && !graph.nodes.some((node) => node.id === routeOriginId)) setRouteOriginId('')
  }, [graph, routeOriginId])

  useEffect(() => {
    if (!graph) return
    const visibleIds = new Set(filteredGraphNodes.map((node) => node.id))
    const visitedNodes = new Set(playSession?.path.map((step) => step.nodeId))
    const visitedEdges = new Set(playSession?.path.map((step) => step.edgeId).filter(Boolean))
    const optionTargets = new Set(playChoices.filter((choice) => choice.available || ignoreConditions).map((choice) => choice.edge.target_node_id))
    const optionEdges = new Set(playChoices.filter((choice) => choice.available || ignoreConditions).map((choice) => choice.edge.id))
    const playClass = (id: string) => !playSession ? undefined
      : id === playSession.nodeId ? 'play-current'
        : optionTargets.has(id) ? 'play-option'
          : visitedNodes.has(id) ? 'play-visited' : 'play-dim'
    setNodes(filteredGraphNodes.map((node) => ({
      id: node.id,
      type: node.node_type,
      position: { x: node.position_x, y: node.position_y },
      data: { ...node, view_density: density },
      selected: !playSession && node.id === selectedNodeId,
      className: playClass(node.id),
    })))
    setEdges(graph.edges.filter((edge) => visibleIds.has(edge.source_node_id) && visibleIds.has(edge.target_node_id)).map((edge) => {
      const base = edgeAppearance(edge.edge_type)
      const look = !playSession ? base
        : visitedEdges.has(edge.id) ? { ...base, stroke: '#176fe5', animated: false, dash: undefined }
          : optionEdges.has(edge.id) ? { ...base, stroke: '#e08a00', animated: true }
            : { ...base, stroke: '#cbd3dd', animated: false }
      return {
        id: edge.id,
        source: edge.source_node_id,
        target: edge.target_node_id,
        label: edge.label,
        selected: edge.id === selectedEdgeId,
        type: look.type,
        animated: look.animated,
        style: { stroke: look.stroke, strokeWidth: playSession && (visitedEdges.has(edge.id) || optionEdges.has(edge.id)) ? 3 : 1.5, strokeDasharray: look.dash, opacity: playSession && !visitedEdges.has(edge.id) && !optionEdges.has(edge.id) ? 0.45 : 1 },
        className: playSession ? (visitedEdges.has(edge.id) ? 'play-edge-visited' : optionEdges.has(edge.id) ? 'play-edge-option' : 'play-edge-dim') : undefined,
        markerEnd: { type: MarkerType.ArrowClosed, width: 15, height: 15, color: look.stroke },
        labelStyle: { fill: '#334155', fontSize: 12, fontWeight: 600 },
        labelBgStyle: { fill: '#ffffff', fillOpacity: 0.92 },
      }
    }))
  }, [density, filteredGraphNodes, graph, ignoreConditions, playChoices, playSession, selectedEdgeId, selectedNodeId])

  // Keep React Flow's zoom controls just right of the toolbar at every interface font size.
  useLayoutEffect(() => {
    const shell = shellRef.current
    const toolbar = toolbarRef.current
    if (!shell || !toolbar) return
    const update = () => shell.style.setProperty('--canvas-controls-offset', `${toolbar.offsetLeft + toolbar.offsetWidth + 8}px`)
    update()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(update)
    observer.observe(toolbar)
    return () => observer.disconnect()
  }, [])

  // Fit the view once React Flow has rendered and measured the target cards.
  useEffect(() => {
    if (!flowInstance || (!canvasFocusRequest && !pendingFit)) return
    const wanted = canvasFocusRequest ? new Set(canvasFocusRequest) : null
    const targetIds = nodes.filter((node) => !wanted || wanted.has(node.id)).map((node) => node.id)
    if (!targetIds.length) return
    let frame = 0
    let attempts = 0
    const tryFit = () => {
      attempts += 1
      const ready = targetIds.every((id) => flowInstance.getInternalNode(id)?.measured?.width)
      if (!ready && attempts < 90) { frame = requestAnimationFrame(tryFit); return }
      void flowInstance.fitView({ nodes: targetIds.map((id) => ({ id })), padding: wanted ? 0.12 : 0.08, minZoom: 0.2, maxZoom: 1, duration: 400 })
      if (wanted) requestCanvasFocus(null)
      else setPendingFit(false)
    }
    frame = requestAnimationFrame(tryFit)
    return () => cancelAnimationFrame(frame)
  }, [canvasFocusRequest, flowInstance, nodes, pendingFit, requestCanvasFocus])

  const onNodesChange = useCallback((changes: NodeChange<Node<StoryNodeViewData>>[]) => {
    setNodes((current) => applyNodeChanges(changes, current))
  }, [])

  const onConnect = useCallback((connection: Connection) => {
    if (!connection.source || !connection.target || connection.source === connection.target) return
    setEdges((current) => addFlowEdge(connection, current))
    void addEdge(connection.source, connection.target)
  }, [addEdge])

  const nodeColor = useCallback((node: Node<StoryNodeViewData>) => {
    return node.data.status === 'final' && node.data.node_type === 'scene' ? '#22c55e' : getStoryNodeType(node.data.node_type).color
  }, [])

  const proOptions = useMemo(() => ({ hideAttribution: true }), [])

  // --- Playthrough -----------------------------------------------------------------------------
  const focusPlayStep = useCallback((session: PlaythroughSession) => {
    if (!flowInstance || !playModel) return
    const ids = [session.nodeId, ...getChoices(playModel, session).map((choice) => choice.edge.target_node_id)]
    // Wait two frames so the collapsed bottom editor has resized the canvas before fitting.
    requestAnimationFrame(() => requestAnimationFrame(() => {
      const shell = shellRef.current?.getBoundingClientRect()
      const reserve = shell && window.innerWidth > 760 ? 322 : 0
      const bounds = flowInstance.getNodesBounds(ids)
      if (!bounds.width) return
      // Keep a readable minimum area, and leave room on the right for the playthrough panel.
      const width = Math.max(bounds.width, 560)
      const height = Math.max(bounds.height, 300)
      const x = bounds.x - (width - bounds.width) / 2
      const y = bounds.y - (height - bounds.height) / 2
      const widen = shell && reserve ? shell.width / Math.max(220, shell.width - reserve) : 1
      void flowInstance.fitBounds({ x, y, width: width * widen, height }, { padding: 0.12, duration: 550 })
    }))
  }, [flowInstance, playModel])

  const goToStep = useCallback((session: PlaythroughSession | null) => {
    if (!session) return
    setPlaySession(session)
    selectNode(session.nodeId)
    focusPlayStep(session)
  }, [focusPlayStep, selectNode])

  const startPlay = useCallback((startId?: string) => {
    if (!playModel) return
    const id = startId && playModel.nodes.has(startId) ? startId : defaultStartNodeId(playModel)
    const session = startPlaythrough(playModel, id)
    if (!session) return
    resetFilters()
    setOpenMenu(null)
    setPlayStartId(session.nodeId)
    goToStep(session)
  // resetFilters only touches local state setters.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [goToStep, playModel])

  const choosePlayEdge = useCallback((edgeId: string) => {
    if (!playModel || !playSession) return
    const next = choosePath(playModel, playSession, edgeId, { ignoreConditions })
    if (next !== playSession) goToStep(next)
  }, [goToStep, ignoreConditions, playModel, playSession])

  const exitPlay = useCallback(() => {
    setPlaySession(null)
    setPendingFit(true)
  }, [])

  useEffect(() => {
    window.dispatchEvent(new CustomEvent('arcadvtools:playthrough', { detail: { active: playing } }))
  }, [playing])

  // Leave play mode if the current node disappears (for example after switching projects).
  useEffect(() => {
    if (playSession && playModel && !playModel.nodes.has(playSession.nodeId)) setPlaySession(null)
  }, [playModel, playSession])

  const resetFilters = () => {
    setChapterFilter('all')
    setTypeFilter('all')
    setStatusFilter('all')
    setCharacterFilter('all')
    setRouteOriginId('')
    setRouteDirection('downstream')
    setCoverOnly(false)
  }

  const fitFilteredNodes = () => {
    if (!flowInstance || !nodes.length) return
    void flowInstance.fitView({ nodes, padding: 0.16, minZoom: 0.45, maxZoom: 1.05, duration: 350 })
    setOpenMenu(null)
  }

  const runAutoLayout = async () => {
    if (!graph || !filteredGraphNodes.length || layoutBusy) return
    setLayoutBusy(true)
    setLayoutError('')
    try {
      const chapterOrder = new Map(graph.chapters.map((chapter) => [chapter.id, chapter.sort_order]))
      const targets = [...filteredGraphNodes].sort((left, right) => (chapterOrder.get(left.chapter_id) ?? 0) - (chapterOrder.get(right.chapter_id) ?? 0))
      const previous = new Map(targets.map((node) => [node.id, { x: node.position_x, y: node.position_y }]))
      const origin = {
        x: Math.min(...targets.map((node) => node.position_x)),
        y: Math.min(...targets.map((node) => node.position_y)),
      }
      const positions = await computeLayout(
        targets.map((node) => {
          const size = flowInstance?.getInternalNode(node.id)?.measured
          return {
            id: node.id,
            group: layoutByChapter ? node.chapter_id : undefined,
            size: size?.width && size?.height ? { width: size.width, height: size.height } : estimateNodeSize(node.node_type, density, Boolean(node.cover_url)),
          }
        }),
        graph.edges.map((edge) => ({ source: edge.source_node_id, target: edge.target_node_id })),
        { direction: layoutDirection, origin },
      )
      if (await applyNodePositions(positions)) {
        setLayoutUndo(previous)
        setOpenMenu(null)
        setPendingFit(true)
      } else {
        setLayoutError(t('排版結果無法儲存，請稍後再試。'))
      }
    } catch {
      setLayoutError(t('自動排版失敗，節點位置沒有變更。'))
    } finally {
      setLayoutBusy(false)
    }
  }

  const undoAutoLayout = async () => {
    if (!layoutUndo || layoutBusy) return
    setLayoutBusy(true)
    const ok = await applyNodePositions(layoutUndo)
    setLayoutBusy(false)
    if (ok) {
      setLayoutUndo(null)
      setPendingFit(true)
    }
  }

  const chooseLayoutDirection = (value: LayoutDirection) => {
    setLayoutDirection(value)
    try { localStorage.setItem(LAYOUT_DIRECTION_KEY, value) } catch { /* Storage can be unavailable. */ }
  }

  const focusSelected = () => {
    if (!flowInstance) return
    const edge = graph?.edges.find((item) => item.id === selectedEdgeId)
    if (edge) {
      const connected = nodes.filter((node) => node.id === edge.source_node_id || node.id === edge.target_node_id)
      void flowInstance.fitView({ nodes: connected, padding: 0.45, maxZoom: 1.1, duration: 350 })
      return
    }
    if (selectedNodeId) {
      const selected = nodes.find((node) => node.id === selectedNodeId)
      if (selected) void flowInstance.fitView({ nodes: [selected], padding: 0.65, maxZoom: 1.15, duration: 350 })
    }
  }

  return (
    <section ref={shellRef} className={`canvas-shell ${playing ? 'is-playing' : ''}`} aria-label={t('劇情路線圖')}>
      <div ref={toolbarRef} className="canvas-toolbar">
        <button className={`tool-button ${mode === 'pan' ? 'active' : ''}`} title={t('拖曳畫布')} onClick={() => setMode('pan')}><Hand size={17} /></button>
        <button className={`tool-button ${mode === 'select' ? 'active' : ''}`} title={t('選取節點與連線')} onClick={() => setMode('select')}><MousePointer2 size={17} /></button>
        <span className="toolbar-divider" />
        <button aria-label={t('試玩路線')} className={`tool-button play-tool ${playing ? 'active' : ''}`} title={playing ? t('結束試玩') : t('試玩路線：從起點一路選擇分支')} disabled={!graph?.nodes.length} onClick={() => playing ? exitPlay() : startPlay()}><Play size={16} /></button>
        <span className="toolbar-divider" />
        <button className="tool-button" title={t('新增場景')} disabled={playing} onClick={() => void addNode('scene', 470, 270)}><Plus size={17} /></button>
        <button className={`tool-button ${locked ? 'active' : ''}`} title={t('鎖定位置')} onClick={() => setLocked((value) => !value)}><LockKeyhole size={16} /></button>
        <button className={`tool-button ${mode === 'box' ? 'active' : ''}`} title={t('框選多個節點')} onClick={() => setMode('box')}><Scan size={17} /></button>
        <button className="tool-button" title={t('聚焦選取')} disabled={!selectedNodeId && !selectedEdgeId} onClick={focusSelected}><Focus size={17} /></button>
        <button className="tool-button" title={t('複製節點（Ctrl+D）')} disabled={!selectedNodeId} onClick={() => void duplicateSelected()}><Copy size={16} /></button>
        <button className="tool-button" title={t('在完整頁面編輯節點')} disabled={!selectedNodeId} onClick={() => openNodePage()}><Maximize2 size={16} /></button>
        <span className="toolbar-divider" />
        <div className="canvas-tool-menu">
          <button aria-label={t('自動排版')} className={`tool-button ${openMenu === 'layout' ? 'active' : ''}`} title={t('自動排版')} disabled={!graph?.nodes.length} onClick={() => setOpenMenu((value) => value === 'layout' ? null : 'layout')}>{layoutBusy ? <LoaderCircle className="spin" size={16} /> : <Network size={16} />}</button>
          {openMenu === 'layout' && <div className="canvas-popover layout-popover">
            <header><strong>{t('自動排版')}</strong></header>
            <p>{activeFilterCount ? t('依連線方向重新排列目前篩選顯示的 {count} 個節點，分支與匯流會自動對齊。', { count: filteredGraphNodes.length }) : t('依連線方向重新排列全部 {count} 個節點，分支與匯流會自動對齊。', { count: filteredGraphNodes.length })}</p>
            <div className="layout-direction" role="radiogroup" aria-label={t('排版方向')}>
              {([['RIGHT', t('由左到右')], ['DOWN', t('由上到下')]] as const).map(([value, label]) => <button key={value} role="radio" aria-checked={layoutDirection === value} className={layoutDirection === value ? 'active' : ''} onClick={() => chooseLayoutDirection(value)}>{label}</button>)}
            </div>
            <label className="cover-filter"><input type="checkbox" checked={layoutByChapter} onChange={(event) => setLayoutByChapter(event.target.checked)} />{t('依章節分區排列')}</label>
            {locked && <small className="layout-hint">{t('位置已鎖定，請先解除鎖定再排版。')}</small>}
            {layoutError && <small className="layout-hint error" role="alert">{layoutError}</small>}
            <footer>
              <button className="layout-undo" disabled={!layoutUndo || layoutBusy} onClick={() => void undoAutoLayout()}><Undo2 size={12} />{t('復原上次排版')}</button>
              <button className="layout-run" disabled={locked || layoutBusy || !filteredGraphNodes.length} onClick={() => void runAutoLayout()}>{layoutBusy ? <LoaderCircle className="spin" size={12} /> : <Network size={12} />}{t('開始排版')}</button>
            </footer>
          </div>}
        </div>
        <div className="canvas-tool-menu">
          <button className={`tool-button ${openMenu === 'density' ? 'active' : ''}`} title={t('節點顯示密度')} onClick={() => setOpenMenu((value) => value === 'density' ? null : 'density')}><Layers3 size={16} /></button>
          {openMenu === 'density' && <div className="canvas-popover density-popover"><strong>{t('節點顯示密度')}</strong>{([
            ['rich', t('縮圖＋摘要'), t('顯示完整節點資訊')],
            ['text', t('純文字'), t('隱藏封面，保留摘要')],
            ['compact', t('緊湊'), t('只顯示編號與標題')],
          ] as const).map(([value, label, description]) => <button key={value} className={density === value ? 'active' : ''} onClick={() => { setDensity(value); setOpenMenu(null) }}><span>{density === value && <Check size={13} />}</span><div><b>{label}</b><small>{description}</small></div></button>)}</div>}
        </div>
        <div className="canvas-tool-menu">
          <button aria-label={t('篩選路線圖')} className={`tool-button ${openMenu === 'filter' || activeFilterCount ? 'active' : ''}`} title={t('篩選路線圖')} onClick={() => setOpenMenu((value) => value === 'filter' ? null : 'filter')}><ListFilter size={16} />{activeFilterCount > 0 && <i>{activeFilterCount}</i>}</button>
          {openMenu === 'filter' && <div className="canvas-popover filter-popover">
            <header><strong>{t('篩選路線圖')}</strong><button disabled={!activeFilterCount} onClick={resetFilters}><RotateCcw size={12} />{t('重設')}</button></header>
            <label>{t('章節')}<select aria-label={t('章節篩選')} value={chapterFilter} onChange={(event) => setChapterFilter(event.target.value)}><option value="all">{t('全部章節')}</option>{graph?.chapters.map((chapter) => <option key={chapter.id} value={chapter.id}>{chapter.title}</option>)}</select></label>
            <label>{t('節點類型')}<select aria-label={t('節點類型篩選')} value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)}><option value="all">{t('全部類型')}</option>{STORY_NODE_TYPE_OPTIONS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}{graph?.nodes.some((node) => node.node_type === 'info') && <option value="info">{t('舊版資訊')}</option>}</select></label>
            <label>{t('狀態')}<select aria-label={t('狀態篩選')} value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="all">{t('全部狀態')}</option><option value="draft">{t('草稿')}</option><option value="in_progress">{t('進行中')}</option><option value="review">{t('待確認')}</option><option value="final">{t('已定稿')}</option></select></label>
            <label>{t('登場角色')}<select aria-label={t('登場角色篩選')} value={characterFilter} onChange={(event) => setCharacterFilter(event.target.value)}><option value="all">{t('全部角色')}</option>{characterOptions.map((name) => <option key={name} value={name}>{name}</option>)}</select></label>
            <div className="route-filter-divider"><GitBranch size={12} /><strong>{t('路線聚焦')}</strong></div>
            <label>{t('起始節點')}<select aria-label={t('路線起始節點')} value={routeOriginId} onChange={(event) => setRouteOriginId(event.target.value)}><option value="">{t('不限起點')}</option>{graph?.nodes.map((node) => <option key={node.id} value={node.id}>{node.readable_id}　{node.title}</option>)}</select></label>
            {selectedGraphNode && selectedGraphNode.id !== routeOriginId && <button className="use-selected-origin" onClick={() => setRouteOriginId(selectedGraphNode.id)}><Focus size={12} />{t('以目前節點 {id} 為起點', { id: selectedGraphNode.readable_id })}</button>}
            <label>{t('顯示方向')}<select aria-label={t('路線顯示方向')} disabled={!routeOriginId} value={routeDirection} onChange={(event) => setRouteDirection(event.target.value as RouteDirection)}>{Object.entries(ROUTE_DIRECTION_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
            <label className="cover-filter"><input type="checkbox" checked={coverOnly} onChange={(event) => setCoverOnly(event.target.checked)} />{t('只顯示有封面的節點')}</label>
            <footer><span>{t('顯示 {shown} / {total} 個節點', { shown: filteredGraphNodes.length, total: graph?.nodes.length ?? 0 })}{routeOriginId && <> · {ROUTE_DIRECTION_LABELS[routeDirection]}</>}</span><button disabled={!filteredGraphNodes.length} onClick={fitFilteredNodes}><Focus size={11} />{t('聚焦結果')}</button></footer>
          </div>}
        </div>
      </div>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={storyNodeTypes}
        onNodesChange={onNodesChange}
        onInit={setFlowInstance}
        onNodeClick={(_, node) => {
          if (playing) {
            const choice = playChoices.find((item) => item.edge.target_node_id === node.id && (item.available || ignoreConditions))
            if (choice) choosePlayEdge(choice.edge.id)
            return
          }
          if (mode !== 'pan') selectNode(node.id)
        }}
        onNodeDoubleClick={(_, node) => { if (!playing) openNodePage(node.id) }}
        onEdgeClick={(_, edge) => { if (mode !== 'pan') selectEdge(edge.id) }}
        onPaneClick={() => { selectNode(null); setOpenMenu(null) }}
        onNodeDragStop={(_, node) => moveNode(node.id, node.position.x, node.position.y)}
        onConnect={onConnect}
        nodesDraggable={!playing && !locked && mode !== 'pan'}
        nodesConnectable={!playing && !locked && mode !== 'pan'}
        elementsSelectable={!playing && mode !== 'pan'}
        panOnDrag={mode === 'pan'}
        selectionOnDrag={mode === 'box'}
        selectionMode={SelectionMode.Partial}
        onMoveEnd={(_, viewport) => setCanvasViewport(viewport)}
        defaultViewport={canvasViewport ?? { x: 0, y: 0, zoom: 1 }}
        fitView={initialFit}
        fitViewOptions={INITIAL_FIT_OPTIONS}
        zoomOnDoubleClick={false}
        minZoom={0.2}
        maxZoom={1.6}
        proOptions={proOptions}
        deleteKeyCode={null}
      >
        <Background variant={BackgroundVariant.Lines} gap={24} size={1} color="#e9eef5" />
        <Controls position="top-left" showInteractive={false} />
        {!playing && <MiniMap position="bottom-right" nodeColor={nodeColor} maskColor="rgba(244,247,251,.75)" pannable zoomable />}
      </ReactFlow>
      {playing && playModel && playSession && graph && <PlaythroughPanel
        model={playModel}
        session={playSession}
        choices={playChoices}
        nodes={graph.nodes}
        startNodeId={playStartId}
        selectedNodeId={selectedNodeId}
        ignoreConditions={ignoreConditions}
        onIgnoreConditions={setIgnoreConditions}
        onChoose={choosePlayEdge}
        onBack={() => goToStep(stepBack(playSession))}
        onRestart={(startId) => startPlay(startId)}
        onExit={exitPlay}
      />}
      {graph && !filteredGraphNodes.length && <div className="canvas-filter-empty"><ListFilter size={24} /><strong>{t('沒有符合條件的節點')}</strong><span>{t('調整篩選條件，或重設為顯示全部。')}</span><button onClick={resetFilters}>{t('重設篩選')}</button></div>}
    </section>
  )
}
