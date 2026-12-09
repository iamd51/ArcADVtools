export type StoryNodeType = 'scene' | 'choice' | 'condition' | 'battle' | 'minigame' | 'cutscene' | 'junction' | 'ending' | 'note' | 'info'
export type StoryStatus = 'draft' | 'in_progress' | 'review' | 'final'
export type GraphDensity = 'rich' | 'text' | 'compact'

export interface Chapter {
  id: string
  title: string
  summary?: string
  sort_order: number
  status: StoryStatus
}

export interface StoryNodeData extends Record<string, unknown> {
  id: string
  chapter_id: string
  readable_id: string
  node_type: StoryNodeType
  title: string
  summary: string
  purpose: string
  status: StoryStatus
  location: string
  time: string
  characters: string
  developer_notes: string
  cover_url?: string
  position_x: number
  position_y: number
  location_id?: string | null
  condition_expression?: string
  character_ids?: string[]
}

export type StoryNodeViewData = StoryNodeData & { view_density?: GraphDensity }

export interface StoryEdgeData {
  id: string
  source_node_id: string
  target_node_id: string
  label: string
  edge_type: string
  condition_expression: string
}

export interface ScriptBlock {
  id: string
  node_id: string
  sort_order: number
  block_type: string
  speaker: string
  text: string
  expression: string
  command: string
  background: string
  sound: string
  notes: string
}

export interface Variable {
  id: string
  name: string
  data_type: string
  initial_value: string
  description: string
}

export interface VariableEffect {
  id: string
  node_id: string
  variable_id: string
  sort_order: number
  operation: 'set' | 'add' | 'subtract' | 'toggle'
  value: string
  timing: 'enter' | 'exit'
}

export interface Character {
  id: string
  name: string
  role: string
  description: string
  notes: string
  status: StoryStatus
  usage_node_ids?: string[]
  usage_count?: number
}

export interface Location {
  id: string
  name: string
  region: string
  description: string
  notes: string
  status: StoryStatus
  usage_node_ids?: string[]
  usage_count?: number
}

export interface ProjectGraph {
  project: { id: string; name: string; description: string; updated_at?: string }
  chapters: Chapter[]
  nodes: StoryNodeData[]
  edges: StoryEdgeData[]
  variables: Variable[]
  variable_effects: VariableEffect[]
  characters: Character[]
  locations: Location[]
}

export interface ValidationIssue {
  code: string
  severity: 'error' | 'warning' | 'info'
  entity_id?: string
  message: string
  /** Values for rendering the message in other languages (see ValidationDrawer). */
  params?: Record<string, string>
}

export interface NodeDocument {
  node_id: string
  tiptap_json: Record<string, unknown>
  plain_text: string
}

export type NodeRevisionReason = 'automatic' | 'manual' | 'pre_restore' | 'restore'

export interface NodeRevisionSummary {
  id: string
  node_id: string
  sequence: number
  reason: NodeRevisionReason
  summary: string
  content_hash: string
  restored_from_id: string
  created_at: string
  word_count: number
  script_count: number
  effect_count: number
}

export interface NodeRevisionSnapshot {
  node: StoryNodeData
  document: NodeDocument
  scripts: ScriptBlock[]
  variable_effects: VariableEffect[]
}

export interface NodeRevisionDetail extends NodeRevisionSummary {
  snapshot: NodeRevisionSnapshot
  current_snapshot: NodeRevisionSnapshot
}

export interface ProjectRevisionSummary extends NodeRevisionSummary {
  node_readable_id: string
  node_title: string
  node_type: StoryNodeType
  chapter_id: string
  chapter_title: string
}

export interface ProjectRevisionPage {
  items: ProjectRevisionSummary[]
  total: number
  limit: number
  offset: number
}

export interface NodeAttachment {
  id: string
  node_id: string
  name: string
  mime_type: string
  size: number
  hash: string
  created_at: string
  download_url: string
}

export interface AssetRecord {
  id: string
  name: string
  kind: string
  url: string
  thumbnail_url: string
  width: number
  height: number
  status: string
  annotation_count: number
  usages: Array<{ entity_id: string; usage_role: string; label: string }>
}

export type ImageAnnotationType = 'arrow' | 'rectangle' | 'number' | 'text' | 'blur'

