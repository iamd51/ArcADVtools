import { useCallback, useEffect, useMemo, useState } from 'react'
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
import { Check, Copy, Focus, GitBranch, Hand, Layers3, ListFilter, LockKeyhole, Maximize2, MousePointer2, Plus, RotateCcw, Scan } from 'lucide-react'
import { getStoryNodeType, STORY_NODE_TYPE_OPTIONS } from '../nodeTypes'
import { useStoryStore } from '../store'
import type { GraphDensity, ProjectGraph, StoryNodeViewData } from '../types'
import { storyNodeTypes } from './StoryNodes'
import '@xyflow/react/dist/style.css'

type RouteDirection = 'downstream' | 'upstream' | 'connected'

const ROUTE_DIRECTION_LABELS: Record<RouteDirection, string> = {
  downstream: '起點與後續',
  upstream: '起點與前置',
  connected: '前後所有關聯',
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
  const [openMenu, setOpenMenu] = useState<'density' | 'filter' | null>(null)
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
    setNodes(filteredGraphNodes.map((node) => ({
      id: node.id,
      type: node.node_type,
      position: { x: node.position_x, y: node.position_y },
      data: { ...node, view_density: density },
      selected: node.id === selectedNodeId,
    })))
    setEdges(graph.edges.filter((edge) => visibleIds.has(edge.source_node_id) && visibleIds.has(edge.target_node_id)).map((edge) => ({
      id: edge.id,
      source: edge.source_node_id,
      target: edge.target_node_id,
      label: edge.label,
      selected: edge.id === selectedEdgeId,
      type: edge.edge_type === 'condition' ? 'smoothstep' : 'default',
      animated: edge.edge_type === 'condition',
      style: { stroke: edge.edge_type === 'condition' ? '#64748b' : '#4b5563', strokeWidth: 1.5, strokeDasharray: edge.edge_type === 'condition' ? '5 5' : undefined },
      markerEnd: { type: MarkerType.ArrowClosed, width: 15, height: 15, color: '#4b5563' },
      labelStyle: { fill: '#334155', fontSize: 12, fontWeight: 600 },
      labelBgStyle: { fill: '#ffffff', fillOpacity: 0.92 },
    })))
  }, [density, filteredGraphNodes, graph, selectedEdgeId, selectedNodeId])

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
    <section className="canvas-shell" aria-label="劇情路線圖">
      <div className="canvas-toolbar">
        <button className={`tool-button ${mode === 'pan' ? 'active' : ''}`} title="拖曳畫布" onClick={() => setMode('pan')}><Hand size={17} /></button>
        <button className={`tool-button ${mode === 'select' ? 'active' : ''}`} title="選取節點與連線" onClick={() => setMode('select')}><MousePointer2 size={17} /></button>
        <span className="toolbar-divider" />
        <button className="tool-button" title="新增場景" onClick={() => void addNode('scene', 470, 270)}><Plus size={17} /></button>
        <button className={`tool-button ${locked ? 'active' : ''}`} title="鎖定位置" onClick={() => setLocked((value) => !value)}><LockKeyhole size={16} /></button>
        <button className={`tool-button ${mode === 'box' ? 'active' : ''}`} title="框選多個節點" onClick={() => setMode('box')}><Scan size={17} /></button>
        <button className="tool-button" title="聚焦選取" disabled={!selectedNodeId && !selectedEdgeId} onClick={focusSelected}><Focus size={17} /></button>
        <button className="tool-button" title="複製節點（Ctrl+D）" disabled={!selectedNodeId} onClick={() => void duplicateSelected()}><Copy size={16} /></button>
        <button className="tool-button" title="在完整頁面編輯節點" disabled={!selectedNodeId} onClick={() => openNodePage()}><Maximize2 size={16} /></button>
        <span className="toolbar-divider" />
        <div className="canvas-tool-menu">
          <button className={`tool-button ${openMenu === 'density' ? 'active' : ''}`} title="節點顯示密度" onClick={() => setOpenMenu((value) => value === 'density' ? null : 'density')}><Layers3 size={16} /></button>
          {openMenu === 'density' && <div className="canvas-popover density-popover"><strong>節點顯示密度</strong>{([
            ['rich', '縮圖＋摘要', '顯示完整節點資訊'],
            ['text', '純文字', '隱藏封面，保留摘要'],
            ['compact', '緊湊', '只顯示編號與標題'],
          ] as const).map(([value, label, description]) => <button key={value} className={density === value ? 'active' : ''} onClick={() => { setDensity(value); setOpenMenu(null) }}><span>{density === value && <Check size={13} />}</span><div><b>{label}</b><small>{description}</small></div></button>)}</div>}
        </div>
        <div className="canvas-tool-menu">
          <button aria-label="篩選路線圖" className={`tool-button ${openMenu === 'filter' || activeFilterCount ? 'active' : ''}`} title="篩選路線圖" onClick={() => setOpenMenu((value) => value === 'filter' ? null : 'filter')}><ListFilter size={16} />{activeFilterCount > 0 && <i>{activeFilterCount}</i>}</button>
          {openMenu === 'filter' && <div className="canvas-popover filter-popover">
            <header><strong>篩選路線圖</strong><button disabled={!activeFilterCount} onClick={resetFilters}><RotateCcw size={12} />重設</button></header>
            <label>章節<select aria-label="章節篩選" value={chapterFilter} onChange={(event) => setChapterFilter(event.target.value)}><option value="all">全部章節</option>{graph?.chapters.map((chapter) => <option key={chapter.id} value={chapter.id}>{chapter.title}</option>)}</select></label>
            <label>節點類型<select aria-label="節點類型篩選" value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)}><option value="all">全部類型</option>{STORY_NODE_TYPE_OPTIONS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}{graph?.nodes.some((node) => node.node_type === 'info') && <option value="info">舊版資訊</option>}</select></label>
            <label>狀態<select aria-label="狀態篩選" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="all">全部狀態</option><option value="draft">草稿</option><option value="in_progress">進行中</option><option value="review">待確認</option><option value="final">已定稿</option></select></label>
            <label>登場角色<select aria-label="登場角色篩選" value={characterFilter} onChange={(event) => setCharacterFilter(event.target.value)}><option value="all">全部角色</option>{characterOptions.map((name) => <option key={name} value={name}>{name}</option>)}</select></label>
            <div className="route-filter-divider"><GitBranch size={12} /><strong>路線聚焦</strong></div>
            <label>起始節點<select aria-label="路線起始節點" value={routeOriginId} onChange={(event) => setRouteOriginId(event.target.value)}><option value="">不限起點</option>{graph?.nodes.map((node) => <option key={node.id} value={node.id}>{node.readable_id}　{node.title}</option>)}</select></label>
            {selectedGraphNode && selectedGraphNode.id !== routeOriginId && <button className="use-selected-origin" onClick={() => setRouteOriginId(selectedGraphNode.id)}><Focus size={12} />以目前節點 {selectedGraphNode.readable_id} 為起點</button>}
            <label>顯示方向<select aria-label="路線顯示方向" disabled={!routeOriginId} value={routeDirection} onChange={(event) => setRouteDirection(event.target.value as RouteDirection)}>{Object.entries(ROUTE_DIRECTION_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
            <label className="cover-filter"><input type="checkbox" checked={coverOnly} onChange={(event) => setCoverOnly(event.target.checked)} />只顯示有封面的節點</label>
            <footer><span>顯示 <b>{filteredGraphNodes.length}</b> / {graph?.nodes.length ?? 0} 個節點{routeOriginId && <> · {ROUTE_DIRECTION_LABELS[routeDirection]}</>}</span><button disabled={!filteredGraphNodes.length} onClick={fitFilteredNodes}><Focus size={11} />聚焦結果</button></footer>
          </div>}
        </div>
      </div>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={storyNodeTypes}
        onNodesChange={onNodesChange}
        onInit={setFlowInstance}
        onNodeClick={(_, node) => { if (mode !== 'pan') selectNode(node.id) }}
        onNodeDoubleClick={(_, node) => openNodePage(node.id)}
        onEdgeClick={(_, edge) => { if (mode !== 'pan') selectEdge(edge.id) }}
        onPaneClick={() => { selectNode(null); setOpenMenu(null) }}
        onNodeDragStop={(_, node) => moveNode(node.id, node.position.x, node.position.y)}
        onConnect={onConnect}
        nodesDraggable={!locked && mode !== 'pan'}
        nodesConnectable={!locked && mode !== 'pan'}
        elementsSelectable={mode !== 'pan'}
        panOnDrag={mode === 'pan'}
        selectionOnDrag={mode === 'box'}
        selectionMode={SelectionMode.Partial}
        onMoveEnd={(_, viewport) => setCanvasViewport(viewport)}
        defaultViewport={canvasViewport ?? { x: 0, y: 0, zoom: 1 }}
        fitView={!canvasViewport}
        fitViewOptions={{ padding: 0.06, minZoom: 0.6, maxZoom: 1 }}
        zoomOnDoubleClick={false}
        minZoom={0.35}
        maxZoom={1.6}
        proOptions={proOptions}
        deleteKeyCode={null}
      >
        <Background variant={BackgroundVariant.Lines} gap={24} size={1} color="#e9eef5" />
        <Controls position="top-left" showInteractive={false} />
        <MiniMap position="bottom-right" nodeColor={nodeColor} maskColor="rgba(244,247,251,.75)" pannable zoomable />
      </ReactFlow>
      {graph && !filteredGraphNodes.length && <div className="canvas-filter-empty"><ListFilter size={24} /><strong>沒有符合條件的節點</strong><span>調整篩選條件，或重設為顯示全部。</span><button onClick={resetFilters}>重設篩選</button></div>}
    </section>
  )
}
