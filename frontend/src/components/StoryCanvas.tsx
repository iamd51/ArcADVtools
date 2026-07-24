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
import { Check, Copy, Focus, Hand, Layers3, ListFilter, LockKeyhole, Maximize2, MousePointer2, Plus, RotateCcw, Scan } from 'lucide-react'
import { getStoryNodeType, STORY_NODE_TYPE_OPTIONS } from '../nodeTypes'
import { useStoryStore } from '../store'
import type { GraphDensity, StoryNodeViewData } from '../types'
import { storyNodeTypes } from './StoryNodes'
import '@xyflow/react/dist/style.css'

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
  const [coverOnly, setCoverOnly] = useState(false)
  const [openMenu, setOpenMenu] = useState<'density' | 'filter' | null>(null)
  const [flowInstance, setFlowInstance] = useState<ReactFlowInstance<Node<StoryNodeViewData>, Edge> | null>(null)

  const filteredGraphNodes = useMemo(() => graph?.nodes.filter((node) => (
    (chapterFilter === 'all' || node.chapter_id === chapterFilter)
    && (typeFilter === 'all' || node.node_type === typeFilter)
    && (statusFilter === 'all' || node.status === statusFilter)
    && (!coverOnly || Boolean(node.cover_url))
  )) ?? [], [chapterFilter, coverOnly, graph, statusFilter, typeFilter])

  const activeFilterCount = [chapterFilter !== 'all', typeFilter !== 'all', statusFilter !== 'all', coverOnly].filter(Boolean).length

  useEffect(() => { localStorage.setItem('story-planner-density', density) }, [density])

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
    setCoverOnly(false)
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
          <button className={`tool-button ${openMenu === 'filter' || activeFilterCount ? 'active' : ''}`} title="篩選路線圖" onClick={() => setOpenMenu((value) => value === 'filter' ? null : 'filter')}><ListFilter size={16} />{activeFilterCount > 0 && <i>{activeFilterCount}</i>}</button>
          {openMenu === 'filter' && <div className="canvas-popover filter-popover"><header><strong>篩選路線圖</strong><button disabled={!activeFilterCount} onClick={resetFilters}><RotateCcw size={12} />重設</button></header><label>章節<select value={chapterFilter} onChange={(event) => setChapterFilter(event.target.value)}><option value="all">全部章節</option>{graph?.chapters.map((chapter) => <option key={chapter.id} value={chapter.id}>{chapter.title}</option>)}</select></label><label>節點類型<select value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)}><option value="all">全部類型</option>{STORY_NODE_TYPE_OPTIONS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}{graph?.nodes.some((node) => node.node_type === 'info') && <option value="info">舊版資訊</option>}</select></label><label>狀態<select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="all">全部狀態</option><option value="draft">草稿</option><option value="in_progress">進行中</option><option value="review">待確認</option><option value="final">已定稿</option></select></label><label className="cover-filter"><input type="checkbox" checked={coverOnly} onChange={(event) => setCoverOnly(event.target.checked)} />只顯示有封面的節點</label><footer>顯示 {filteredGraphNodes.length} / {graph?.nodes.length ?? 0} 個節點</footer></div>}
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
