export interface PlaythroughNode { id: string; node_type: string; readable_id: string; title: string; chapter_id: string; position_x: number; position_y: number; condition_expression?: string }
export interface PlaythroughEdge { id: string; source_node_id: string; target_node_id: string; label: string; edge_type: string; condition_expression: string }
export interface PlaythroughGraph {
  nodes: PlaythroughNode[]
  edges: PlaythroughEdge[]
  chapters?: { id: string; sort_order: number }[]
  variables?: { id: string; name: string; data_type: string; initial_value: string; description?: string }[]
  variable_effects?: { node_id: string; variable_id: string; operation: string; value: string; timing: string; sort_order: number }[]
}
export type FlagValue = boolean | number | string
export interface PlaythroughModel {
  nodes: Map<string, PlaythroughNode>
  outgoing: Map<string, PlaythroughEdge[]>
  incoming: Map<string, number>
  ordered: PlaythroughNode[]
}
export interface FlagChange { name: string; before: FlagValue; after: FlagValue; operation: string; timing: 'enter' | 'exit' }
export interface PathStep { nodeId: string; edgeId: string | null; label: string; forced?: boolean }
export interface PlaythroughSession {
  nodeId: string
  values: Record<string, FlagValue>
  changes: FlagChange[]
  path: PathStep[]
  previous: PlaythroughSession | null
}
export interface PlaythroughChoice {
  edge: PlaythroughEdge
  target: PlaythroughNode | undefined
  available: boolean
  unknown: boolean
  reason: string
  expression: string
  label: string
}
export function formatValue(value: FlagValue | undefined): string
export function evaluateCondition(expression: string, values: Record<string, FlagValue>): { result: boolean | null; error: string; names: string[] }
export function buildPlaythroughModel(graph: PlaythroughGraph): PlaythroughModel
export function defaultStartNodeId(model: PlaythroughModel): string | null
export function startPlaythrough(model: PlaythroughModel, startNodeId: string | null): PlaythroughSession | null
export function getChoices(model: PlaythroughModel, session: PlaythroughSession | null): PlaythroughChoice[]
export function choose(model: PlaythroughModel, session: PlaythroughSession, edgeId: string, options?: { ignoreConditions?: boolean }): PlaythroughSession
export function stepBack(session: PlaythroughSession): PlaythroughSession
export function isRouteEnd(model: PlaythroughModel, session: PlaythroughSession | null): boolean
export function describeVariables(model: PlaythroughModel, session: PlaythroughSession | null): { name: string; type: string; description: string; value: FlagValue; initial: FlagValue }[]
