import type { ScriptBlock } from './types'

const STORAGE_KEY = 'arcnote-recovery-drafts-v1'
const MAX_DOCUMENT_CHARACTERS = 1_500_000

export interface RecoveryDocumentDraft {
  node_id: string
  tiptap_json: Record<string, unknown>
  plain_text: string
  updated_at: string
}

export interface RecoveryScriptDraft {
  node_id: string
  blocks: ScriptBlock[]
  updated_at: string
}

export interface ProjectRecoveryDrafts {
  documents: Record<string, RecoveryDocumentDraft>
  scripts: Record<string, RecoveryScriptDraft>
}

interface RecoveryDraftStore {
  version: 1
  projects: Record<string, ProjectRecoveryDrafts>
}

function emptyStore(): RecoveryDraftStore {
  return { version: 1, projects: {} }
}

function readStore(): RecoveryDraftStore {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '') as RecoveryDraftStore
    return saved?.version === 1 && saved.projects && typeof saved.projects === 'object' ? saved : emptyStore()
  } catch {
    return emptyStore()
  }
}

function writeStore(store: RecoveryDraftStore): boolean {
  try {
    if (Object.keys(store.projects).length === 0) localStorage.removeItem(STORAGE_KEY)
    else localStorage.setItem(STORAGE_KEY, JSON.stringify(store))
    return true
  } catch {
    // A very large inline image can exceed WebView storage. Normal API saving continues.
    return false
  }
}

function ensureProject(store: RecoveryDraftStore, projectId: string): ProjectRecoveryDrafts {
  return store.projects[projectId] ??= { documents: {}, scripts: {} }
}

function removeEmptyProject(store: RecoveryDraftStore, projectId: string) {
  const project = store.projects[projectId]
  if (project && Object.keys(project.documents).length === 0 && Object.keys(project.scripts).length === 0) delete store.projects[projectId]
}

export function storeDocumentRecoveryDraft(projectId: string, nodeId: string, tiptapJson: Record<string, unknown>, plainText: string): boolean {
  const draft: RecoveryDocumentDraft = { node_id: nodeId, tiptap_json: tiptapJson, plain_text: plainText, updated_at: new Date().toISOString() }
  if (JSON.stringify(draft).length > MAX_DOCUMENT_CHARACTERS) return false
  const store = readStore()
  ensureProject(store, projectId).documents[nodeId] = draft
  return writeStore(store)
}

export function storeScriptRecoveryDraft(projectId: string, nodeId: string, blocks: ScriptBlock[]): boolean {
  const store = readStore()
  ensureProject(store, projectId).scripts[nodeId] = { node_id: nodeId, blocks, updated_at: new Date().toISOString() }
  return writeStore(store)
}

export function clearDocumentRecoveryDraft(projectId: string, nodeId: string) {
  const store = readStore()
  if (!store.projects[projectId]) return
  delete store.projects[projectId].documents[nodeId]
  removeEmptyProject(store, projectId)
  writeStore(store)
}

export function clearScriptRecoveryDraft(projectId: string, nodeId: string) {
  const store = readStore()
  if (!store.projects[projectId]) return
  delete store.projects[projectId].scripts[nodeId]
  removeEmptyProject(store, projectId)
  writeStore(store)
}

export function clearProjectRecoveryDrafts(projectId: string) {
  const store = readStore()
  delete store.projects[projectId]
  writeStore(store)
}

export function getProjectRecoveryDrafts(projectId: string): ProjectRecoveryDrafts {
  const project = readStore().projects[projectId]
  return project ?? { documents: {}, scripts: {} }
}

export function getRecoveryDraftSummary(projectId: string) {
  const drafts = getProjectRecoveryDrafts(projectId)
  const values = [...Object.values(drafts.documents), ...Object.values(drafts.scripts)]
  const updatedAt = values.reduce((latest, item) => item.updated_at > latest ? item.updated_at : latest, '')
  return {
    documentCount: Object.keys(drafts.documents).length,
    scriptCount: Object.keys(drafts.scripts).length,
    updatedAt,
    hasDrafts: values.length > 0,
  }
}
