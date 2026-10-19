import type { ElkNode } from 'elkjs/lib/elk-api'
import type { GraphDensity, StoryNodeType } from './types'

export type LayoutDirection = 'RIGHT' | 'DOWN'
export type NodeSize = { width: number; height: number }
export type LayoutNode = { id: string; group?: string; size: NodeSize }
export type LayoutEdge = { source: string; target: string }
export type LayoutPosition = { x: number; y: number }

let elkInstance: Promise<{ layout: (graph: ElkNode) => Promise<ElkNode> }> | null = null

function getElk() {
  // The bundled build runs in-thread, which keeps the desktop shell free of extra worker files.
  elkInstance ??= import('elkjs/lib/elk.bundled.js').then(({ default: ELK }) => new ELK())
  return elkInstance
}

/** Approximate rendered card size, used before a node has been measured by React Flow. */
export function estimateNodeSize(type: StoryNodeType, density: GraphDensity, hasCover = false): NodeSize {
  if (type === 'choice') return density === 'compact' ? { width: 92, height: 92 } : { width: 120, height: 120 }
  if (type === 'junction') return { width: 158, height: 44 }
  if (density === 'compact') return { width: type === 'condition' ? 185 : type === 'ending' ? 190 : 142, height: 44 }
  const width = type === 'condition' ? 185 : type === 'ending' ? 190 : 166
  if (type === 'condition' || type === 'ending' || type === 'note') return { width, height: 92 }
  return { width, height: density === 'rich' && hasCover ? 210 : 118 }
}

const LAYOUT_OPTIONS = (direction: LayoutDirection): Record<string, string> => ({
  'elk.algorithm': 'layered',
  'elk.direction': direction,
  'elk.edgeRouting': 'POLYLINE',
  'elk.layered.spacing.nodeNodeBetweenLayers': direction === 'RIGHT' ? '90' : '70',
  'elk.spacing.nodeNode': direction === 'RIGHT' ? '36' : '48',
  'elk.spacing.componentComponent': '70',
  'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF',
  'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP',
  'elk.layered.cycleBreaking.strategy': 'GREEDY',
  'elk.separateConnectedComponents': 'true',
  'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES',
})

async function layoutBlock(nodes: LayoutNode[], edges: LayoutEdge[], direction: LayoutDirection) {
  const ids = new Set(nodes.map((node) => node.id))
  const seen = new Set<string>()
  const elkEdges = edges.filter((edge) => {
    const key = `${edge.source}->${edge.target}`
    if (!ids.has(edge.source) || !ids.has(edge.target) || edge.source === edge.target || seen.has(key)) return false
    seen.add(key)
    return true
  }).map((edge, index) => ({ id: `e${index}`, sources: [edge.source], targets: [edge.target] }))
  const elk = await getElk()
  const result = await elk.layout({
    id: 'root',
    layoutOptions: LAYOUT_OPTIONS(direction),
    children: nodes.map((node) => ({ id: node.id, width: node.size.width, height: node.size.height })),
    edges: elkEdges,
  })
  const positions = new Map<string, LayoutPosition>()
  let width = 0
  let height = 0
  for (const child of result.children ?? []) {
    const x = child.x ?? 0
    const y = child.y ?? 0
    positions.set(child.id, { x, y })
    width = Math.max(width, x + (child.width ?? 0))
    height = Math.max(height, y + (child.height ?? 0))
  }
  return { positions, width, height }
}

/**
 * Lay out story nodes with ELK's layered algorithm. Nodes that share a `group` (normally a chapter)
 * are laid out together and the groups are stacked in the given order, so each chapter reads as its own band.
 */
export async function computeLayout(
  nodes: LayoutNode[],
  edges: LayoutEdge[],
  { direction = 'RIGHT', origin = { x: 0, y: 0 }, groupGap = 150 }: { direction?: LayoutDirection; origin?: LayoutPosition; groupGap?: number } = {},
): Promise<Map<string, LayoutPosition>> {
  const groups = new Map<string, LayoutNode[]>()
  for (const node of nodes) {
    const key = node.group ?? ''
    groups.set(key, [...(groups.get(key) ?? []), node])
  }
  const positions = new Map<string, LayoutPosition>()
  let offset = 0
  for (const members of groups.values()) {
    const block = await layoutBlock(members, edges, direction)
    for (const [id, position] of block.positions) {
      positions.set(id, direction === 'RIGHT'
        ? { x: Math.round(origin.x + position.x), y: Math.round(origin.y + offset + position.y) }
        : { x: Math.round(origin.x + offset + position.x), y: Math.round(origin.y + position.y) })
    }
    offset += (direction === 'RIGHT' ? block.height : block.width) + groupGap
  }
  return positions
}
