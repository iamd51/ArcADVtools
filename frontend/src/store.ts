import { create } from 'zustand'
import { createChapter, createCharacter, createEdge, createLocation, createNode, createVariable, duplicateNode as cloneNode, fetchGraph, patchNode, removeChapter, removeCharacter, removeEdge, removeLocation, removeNode, removeVariable, saveNodePositions, saveVariableEffects, updateChapter, updateCharacter, updateEdge as patchEdge, updateLocation, updateVariable, validateProject } from './api'
import { getStoryNodeType } from './nodeTypes'
import type { Chapter, Character, Location, ProjectGraph, StoryEdgeData, StoryNodeData, ValidationIssue, Variable, VariableEffect } from './types'
import { t } from './i18n'

type SaveStatus = 'saved' | 'saving' | 'error'
export type RailSection = '結構' | '素材' | '角色' | '地點' | '變數' | '設定'
export type WorkspaceView = 'canvas' | 'node' | 'revisions'
export type CanvasViewport = { x: number; y: number; zoom: number }

interface StoryState {
  graph: ProjectGraph | null
  selectedNodeId: string | null
  selectedEdgeId: string | null
  workspaceView: WorkspaceView
  nodePageReturnView: 'canvas' | 'revisions'
  revisionTargetId: string | null
  canvasViewport: CanvasViewport | null
  canvasFocusRequest: string[] | null
  copiedNodeId: string | null
  saveStatus: SaveStatus
  issues: ValidationIssue[]
  issuePanelOpen: boolean
  search: string
  activeRail: RailSection
  focusedResourceId: string | null
  load: () => Promise<void>
  selectNode: (id: string | null) => void
  selectEdge: (id: string | null) => void
  openNodePage: (id?: string, revisionId?: string) => void
  closeNodePage: () => void
  openRevisionCenter: () => void
  closeRevisionCenter: () => void
  setCanvasViewport: (viewport: CanvasViewport) => void
  requestCanvasFocus: (nodeIds: string[] | null) => void
  setSearch: (value: string) => void
  openResource: (section: RailSection, id?: string | null) => void
  updateNode: (id: string, updates: Partial<StoryNodeData>) => void
  updateEdge: (id: string, updates: Partial<StoryEdgeData>) => void
  moveNode: (id: string, x: number, y: number) => void
  applyNodePositions: (positions: Map<string, { x: number; y: number }>) => Promise<boolean>
  addNode: (type?: StoryNodeData['node_type'], x?: number, y?: number) => Promise<void>
  copySelected: () => void
  pasteCopied: () => Promise<void>
  duplicateSelected: (sourceId?: string) => Promise<void>
  addEdge: (source: string, target: string) => Promise<void>
  deleteSelected: () => Promise<void>
  addChapter: () => Promise<string | null>
  editChapter: (item: Chapter) => Promise<void>
  deleteChapter: (id: string) => Promise<string | null>
  moveChapter: (id: string, direction: -1 | 1) => Promise<void>
  addCharacter: () => Promise<string | null>
  editCharacter: (item: Character) => Promise<void>
  deleteCharacter: (id: string) => Promise<void>
  addLocation: () => Promise<string | null>
  editLocation: (item: Location) => Promise<void>
  deleteLocation: (id: string) => Promise<void>
  addVariable: () => Promise<string | null>
  editVariable: (item: Variable) => Promise<void>
  deleteVariable: (id: string) => Promise<void>
  updateVariableEffects: (nodeId: string, effects: VariableEffect[]) => void
  forceSave: () => Promise<void>
  flushPendingEdits: () => Promise<void>
  runValidation: () => Promise<void>
  closeIssues: () => void
}

let saveTimer: ReturnType<typeof setTimeout> | undefined
let edgeSaveTimer: ReturnType<typeof setTimeout> | undefined
// The node / edge whose debounced save is still pending, so a targeted flush never rewrites other records.
let pendingNodeId: string | null = null
let pendingEdgeId: string | null = null
const effectSaveTimers = new Map<string, ReturnType<typeof setTimeout>>()
const dirtyEffectNodes = new Set<string>()

function persist(graph: ProjectGraph | null) {
  if (graph) localStorage.setItem('story-planner-graph', JSON.stringify(graph))
}

