import { seedGraph, seedScripts } from './data/seed'
import { clearDocumentRecoveryDraft, clearProjectRecoveryDrafts, clearScriptRecoveryDraft, getProjectRecoveryDrafts } from './recoveryDrafts'
import type { AssetRecord, BackupSettings, Chapter, Character, FigmaPublishResult, GoogleSheetsPublishResult, GoogleSheetsStatus, ImageAnnotation, ImageAnnotationDocument, Location, AgentEvent, McpMode, McpSettings, MermaidImportPlan, MermaidImportResult, StoryImportFormat, NodeAttachment, NodeDocument, NodeRevisionDetail, NodeRevisionReason, NodeRevisionSummary, ProjectBackup, ProjectGraph, ProjectRevisionPage, ProjectSummary, ProjectTemplate, RecoveryStatus, ScriptBlock, SearchResult, StoryEdgeData, StoryNodeData, ValidationIssue, Variable, VariableEffect } from './types'
import { t } from './i18n'

let activeProjectId = localStorage.getItem('story-planner-active-project') || 'project-yumachi'

export function getActiveProjectId() { return activeProjectId }

function rememberProject(id: string) {
  activeProjectId = id
  localStorage.setItem('story-planner-active-project', id)
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`
    try {
      const body = await response.json() as { detail?: string }
      if (body.detail) message = body.detail
    } catch { /* Response body is not JSON. */ }
    throw new Error(message)
  }
  return response.json() as Promise<T>
}

export async function fetchGraph(): Promise<ProjectGraph> {
  try {
    const health = await request<{ project: string }>('/api/health')
    rememberProject(health.project)
    return await request<ProjectGraph>(`/api/projects/${activeProjectId}/graph`)
  } catch {
    const cached = localStorage.getItem('story-planner-graph')
    return cached ? JSON.parse(cached) : structuredClone(seedGraph)
  }
}

export async function patchNode(node: StoryNodeData): Promise<void> {
  localStorage.setItem('story-planner-graph-node-last', JSON.stringify(node))
  try {
    await request(`/api/nodes/${node.id}`, { method: 'PATCH', body: JSON.stringify(node) })
  } catch {
    // Offline mode is intentionally local-first; Zustand persists the full graph.
  }
}

export async function createNode(node: StoryNodeData): Promise<StoryNodeData> {
  try {
    return await request<StoryNodeData>(`/api/projects/${activeProjectId}/nodes`, { method: 'POST', body: JSON.stringify(node) })
  } catch {
    return node
  }
}

export async function duplicateNode(sourceId: string, node: StoryNodeData): Promise<StoryNodeData> {
  try {
    return await request<StoryNodeData>(`/api/nodes/${sourceId}/duplicate`, { method: 'POST', body: JSON.stringify(node) })
  } catch {
    return node
  }
}

export async function createEdge(edge: StoryEdgeData): Promise<StoryEdgeData> {
  try {
    return await request<StoryEdgeData>(`/api/projects/${activeProjectId}/edges`, { method: 'POST', body: JSON.stringify(edge) })
  } catch {
    return edge
  }
}

export async function updateEdge(edge: StoryEdgeData): Promise<StoryEdgeData> {
  return request<StoryEdgeData>(`/api/edges/${edge.id}`, { method: 'PATCH', body: JSON.stringify(edge) })
}

export async function removeEdge(id: string): Promise<void> {
  await request(`/api/edges/${id}`, { method: 'DELETE' })
}

export async function removeNode(id: string): Promise<void> {
  try { await request(`/api/nodes/${id}`, { method: 'DELETE' }) } catch { /* local fallback */ }
}

export async function createChapter(chapter: Chapter): Promise<Chapter> {
  return request<Chapter>(`/api/projects/${activeProjectId}/chapters`, { method: 'POST', body: JSON.stringify(chapter) })
}

export async function updateChapter(chapter: Chapter): Promise<Chapter> {
  return request<Chapter>(`/api/chapters/${chapter.id}`, { method: 'PATCH', body: JSON.stringify(chapter) })
}

export async function removeChapter(id: string): Promise<void> {
  await request(`/api/chapters/${id}`, { method: 'DELETE' })
}

export async function createVariable(item: Variable): Promise<Variable> {
  return request<Variable>(`/api/projects/${activeProjectId}/variables`, { method: 'POST', body: JSON.stringify(item) })
}

export async function updateVariable(item: Variable): Promise<Variable> {
  return request<Variable>(`/api/variables/${item.id}`, { method: 'PATCH', body: JSON.stringify(item) })
}

export async function removeVariable(id: string): Promise<void> {
  await request(`/api/variables/${id}`, { method: 'DELETE' })
}

export async function saveVariableEffects(nodeId: string, effects: VariableEffect[]): Promise<VariableEffect[]> {
  return request<VariableEffect[]>(`/api/nodes/${nodeId}/variable-effects`, { method: 'PUT', body: JSON.stringify(effects) })
}

export async function createCharacter(item: Character): Promise<Character> {
  return request<Character>(`/api/projects/${activeProjectId}/characters`, { method: 'POST', body: JSON.stringify(item) })
}

export async function updateCharacter(item: Character): Promise<Character> {
  return request<Character>(`/api/characters/${item.id}`, { method: 'PATCH', body: JSON.stringify(item) })
}

export async function removeCharacter(id: string): Promise<void> {
  await request(`/api/characters/${id}`, { method: 'DELETE' })
}

export async function createLocation(item: Location): Promise<Location> {
  return request<Location>(`/api/projects/${activeProjectId}/locations`, { method: 'POST', body: JSON.stringify(item) })
}

export async function updateLocation(item: Location): Promise<Location> {
  return request<Location>(`/api/locations/${item.id}`, { method: 'PATCH', body: JSON.stringify(item) })
}

export async function removeLocation(id: string): Promise<void> {
  await request(`/api/locations/${id}`, { method: 'DELETE' })
}

export async function validateProject(): Promise<ValidationIssue[]> {
  try {
    return await request<ValidationIssue[]>(`/api/projects/${activeProjectId}/validate`, { method: 'POST' })
  } catch {
    return [{ code: 'offline', severity: 'info', message: t('API 未啟動，目前使用瀏覽器本機資料。') }]
  }
}

export async function searchProject(query: string): Promise<SearchResult[]> {
  const value = query.trim()
  if (!value) return []
  try {
    const response = await request<{ query: string; results: SearchResult[] }>(`/api/projects/${activeProjectId}/search?q=${encodeURIComponent(value)}`)
    return response.results
  } catch {
    const graph = await fetchGraph()
    const needle = value.toLowerCase()
    return graph.nodes.filter((node) => `${node.readable_id} ${node.title} ${node.summary} ${node.location} ${node.characters}`.toLowerCase().includes(needle)).map((node) => ({
      id: `node:${node.id}`, kind: 'node' as const, node_id: node.id, title: `${node.readable_id}　${node.title}`, subtitle: t('節點資料'), excerpt: node.summary,
    }))
  }
}

export async function fetchDocument(nodeId: string): Promise<NodeDocument> {
  try {
    return await request<NodeDocument>(`/api/nodes/${nodeId}/document`)
  } catch {
    return {
      node_id: nodeId,
      plain_text: nodeId === 'node-sc002' ? t('主角推開房門。行李箱已經放在床邊。\n\n主角：「我的行李怎麼會在這裡？」\n\n房東：「你昨天不是已經送過來了嗎？」') : t('在這裡撰寫完整劇情正文……'),
      tiptap_json: { type: 'doc', content: [{ type: 'paragraph', content: [{ type: 'text', text: nodeId === 'node-sc002' ? t('主角推開房門。行李箱已經放在床邊。') : t('在這裡撰寫完整劇情正文……') }] }] },
    }
  }
}

export async function saveDocument(nodeId: string, tiptapJson: Record<string, unknown>, plainText: string): Promise<void> {
  const projectId = activeProjectId
  await request(`/api/nodes/${nodeId}/document`, { method: 'PUT', body: JSON.stringify({ node_id: nodeId, tiptap_json: tiptapJson, plain_text: plainText }) })
  clearDocumentRecoveryDraft(projectId, nodeId)
}

export async function fetchScripts(nodeId: string): Promise<ScriptBlock[]> {
  try { return await request<ScriptBlock[]>(`/api/nodes/${nodeId}/script-blocks`) }
  catch { return structuredClone(seedScripts[nodeId] ?? []) }
}

export async function saveScripts(nodeId: string, blocks: ScriptBlock[]): Promise<void> {
  const projectId = activeProjectId
  await request(`/api/nodes/${nodeId}/script-blocks`, { method: 'PUT', body: JSON.stringify(blocks) })
  clearScriptRecoveryDraft(projectId, nodeId)
}

export async function fetchNodeRevisions(nodeId: string): Promise<NodeRevisionSummary[]> {
  return request<NodeRevisionSummary[]>(`/api/nodes/${nodeId}/revisions`)
}

export async function fetchProjectRevisions(filters: {
  q?: string
  reason?: NodeRevisionReason | ''
  chapterId?: string
  nodeId?: string
  limit?: number
  offset?: number
} = {}): Promise<ProjectRevisionPage> {
  const params = new URLSearchParams()
  if (filters.q?.trim()) params.set('q', filters.q.trim())
  if (filters.reason) params.set('reason', filters.reason)
  if (filters.chapterId) params.set('chapter_id', filters.chapterId)
  if (filters.nodeId) params.set('node_id', filters.nodeId)
  params.set('limit', String(filters.limit ?? 50))
  params.set('offset', String(filters.offset ?? 0))
  return request<ProjectRevisionPage>(`/api/projects/${activeProjectId}/revisions?${params}`)
}

export async function fetchNodeRevision(nodeId: string, revisionId: string): Promise<NodeRevisionDetail> {
  return request<NodeRevisionDetail>(`/api/nodes/${nodeId}/revisions/${revisionId}`)
}

export async function createNodeRevision(nodeId: string, summary = ''): Promise<NodeRevisionSummary> {
  return request<NodeRevisionSummary>(`/api/nodes/${nodeId}/revisions`, { method: 'POST', body: JSON.stringify({ summary }) })
}

export async function restoreNodeRevision(nodeId: string, revisionId: string): Promise<NodeRevisionSummary> {
  return request<NodeRevisionSummary>(`/api/nodes/${nodeId}/revisions/${revisionId}/restore`, { method: 'POST' })
}

export async function fetchAttachments(nodeId: string): Promise<NodeAttachment[]> {
  return request<NodeAttachment[]>(`/api/nodes/${nodeId}/attachments`)
}

export async function uploadAttachment(nodeId: string, file: File): Promise<NodeAttachment> {
  const form = new FormData()
  form.append('file', file)
  const response = await fetch(`/api/nodes/${nodeId}/attachments`, { method: 'POST', body: form })
  if (!response.ok) throw new Error(t('附件上傳失敗'))
  return response.json() as Promise<NodeAttachment>
}

export async function removeAttachment(id: string): Promise<void> {
  await request(`/api/attachments/${id}`, { method: 'DELETE' })
}

export async function fetchAssets(): Promise<AssetRecord[]> {
  return request<AssetRecord[]>(`/api/projects/${activeProjectId}/assets`)
}

export async function importAsset(file: File, entityId: string, usageRole: 'cover' | 'body_inline'): Promise<{ id: string; name: string; url: string; duplicate: boolean }> {
  const form = new FormData()
  form.append('file', file)
  form.append('entity_id', entityId)
  form.append('usage_role', usageRole)
  const response = await fetch(`/api/projects/${activeProjectId}/assets/import`, { method: 'POST', body: form })
  if (!response.ok) throw new Error(t('圖片匯入失敗'))
  return response.json() as Promise<{ id: string; name: string; url: string; duplicate: boolean }>
}

export async function useAsset(assetId: string, entityId: string, usageRole: 'cover' | 'body_inline'): Promise<{ id: string; url: string; usage_role: string }> {
  return request(`/api/assets/${assetId}/use`, { method: 'POST', body: JSON.stringify({ entity_id: entityId, usage_role: usageRole }) })
}

export async function replaceAsset(id: string, file: File): Promise<{ url: string; updated_usages: number }> {
  const form = new FormData()
  form.append('file', file)
  const response = await fetch(`/api/assets/${id}/replace`, { method: 'POST', body: form })
  if (!response.ok) throw new Error(t('素材替換失敗'))
  return response.json() as Promise<{ url: string; updated_usages: number }>
}

export async function removeAsset(id: string): Promise<void> {
  await request(`/api/assets/${id}`, { method: 'DELETE' })
}

export async function fetchAssetAnnotations(assetId: string): Promise<ImageAnnotationDocument> {
  return request<ImageAnnotationDocument>(`/api/assets/${assetId}/annotations`)
}

export async function fetchCoverAnnotations(nodeId: string): Promise<ImageAnnotationDocument> {
  return request<ImageAnnotationDocument>(`/api/nodes/${nodeId}/cover-annotations`)
}

export async function saveAssetAnnotations(assetId: string, annotations: ImageAnnotation[]): Promise<ImageAnnotationDocument> {
  return request<ImageAnnotationDocument>(`/api/assets/${assetId}/annotations`, { method: 'PUT', body: JSON.stringify({ annotations }) })
}

export async function restoreProject(file: File): Promise<{ project_name: string; restored_path: string }> {
  const form = new FormData()
  form.append('file', file)
  const response = await fetch('/api/projects/restore', { method: 'POST', body: form })
  if (!response.ok) throw new Error(await response.text())
  return response.json() as Promise<{ project_name: string; restored_path: string }>
}

export async function fetchBackupSettings(): Promise<BackupSettings> {
  return request<BackupSettings>('/api/backup-settings')
}

export async function updateBackupSettings(settings: Pick<BackupSettings, 'enabled' | 'interval_minutes' | 'retention_count'>): Promise<BackupSettings> {
  return request<BackupSettings>('/api/backup-settings', { method: 'PUT', body: JSON.stringify(settings) })
}

export async function fetchProjectBackups(projectId: string): Promise<ProjectBackup[]> {
  return request<ProjectBackup[]>(`/api/projects/${projectId}/backups`)
}

export async function createProjectBackup(projectId: string, reason: 'automatic' | 'manual' = 'manual', force = true): Promise<ProjectBackup> {
  return request<ProjectBackup>(`/api/projects/${projectId}/backups?reason=${reason}&force=${force}`, { method: 'POST' })
}

export async function deleteProjectBackup(projectId: string, backupId: string): Promise<void> {
  await request(`/api/projects/${projectId}/backups/${backupId}`, { method: 'DELETE' })
}

export async function restoreProjectBackup(projectId: string, backupId: string): Promise<{ restored_backup_id: string; safety_backup_id: string; preserved_path: string }> {
  return request(`/api/projects/${projectId}/backups/${backupId}/restore`, { method: 'POST' })
}

export async function fetchRecoveryStatus(): Promise<RecoveryStatus> {
  return request<RecoveryStatus>('/api/recovery')
}

export async function heartbeatRecoverySession(): Promise<void> {
  await request('/api/recovery/heartbeat', { method: 'POST' })
}

export async function dismissRecoveryNotice(): Promise<void> {
  await request('/api/recovery/dismiss', { method: 'POST' })
}

export async function applyRecoveryDrafts(projectId: string): Promise<{ documents: number; scripts: number }> {
  if (projectId !== activeProjectId) throw new Error(t('請先開啟草稿所屬專案。'))
  const drafts = getProjectRecoveryDrafts(projectId)
  const documents = Object.values(drafts.documents)
  const scripts = Object.values(drafts.scripts)
  await Promise.all([
    ...documents.map((draft) => request(`/api/nodes/${draft.node_id}/document`, {
      method: 'PUT',
      body: JSON.stringify({ node_id: draft.node_id, tiptap_json: draft.tiptap_json, plain_text: draft.plain_text }),
    })),
    ...scripts.map((draft) => request(`/api/nodes/${draft.node_id}/script-blocks`, { method: 'PUT', body: JSON.stringify(draft.blocks) })),
  ])
  clearProjectRecoveryDrafts(projectId)
  return { documents: documents.length, scripts: scripts.length }
}

export function discardRecoveryDrafts(projectId: string) {
  clearProjectRecoveryDrafts(projectId)
}

export async function fetchProjects(): Promise<ProjectSummary[]> {
  return request<ProjectSummary[]>('/api/projects')
}

export async function fetchProjectTemplates(): Promise<ProjectTemplate[]> {
  return request<ProjectTemplate[]>('/api/project-templates')
}

export async function saveProjectTemplate(name: string, description: string): Promise<ProjectTemplate> {
  return request<ProjectTemplate>(`/api/projects/${activeProjectId}/templates`, { method: 'POST', body: JSON.stringify({ name, description }) })
}

export async function deleteProjectTemplate(id: string): Promise<void> {
  await request(`/api/project-templates/${id}`, { method: 'DELETE' })
}

export async function browseProjectLocation(mode: 'create' | 'open', initialPath = ''): Promise<string | null> {
  const result = await request<{ selected_path: string | null }>('/api/project-locations/browse', { method: 'POST', body: JSON.stringify({ mode, initial_path: initialPath }) })
  return result.selected_path
}

export async function registerProject(path: string): Promise<ProjectSummary> {
  const project = await request<ProjectSummary>('/api/projects/register', { method: 'POST', body: JSON.stringify({ path }) })
  rememberProject(project.id)
  return project
}

export async function createProject(name: string, template: string, parentPath = ''): Promise<ProjectSummary> {
  const project = await request<ProjectSummary>('/api/projects', { method: 'POST', body: JSON.stringify({ name, template, parent_path: parentPath }) })
  rememberProject(project.id)
  return project
}

export async function openProject(id: string): Promise<void> {
  await request(`/api/projects/${id}/open`, { method: 'POST' })
  rememberProject(id)
}

export async function publishToFigma(projectId: string): Promise<FigmaPublishResult> {
  return request<FigmaPublishResult>(`/api/projects/${projectId}/publishes/figma`, { method: 'POST' })
}

export async function fetchGoogleSheetsStatus(projectId: string): Promise<GoogleSheetsStatus> {
  return request<GoogleSheetsStatus>(`/api/projects/${projectId}/publishes/google-sheets/status`)
}

export async function uploadGoogleOAuthClient(file: File): Promise<void> {
  const data = new FormData()
  data.append('file', file)
  const response = await fetch('/api/google-sheets/oauth-client', { method: 'POST', body: data })
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as { detail?: string }
    throw new Error(body.detail || t('無法匯入 Google OAuth 設定。'))
  }
}

export async function startGoogleOAuth(): Promise<string> {
  const result = await request<{ authorization_url: string }>('/api/google-sheets/oauth/start', { method: 'POST' })
  return result.authorization_url
}

export async function disconnectGoogleSheets(): Promise<void> {
  await request('/api/google-sheets/connection', { method: 'DELETE' })
}

export async function publishToGoogleSheets(
  projectId: string,
  mode: 'create_new' | 'update_existing',
  spreadsheetId = '',
): Promise<GoogleSheetsPublishResult> {
  return request<GoogleSheetsPublishResult>(`/api/projects/${projectId}/publishes/google-sheets`, {
    method: 'POST',
    body: JSON.stringify({ mode, spreadsheet_id: spreadsheetId }),
  })
}

export async function saveNodePositions(positions: { id: string; position_x: number; position_y: number }[]): Promise<void> {
  await request(`/api/projects/${activeProjectId}/node-positions`, { method: 'PUT', body: JSON.stringify({ positions }) })
}

export async function previewStoryImport(text: string, format: StoryImportFormat = 'auto'): Promise<MermaidImportPlan> {
  return request<MermaidImportPlan>(`/api/projects/${activeProjectId}/imports/preview`, { method: 'POST', body: JSON.stringify({ text, format }) })
}

export async function commitStoryImport(plan: MermaidImportPlan): Promise<MermaidImportResult> {
  return request<MermaidImportResult>(`/api/projects/${activeProjectId}/imports`, { method: 'POST', body: JSON.stringify(plan) })
}

export async function fetchMcpSettings(): Promise<McpSettings> {
  return request<McpSettings>('/api/mcp/settings')
}

export async function updateMcpSettings(mode: McpMode): Promise<McpSettings> {
  return request<McpSettings>('/api/mcp/settings', { method: 'PUT', body: JSON.stringify({ mode }) })
}

export async function fetchAgentEvents(projectId: string, since: number): Promise<{ latest: number; events: AgentEvent[] }> {
  return request<{ latest: number; events: AgentEvent[] }>(`/api/projects/${projectId}/agent-events?since=${since}`)
}