export interface ImageAnnotation {
  id: string
  type: ImageAnnotationType
  color: string
  x: number
  y: number
  x2?: number
  y2?: number
  width?: number
  height?: number
  number?: number
  text?: string
}

export interface ImageAnnotationDocument {
  asset_id: string
  name: string
  url: string
  width: number
  height: number
  version: 1
  annotations: ImageAnnotation[]
  updated_at: string
}

export interface ProjectSummary {
  id: string
  name: string
  template: string
  path: string
  active: boolean
  last_opened_at: string
}

export interface ProjectTemplate {
  id: string
  name: string
  description: string
  kind: 'built_in' | 'custom'
  created_at?: string
  source_project_name?: string
  chapter_count?: number
  node_count?: number
  format_version?: number
  compatible?: boolean
  compatibility_error?: string
}

export interface FigmaPublishResult {
  project_name: string
  published_at: string
  revision: string
  node_count: number
  edge_count: number
  receiver_endpoint: string
  figma_url: string
}

export interface GoogleSheetPreview {
  title: string
  row_count: number
  column_count: number
  hidden: boolean
}

export interface GoogleSheetsStatus {
  configured: boolean
  connected: boolean
  account_email: string
  secure_storage: boolean
  connection_error: string
  spreadsheet: GoogleSheetsPublishResult | null
  tables: GoogleSheetPreview[]
  manual_sheet: string
}

export interface GoogleSheetsPublishResult {
  project_name: string
  spreadsheet_id: string
  spreadsheet_url: string
  spreadsheet_title: string
  created: boolean
  published_at: string
  revision: string
  sheet_count: number
  row_count: number
}

export interface BackupSettings {
  enabled: boolean
  interval_minutes: number
  retention_count: number
  backup_root: string
}

export interface ProjectBackup {
  id: string
  project_id: string
  project_name: string
  created_at: string
  reason: 'automatic' | 'manual' | 'pre_restore' | 'pre_import' | 'pre_agent'
  filename: string
  size: number
  download_url: string
  created?: boolean
  valid?: boolean
  validation_error?: string
}

export interface RecoveryStatus {
  required: boolean
  safe_mode: boolean
  project_id: string
  project_name: string
  project_path: string
  database_error: string
  detected_at: string
  previous_started_at: string
  previous_last_seen_at: string
  database_ok: boolean
  backup: ProjectBackup | null
  backups: ProjectBackup[]
}

export type SearchResultKind = 'node' | 'document' | 'script' | 'character' | 'location' | 'variable' | 'asset' | 'attachment'

export interface SearchResult {
  id: string
  kind: SearchResultKind
  node_id?: string | null
  title: string
  subtitle: string
  excerpt: string
  thumbnail_url?: string
}

export interface MermaidImportNode {
  key: string
  title: string
  summary: string
  node_type: StoryNodeType
  shape: string
  classes: string[]
  developer_notes: string
  character_names?: string[]
  time?: string
  location_name?: string
  position_x?: number
  position_y?: number
}

export interface MermaidImportEdge {
  source: string
  target: string
  label: string
  edge_type: 'normal' | 'condition' | 'reference'
}

export interface MermaidImportDiagram {
  index: number
  title: string
  direction: 'RIGHT' | 'DOWN'
  include: boolean
  summary?: string
  nodes: MermaidImportNode[]
  edges: MermaidImportEdge[]
  warnings: string[]
}

export type StoryImportFormat = 'auto' | 'mermaid' | 'outline'

export interface MermaidImportPlan {
  format: Exclude<StoryImportFormat, 'auto'>
  diagrams: MermaidImportDiagram[]
  warnings: string[]
  connect_chapters: boolean
  create_missing_characters?: boolean
  missing_characters: string[]
  matched_character_count: number
  missing_locations: string[]
}

export interface MermaidImportResult {
  chapter_ids: string[]
  node_ids: string[]
  edge_count: number
  character_ids: string[]
  backup_id?: string
}

export type McpMode = 'off' | 'read' | 'write'

export interface McpSettings {
  mode: McpMode
  http_url: string
  stdio_command: string
  stdio_args: string[]
  stdio_cwd: string
  stdio_env: Record<string, string>
}

export interface AgentEvent {
  seq: number
  kind: string
  summary: string
  project_id: string
  node_ids: string[]
  chapter_ids: string[]
  backup_id: string | null
  created_at: string
}