function refreshResourceUsage(graph: ProjectGraph, nodes = graph.nodes): ProjectGraph {
  const characterUsage = new Map<string, string[]>()
  const locationUsage = new Map<string, string[]>()
  for (const node of nodes) {
    for (const characterId of node.character_ids ?? []) {
      const ids = characterUsage.get(characterId) ?? []
      ids.push(node.id)
      characterUsage.set(characterId, ids)
    }
    if (node.location_id) {
      const ids = locationUsage.get(node.location_id) ?? []
      ids.push(node.id)
      locationUsage.set(node.location_id, ids)
    }
  }
  return {
    ...graph,
    nodes,
    characters: graph.characters.map((item) => ({ ...item, usage_node_ids: characterUsage.get(item.id) ?? [], usage_count: characterUsage.get(item.id)?.length ?? 0 })),
    locations: graph.locations.map((item) => ({ ...item, usage_node_ids: locationUsage.get(item.id) ?? [], usage_count: locationUsage.get(item.id)?.length ?? 0 })),
  }
}

function nextReadableId(nodes: StoryNodeData[], type: StoryNodeData['node_type']) {
  const prefix = getStoryNodeType(type).prefix
  const highest = nodes.reduce((max, node) => {
    const match = node.readable_id.match(new RegExp(`^${prefix}(\\d+)$`, 'i'))
    return match ? Math.max(max, Number(match[1])) : max
  }, 0)
  return `${prefix}${String(highest + 1).padStart(3, '0')}`
}

export const useStoryStore = create<StoryState>((set, get) => ({
  graph: null,
  selectedNodeId: null,
  selectedEdgeId: null,
  workspaceView: 'canvas',
  nodePageReturnView: 'canvas',
  revisionTargetId: null,
  canvasViewport: null,
  canvasFocusRequest: null,
  copiedNodeId: null,
  saveStatus: 'saved',
  issues: [],
  issuePanelOpen: false,
  search: '',
  activeRail: '結構',
  focusedResourceId: null,
  load: async () => {
    if (saveTimer) clearTimeout(saveTimer)
    if (edgeSaveTimer) clearTimeout(edgeSaveTimer)
    effectSaveTimers.forEach(clearTimeout)
    effectSaveTimers.clear()
    dirtyEffectNodes.clear()
    const graph = await fetchGraph()
    graph.characters ??= []
    graph.locations ??= []
    graph.variable_effects ??= []
    graph.nodes = graph.nodes.map((node) => ({ ...node, location_id: node.location_id ?? null, character_ids: node.character_ids ?? [] }))
    const hydrated = refreshResourceUsage(graph)
    set({ graph: hydrated, selectedNodeId: hydrated.nodes[1]?.id ?? hydrated.nodes[0]?.id ?? null, selectedEdgeId: null, workspaceView: 'canvas', nodePageReturnView: 'canvas', revisionTargetId: null, canvasViewport: null })
  },
  selectNode: (selectedNodeId) => set({ selectedNodeId, selectedEdgeId: null }),
  selectEdge: (selectedEdgeId) => set({ selectedEdgeId }),
  openNodePage: (id, revisionId) => {
    const selectedNodeId = id ?? get().selectedNodeId
    if (!selectedNodeId || !get().graph?.nodes.some((node) => node.id === selectedNodeId)) return
    const nodePageReturnView = get().workspaceView === 'revisions' ? 'revisions' : get().nodePageReturnView
    set({ selectedNodeId, selectedEdgeId: null, workspaceView: 'node', nodePageReturnView, revisionTargetId: revisionId ?? null })
  },
  closeNodePage: () => set((state) => ({ workspaceView: state.nodePageReturnView, revisionTargetId: null })),
  openRevisionCenter: () => set({ workspaceView: 'revisions', revisionTargetId: null }),
  closeRevisionCenter: () => set({ workspaceView: 'canvas', nodePageReturnView: 'canvas', revisionTargetId: null }),
  setCanvasViewport: (canvasViewport) => set({ canvasViewport }),
  requestCanvasFocus: (canvasFocusRequest) => set({ canvasFocusRequest }),
  setSearch: (search) => set({ search }),
  openResource: (activeRail, focusedResourceId = null) => set({ activeRail, focusedResourceId }),
  updateNode: (id, updates) => {
    const graph = get().graph
    if (!graph) return
    const normalizedUpdates = { ...updates }
    if ('location_id' in updates) normalizedUpdates.location = graph.locations.find((item) => item.id === updates.location_id)?.name ?? ''
    if ('character_ids' in updates) {
      const names = new Map(graph.characters.map((item) => [item.id, item.name]))
      normalizedUpdates.characters = (updates.character_ids ?? []).map((characterId) => names.get(characterId)).filter(Boolean).join('、')
    }
    const nodes = graph.nodes.map((node) => node.id === id ? { ...node, ...normalizedUpdates } : node)
    const next = ('location_id' in updates || 'character_ids' in updates) ? refreshResourceUsage(graph, nodes) : { ...graph, nodes }
    set({ graph: next, saveStatus: 'saving' })
    persist(next)
    if (saveTimer) clearTimeout(saveTimer)
    pendingNodeId = id
    saveTimer = setTimeout(async () => {
      pendingNodeId = null
      const node = get().graph?.nodes.find((item) => item.id === id)
      if (!node) return
      try { await patchNode(node); set({ saveStatus: 'saved' }) }
      catch { set({ saveStatus: 'error' }) }
    }, 550)
  },
  updateEdge: (id, updates) => {
    const graph = get().graph
    if (!graph) return
    const edge = graph.edges.find((item) => item.id === id)
    if (!edge) return
    const nextEdge = { ...edge, ...updates }
    set({ graph: { ...graph, edges: graph.edges.map((item) => item.id === id ? nextEdge : item) }, saveStatus: 'saving' })
    if (edgeSaveTimer) clearTimeout(edgeSaveTimer)
    pendingEdgeId = id
    edgeSaveTimer = setTimeout(async () => {
      pendingEdgeId = null
      const current = get().graph?.edges.find((item) => item.id === id)
      if (!current) return
      try { await patchEdge(current); set({ saveStatus: 'saved' }) }
      catch { set({ saveStatus: 'error' }) }
    }, 450)
  },
  moveNode: (id, x, y) => get().updateNode(id, { position_x: Math.round(x), position_y: Math.round(y) }),
  applyNodePositions: async (positions) => {
    const graph = get().graph
    if (!graph || !positions.size) return false
    const nodes = graph.nodes.map((node) => {
      const next = positions.get(node.id)
      return next ? { ...node, position_x: Math.round(next.x), position_y: Math.round(next.y) } : node
    })
    const next = { ...graph, nodes }
    set({ graph: next, saveStatus: 'saving' })
    persist(next)
    try {
      await saveNodePositions([...positions].map(([id, position]) => ({ id, position_x: Math.round(position.x), position_y: Math.round(position.y) })))
      set({ saveStatus: 'saved' })
      return true
    } catch {
      set({ saveStatus: 'error' })
      return false
    }
  },
  addNode: async (type = 'scene', x = 430, y = 220) => {
    const graph = get().graph
    if (!graph) return
    const id = `node-${crypto.randomUUID()}`
    const node: StoryNodeData = {
      id, chapter_id: graph.chapters[1]?.id ?? graph.chapters[0].id,
      readable_id: nextReadableId(graph.nodes, type),
      node_type: type, title: t('未命名{v1}節點', { v1: getStoryNodeType(type).shortLabel }), summary: t('輸入本段劇情摘要。'), purpose: '', status: 'draft',
      location_id: null, location: '', time: '', character_ids: [], characters: '', developer_notes: '', position_x: x, position_y: y,
    }
    set({ graph: { ...graph, nodes: [...graph.nodes, node] }, selectedNodeId: id, saveStatus: 'saving' })
    persist(get().graph)
    await createNode(node)
    set({ saveStatus: 'saved' })
  },
  copySelected: () => {
    const selectedNodeId = get().selectedNodeId
    if (selectedNodeId) set({ copiedNodeId: selectedNodeId })
  },
  pasteCopied: async () => {
    const copiedNodeId = get().copiedNodeId
    if (copiedNodeId) await get().duplicateSelected(copiedNodeId)
  },
  duplicateSelected: async (sourceId) => {
    const graph = get().graph
    const source = graph?.nodes.find((node) => node.id === (sourceId ?? get().selectedNodeId))
    if (!graph || !source) return
    const duplicate: StoryNodeData = {
      ...source,
      id: `node-${crypto.randomUUID()}`,
      readable_id: nextReadableId(graph.nodes, source.node_type),
      title: t('{title} 副本', { title: source.title }),
      position_x: source.position_x + 36,
      position_y: source.position_y + 36,
    }
    const duplicateEffects = graph.variable_effects.filter((effect) => effect.node_id === source.id).map((effect, index) => ({
      ...effect, id: `effect-${crypto.randomUUID()}`, node_id: duplicate.id, sort_order: index + 1,
    }))
    const next = refreshResourceUsage({ ...graph, variable_effects: [...graph.variable_effects, ...duplicateEffects] }, [...graph.nodes, duplicate])
    set({ graph: next, selectedNodeId: duplicate.id, selectedEdgeId: null, saveStatus: 'saving' })
    persist(next)
    try {
      const saved = await cloneNode(source.id, duplicate)
      set((state) => ({ graph: state.graph ? refreshResourceUsage(state.graph, state.graph.nodes.map((node) => node.id === duplicate.id ? saved : node)) : state.graph, saveStatus: 'saved' }))
    } catch {
      set({ graph, selectedNodeId: source.id, saveStatus: 'error' })
    }
  },
  addEdge: async (source, target) => {
    if (source === target) return
    const graph = get().graph
    if (!graph || graph.edges.some((edge) => edge.source_node_id === source && edge.target_node_id === target)) return
    const edge: StoryEdgeData = { id: `edge-${crypto.randomUUID()}`, source_node_id: source, target_node_id: target, label: '', edge_type: 'normal', condition_expression: '' }
    set({ graph: { ...graph, edges: [...graph.edges, edge] }, saveStatus: 'saving' })
    persist(get().graph)
    await createEdge(edge)
    set({ saveStatus: 'saved' })
  },
  deleteSelected: async () => {
    const { graph, selectedNodeId, selectedEdgeId } = get()
    if (!graph) return
    if (selectedEdgeId) {
      if (edgeSaveTimer) clearTimeout(edgeSaveTimer)
      const next = { ...graph, edges: graph.edges.filter((edge) => edge.id !== selectedEdgeId) }
      set({ graph: next, selectedEdgeId: null, saveStatus: 'saving' })
      try { await removeEdge(selectedEdgeId); set({ saveStatus: 'saved' }) }
      catch { set({ graph, selectedEdgeId, saveStatus: 'error' }) }
      return
    }
    if (!selectedNodeId) return
    if (saveTimer) clearTimeout(saveTimer)
    const next = refreshResourceUsage({
      ...graph,
      edges: graph.edges.filter((edge) => edge.source_node_id !== selectedNodeId && edge.target_node_id !== selectedNodeId),
      variable_effects: graph.variable_effects.filter((effect) => effect.node_id !== selectedNodeId),
    }, graph.nodes.filter((node) => node.id !== selectedNodeId))
    set({ graph: next, selectedNodeId: null, selectedEdgeId: null, workspaceView: 'canvas', saveStatus: 'saving' })
    persist(next)
    await removeNode(selectedNodeId)
    set({ saveStatus: 'saved' })
  },
  addChapter: async () => {
    const graph = get().graph
    if (!graph) return null
    const item: Chapter = { id: `chapter-${crypto.randomUUID()}`, title: t('新章節'), summary: '', sort_order: graph.chapters.length, status: 'draft' }
    set({ graph: { ...graph, chapters: [...graph.chapters, item] }, saveStatus: 'saving' })
    try { await createChapter(item); set({ saveStatus: 'saved' }); return item.id }
    catch { set({ graph, saveStatus: 'error' }); return null }
  },
  editChapter: async (item) => {
    const graph = get().graph
    if (!graph) return
    const previous = graph
    set({ graph: { ...graph, chapters: graph.chapters.map((row) => row.id === item.id ? item : row) }, saveStatus: 'saving' })
    try { await updateChapter(item); set({ saveStatus: 'saved' }) }
    catch { set({ graph: previous, saveStatus: 'error' }) }
  },
  deleteChapter: async (id) => {
    const graph = get().graph
    if (!graph) return t('專案尚未載入。')
    if (graph.nodes.some((node) => node.chapter_id === id)) return t('章節仍包含節點，請先移動或刪除其中的節點。')
    if (graph.chapters.length <= 1) return t('專案至少需要保留一個章節。')
    try {
      await removeChapter(id)
      const chapters = graph.chapters.filter((row) => row.id !== id).map((row, index) => ({ ...row, sort_order: index }))
      set({ graph: { ...graph, chapters }, saveStatus: 'saved' })
      await Promise.all(chapters.map(updateChapter))
      return null
    } catch { set({ saveStatus: 'error' }); return t('刪除章節失敗。') }
  },
  moveChapter: async (id, direction) => {
    const graph = get().graph
    if (!graph) return
    const ordered = [...graph.chapters].sort((a, b) => a.sort_order - b.sort_order)
    const index = ordered.findIndex((row) => row.id === id)
    const target = index + direction
    if (index < 0 || target < 0 || target >= ordered.length) return
    ;[ordered[index], ordered[target]] = [ordered[target], ordered[index]]
    const chapters = ordered.map((row, sort_order) => ({ ...row, sort_order }))
    set({ graph: { ...graph, chapters }, saveStatus: 'saving' })
    try { await Promise.all(chapters.map(updateChapter)); set({ saveStatus: 'saved' }) }
    catch { set({ graph, saveStatus: 'error' }) }
  },
  addCharacter: async () => addReference(get, set, 'characters', { id: `character-${crypto.randomUUID()}`, name: t('新角色'), role: '', description: '', notes: '', status: 'draft' }, createCharacter),
  editCharacter: async (item) => {
    const graph = get().graph
    if (!graph) return
    const characters = graph.characters.map((row) => row.id === item.id ? item : row)
    const names = new Map(characters.map((row) => [row.id, row.name]))
    const nodes = graph.nodes.map((node) => (node.character_ids ?? []).includes(item.id)
      ? { ...node, characters: (node.character_ids ?? []).map((id) => names.get(id)).filter(Boolean).join('、') }
      : node)
    const optimistic = refreshResourceUsage({ ...graph, characters }, nodes)
    set({ graph: optimistic, saveStatus: 'saving' })
    try {
      const saved = await updateCharacter(item)
      set((state) => ({ graph: state.graph ? { ...state.graph, characters: state.graph.characters.map((row) => row.id === saved.id ? saved : row) } : state.graph, saveStatus: 'saved' }))
    } catch { set({ graph, saveStatus: 'error' }) }
  },
  deleteCharacter: async (id) => deleteReference(get, set, 'characters', id, removeCharacter),
  addLocation: async () => addReference(get, set, 'locations', { id: `location-${crypto.randomUUID()}`, name: t('新地點'), region: '', description: '', notes: '', status: 'draft' }, createLocation),
  editLocation: async (item) => {
    const graph = get().graph
    if (!graph) return
    const locations = graph.locations.map((row) => row.id === item.id ? item : row)
    const nodes = graph.nodes.map((node) => node.location_id === item.id ? { ...node, location: item.name } : node)
    const optimistic = refreshResourceUsage({ ...graph, locations }, nodes)
    set({ graph: optimistic, saveStatus: 'saving' })
    try {
      const saved = await updateLocation(item)
      set((state) => ({ graph: state.graph ? { ...state.graph, locations: state.graph.locations.map((row) => row.id === saved.id ? saved : row) } : state.graph, saveStatus: 'saved' }))
    } catch { set({ graph, saveStatus: 'error' }) }
  },
  deleteLocation: async (id) => deleteReference(get, set, 'locations', id, removeLocation),
  addVariable: async () => addReference(get, set, 'variables', { id: `var-${crypto.randomUUID()}`, name: `variable_${(get().graph?.variables.length ?? 0) + 1}`, data_type: 'boolean', initial_value: 'false', description: '' }, createVariable),
  editVariable: async (item) => editReference(get, set, 'variables', item, updateVariable),
  deleteVariable: async (id) => deleteReference(get, set, 'variables', id, removeVariable),
  updateVariableEffects: (nodeId, effects) => {
    const graph = get().graph
    if (!graph) return
    const normalized = effects.map((effect, index) => ({ ...effect, node_id: nodeId, sort_order: index + 1 }))
    const next = { ...graph, variable_effects: [...graph.variable_effects.filter((effect) => effect.node_id !== nodeId), ...normalized] }
    set({ graph: next, saveStatus: 'saving' })
    persist(next)
    dirtyEffectNodes.add(nodeId)
    const previousTimer = effectSaveTimers.get(nodeId)
    if (previousTimer) clearTimeout(previousTimer)
    effectSaveTimers.set(nodeId, setTimeout(async () => {
      effectSaveTimers.delete(nodeId)
      const snapshot = get().graph?.variable_effects.filter((effect) => effect.node_id === nodeId) ?? []
      try {
        const saved = await saveVariableEffects(nodeId, snapshot)
        const current = get().graph
        const unchanged = JSON.stringify(current?.variable_effects.filter((effect) => effect.node_id === nodeId) ?? []) === JSON.stringify(snapshot)
        if (!current || !unchanged) return
        const updated = { ...current, variable_effects: [...current.variable_effects.filter((effect) => effect.node_id !== nodeId), ...saved] }
        dirtyEffectNodes.delete(nodeId)
        set({ graph: updated, saveStatus: dirtyEffectNodes.size ? 'saving' : 'saved' })
        persist(updated)
      } catch { set({ saveStatus: 'error' }) }
    }, 500))
  },
  forceSave: async () => {
    const editorFlushes: Promise<void>[] = []
    window.dispatchEvent(new CustomEvent('arcadvtools:flush-editors', { detail: { promises: editorFlushes } }))
    await Promise.allSettled(editorFlushes)
    const graph = get().graph
    if (!graph) return
    if (saveTimer) clearTimeout(saveTimer)
    if (edgeSaveTimer) clearTimeout(edgeSaveTimer)
    effectSaveTimers.forEach(clearTimeout)
    effectSaveTimers.clear()
    set({ saveStatus: 'saving' })
    try {
      const effectSaves = [...dirtyEffectNodes].map((nodeId) => saveVariableEffects(nodeId, graph.variable_effects.filter((effect) => effect.node_id === nodeId)))
      await Promise.all([...graph.nodes.map((node) => patchNode(node)), ...graph.edges.map((edge) => patchEdge(edge)), ...effectSaves])
      dirtyEffectNodes.clear()
      persist(graph)
      set({ saveStatus: 'saved' })
    } catch {
      set({ saveStatus: 'error' })
    }
  },
  flushPendingEdits: async () => {
    // Save only what the user has not sent yet (editor drafts, the last debounced node/edge, dirty flags).
    // Unlike forceSave this never re-sends every node, so changes made elsewhere (e.g. by an AI agent) survive.
    const editorFlushes: Promise<void>[] = []
    window.dispatchEvent(new CustomEvent('arcadvtools:flush-editors', { detail: { promises: editorFlushes } }))
    await Promise.allSettled(editorFlushes)
    const graph = get().graph
    if (!graph) return
    const saves: Promise<unknown>[] = []
    if (saveTimer && pendingNodeId) {
      clearTimeout(saveTimer)
      const node = graph.nodes.find((item) => item.id === pendingNodeId)
      if (node) saves.push(patchNode(node))
    }
    if (edgeSaveTimer && pendingEdgeId) {
      clearTimeout(edgeSaveTimer)
      const edge = graph.edges.find((item) => item.id === pendingEdgeId)
      if (edge) saves.push(patchEdge(edge))
    }
    saveTimer = undefined
    edgeSaveTimer = undefined
    pendingNodeId = null
    pendingEdgeId = null
    effectSaveTimers.forEach(clearTimeout)
    effectSaveTimers.clear()
    saves.push(...[...dirtyEffectNodes].map((nodeId) => saveVariableEffects(nodeId, graph.variable_effects.filter((effect) => effect.node_id === nodeId))))
    dirtyEffectNodes.clear()
    await Promise.allSettled(saves)
  },
  runValidation: async () => set({ issues: await validateProject(), issuePanelOpen: true }),
  closeIssues: () => set({ issuePanelOpen: false }),
}))

async function addReference<T extends { id: string }>(get: () => StoryState, set: (partial: Partial<StoryState>) => void, key: 'characters' | 'locations' | 'variables', item: T, creator: (value: T) => Promise<T>): Promise<string | null> {
  const graph = get().graph
  if (!graph) return null
  set({ graph: { ...graph, [key]: [...graph[key], item] }, saveStatus: 'saving' })
  try { await creator(item); set({ saveStatus: 'saved' }); return item.id }
  catch { set({ graph, saveStatus: 'error' }); return null }
}

async function editReference<T extends { id: string }>(get: () => StoryState, set: (partial: Partial<StoryState>) => void, key: 'characters' | 'locations' | 'variables', item: T, updater: (value: T) => Promise<T>): Promise<void> {
  const graph = get().graph
  if (!graph) return
  set({ graph: { ...graph, [key]: graph[key].map((row) => row.id === item.id ? item : row) } as ProjectGraph, saveStatus: 'saving' })
  try { await updater(item); set({ saveStatus: 'saved' }) }
  catch { set({ graph, saveStatus: 'error' }) }
}

async function deleteReference(get: () => StoryState, set: (partial: Partial<StoryState>) => void, key: 'characters' | 'locations' | 'variables', id: string, remover: (value: string) => Promise<void>): Promise<void> {
  const graph = get().graph
  if (!graph) return
  try { await remover(id); set({ graph: { ...graph, [key]: graph[key].filter((row) => row.id !== id) } as ProjectGraph, saveStatus: 'saved' }) }
  catch { set({ saveStatus: 'error' }) }
}
