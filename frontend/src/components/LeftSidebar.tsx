import { useEffect, useMemo, useState } from 'react'
import { ArrowDown, ArrowUp, ArrowUpRight, BookOpen, Box, Check, ChevronDown, ChevronRight, Circle, FileClock, FileImage, Filter, Folder, FolderOpen, GitFork, MapPin, Pencil, Plus, Search, Settings, Trash2, Users, Variable as VariableIcon, X } from 'lucide-react'
import { STORY_NODE_TYPE_OPTIONS } from '../nodeTypes'
import { useStoryStore } from '../store'
import type { RailSection } from '../store'
import type { Character, Location, StoryNodeData, Variable } from '../types'
import { BackupSettingsPanel } from './BackupSettingsPanel'
import { InterfaceSettingsPanel } from './InterfaceSettingsPanel'
import { McpSettingsPanel } from './McpSettingsPanel'
import { t } from '../i18n'

const railItems: Array<{ label: RailSection | '版本'; icon: typeof GitFork }> = [
  { label: '結構', icon: GitFork },
  { label: '版本', icon: FileClock },
  { label: '素材', icon: FileImage },
  { label: '角色', icon: Users },
  { label: '地點', icon: MapPin },
  { label: '變數', icon: VariableIcon },
  { label: '設定', icon: Settings },
]

type ResourceItem = Character | Location | Variable
type ResourceField = { key: string; label: string; kind?: 'input' | 'textarea' | 'select'; options?: Array<{ value: string; label: string }> }

function ResourcePanel({ items, icon: Icon, emptyText, fields, focusedId, nodes = [], usageLabel, onAdd, onSave, onDelete, onOpenNode }: {
  items: ResourceItem[]
  icon: typeof Users
  emptyText: string
  fields: ResourceField[]
  focusedId?: string | null
  nodes?: StoryNodeData[]
  usageLabel?: string
  onAdd: () => Promise<string | null>
  onSave: (item: ResourceItem) => Promise<void>
  onDelete: (id: string) => Promise<void>
  onOpenNode?: (id: string) => void
}) {
  const [query, setQuery] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(items[0]?.id ?? null)
  const selected = items.find((item) => item.id === selectedId) ?? items[0] ?? null
  const [draft, setDraft] = useState<ResourceItem | null>(selected)
  const filteredItems = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase('zh-TW')
    if (!needle) return items
    return items.filter((item) => Object.values(item).join(' ').toLocaleLowerCase('zh-TW').includes(needle))
  }, [items, query])
  const usageIds = draft && 'usage_node_ids' in draft && Array.isArray(draft.usage_node_ids) ? draft.usage_node_ids : []
  const usageNodes = useMemo(() => {
    if (!usageIds.length) return []
    const idSet = new Set(usageIds)
    return nodes.filter((node) => idSet.has(node.id)).sort((a, b) => a.readable_id.localeCompare(b.readable_id, 'zh-TW'))
  }, [nodes, usageIds])

  useEffect(() => { setDraft(selected) }, [selected])
  useEffect(() => { if (focusedId && items.some((item) => item.id === focusedId)) setSelectedId(focusedId) }, [focusedId, items])

  const add = async () => {
    const id = await onAdd()
    if (id) setSelectedId(id)
  }

  const remove = async () => {
    if (!draft || !window.confirm(t('確定刪除「{name}」？', { name: draft.name }))) return
    if (usageIds.length) return
    await onDelete(draft.id)
    setSelectedId(null)
  }

  if (!items.length) {
    return <div className="empty-section"><Icon size={28} /><strong>{emptyText}</strong><p>{t('建立第一筆資料後，就能在節點與腳本中統一使用。')}</p><button className="small-primary" onClick={() => void add()}><Plus size={14} />{t('新增')}</button></div>
  }

  return (
    <div className="reference-panel">
      <div className="reference-list">
        <label className="reference-search"><Search size={13} /><input aria-label={t('搜尋')} value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t('搜尋名稱或資料內容')} /></label>
        {!filteredItems.length && <div className="reference-no-results">{t('沒有符合「{query}」的資料', { query })}</div>}
        {filteredItems.map((item) => (
          <button key={item.id} className={selected?.id === item.id ? 'active' : ''} onClick={() => setSelectedId(item.id)}>
            <span className="reference-avatar" aria-hidden="true">{item.name.slice(0, 1)}</span><span><strong>{item.name}</strong><small>{'role' in item ? item.role || t('尚未設定定位') : 'region' in item ? item.region || t('尚未設定區域') : `${item.data_type} · ${item.initial_value}`}</small></span>{'usage_count' in item && <em>{item.usage_count ?? 0}</em>}
          </button>
        ))}
      </div>
      {draft && (
        <form className="reference-editor" onSubmit={(event) => { event.preventDefault(); void onSave(draft) }}>
          <div className="reference-card-heading"><span className="reference-card-avatar">{draft.name.slice(0, 1)}</span><div><strong>{draft.name}</strong><small>{'role' in draft ? draft.role || t('尚未設定定位') : 'region' in draft ? draft.region || t('尚未設定區域') : t('專案變數')}</small></div></div>
          {fields.map((field) => (
            <label key={field.key}>{field.label}
              {field.kind === 'textarea' ? (
                <textarea rows={3} value={String((draft as unknown as Record<string, unknown>)[field.key] ?? '')} onChange={(event) => setDraft({ ...draft, [field.key]: event.target.value })} />
              ) : field.kind === 'select' ? (
                <select value={String((draft as unknown as Record<string, unknown>)[field.key] ?? '')} onChange={(event) => setDraft({ ...draft, [field.key]: event.target.value })}>
                  {field.options?.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                </select>
              ) : (
                <input value={String((draft as unknown as Record<string, unknown>)[field.key] ?? '')} onChange={(event) => setDraft({ ...draft, [field.key]: event.target.value })} />
              )}
            </label>
          ))}
          {usageLabel && <section className="reference-usage"><header><strong>{usageLabel}</strong><span>{t('{count} 個節點', { count: usageNodes.length })}</span></header>{usageNodes.length ? <div>{usageNodes.map((node) => <button type="button" key={node.id} onClick={() => onOpenNode?.(node.id)}><span><strong>{node.readable_id}　{node.title}</strong><small>{node.summary || t('尚未填寫摘要')}</small></span><ArrowUpRight size={13} /></button>)}</div> : <p>{t('尚未關聯任何節點。')}</p>}</section>}
          {usageIds.length > 0 && <p className="reference-delete-hint">{t('若要刪除此資料，請先從上列節點解除關聯。')}</p>}
          <div className="reference-actions"><button type="button" className="danger" disabled={usageIds.length > 0} title={usageIds.length ? t('仍有節點使用此資料') : t('刪除此資料')} onClick={() => void remove()}><Trash2 size={14} />{t('刪除')}</button><button type="submit" className="small-primary"><Check size={14} />{t('儲存')}</button></div>
        </form>
      )}
    </div>
  )
}

const statusOptions = [
  { value: 'draft', label: t('草稿') }, { value: 'in_progress', label: t('進行中') }, { value: 'review', label: t('審閱中') }, { value: 'final', label: t('已定稿') },
]

export function LeftSidebar() {
  const graph = useStoryStore((state) => state.graph)
  const selectedNodeId = useStoryStore((state) => state.selectedNodeId)
  const selectNode = useStoryStore((state) => state.selectNode)
  const search = useStoryStore((state) => state.search.trim().toLowerCase())
  const addNode = useStoryStore((state) => state.addNode)
  const addChapter = useStoryStore((state) => state.addChapter)
  const editChapter = useStoryStore((state) => state.editChapter)
  const deleteChapter = useStoryStore((state) => state.deleteChapter)
  const moveChapter = useStoryStore((state) => state.moveChapter)
  const openNodePage = useStoryStore((state) => state.openNodePage)
  const addCharacter = useStoryStore((state) => state.addCharacter)
  const editCharacter = useStoryStore((state) => state.editCharacter)
  const deleteCharacter = useStoryStore((state) => state.deleteCharacter)
  const addLocation = useStoryStore((state) => state.addLocation)
  const editLocation = useStoryStore((state) => state.editLocation)
  const deleteLocation = useStoryStore((state) => state.deleteLocation)
  const addVariable = useStoryStore((state) => state.addVariable)
  const editVariable = useStoryStore((state) => state.editVariable)
  const deleteVariable = useStoryStore((state) => state.deleteVariable)
  const activeRail = useStoryStore((state) => state.activeRail)
  const focusedResourceId = useStoryStore((state) => state.focusedResourceId)
  const openResource = useStoryStore((state) => state.openResource)
  const openRevisionCenter = useStoryStore((state) => state.openRevisionCenter)
  const [expanded, setExpanded] = useState<Record<string, boolean>>({ 'chapter-1': true })
  const [editingChapterId, setEditingChapterId] = useState<string | null>(null)
  const [chapterTitle, setChapterTitle] = useState('')
  const [chapterError, setChapterError] = useState('')

  const matchingNodes = useMemo(() => {
    if (!graph) return []
    if (!search) return graph.nodes
    return graph.nodes.filter((node) => `${node.readable_id} ${node.title} ${node.summary} ${node.location} ${node.characters}`.toLowerCase().includes(search))
  }, [graph, search])

  const beginEditChapter = (id: string, title: string) => { setEditingChapterId(id); setChapterTitle(title); setChapterError('') }
  const saveChapterTitle = async () => {
    const chapter = graph?.chapters.find((row) => row.id === editingChapterId)
    if (!chapter || !chapterTitle.trim()) return
    await editChapter({ ...chapter, title: chapterTitle.trim() })
    setEditingChapterId(null)
  }
  const createNewChapter = async () => {
    const id = await addChapter()
    if (id) beginEditChapter(id, t('新章節'))
  }
  const removeChapterRow = async (id: string) => {
    if (!window.confirm(t('確定刪除這個空章節？'))) return
    setChapterError((await deleteChapter(id)) ?? '')
  }

  const addCurrent = () => {
    if (activeRail === '結構') return void addNode()
    if (activeRail === '角色') return void addCharacter()
    if (activeRail === '地點') return void addLocation()
    if (activeRail === '變數') return void addVariable()
  }

  const renderPanel = () => {
    if (!graph) return <div className="empty-section"><strong>{t('正在載入專案…')}</strong></div>
    if (activeRail === '角色') return <ResourcePanel items={graph.characters} icon={Users} emptyText={t('尚無角色')} focusedId={focusedResourceId} nodes={graph.nodes} usageLabel={t('出場節點')} onOpenNode={openNodePage} onAdd={addCharacter} onSave={(item) => editCharacter(item as Character)} onDelete={deleteCharacter} fields={[{ key: 'name', label: t('角色名稱') }, { key: 'role', label: t('劇情定位') }, { key: 'status', label: t('狀態'), kind: 'select', options: statusOptions }, { key: 'description', label: t('角色簡介'), kind: 'textarea' }, { key: 'notes', label: t('開發備註'), kind: 'textarea' }]} />
    if (activeRail === '地點') return <ResourcePanel items={graph.locations} icon={MapPin} emptyText={t('尚無地點')} focusedId={focusedResourceId} nodes={graph.nodes} usageLabel={t('使用節點')} onOpenNode={openNodePage} onAdd={addLocation} onSave={(item) => editLocation(item as Location)} onDelete={deleteLocation} fields={[{ key: 'name', label: t('地點名稱') }, { key: 'region', label: t('所屬區域') }, { key: 'status', label: t('狀態'), kind: 'select', options: statusOptions }, { key: 'description', label: t('場景描述'), kind: 'textarea' }, { key: 'notes', label: t('開發備註'), kind: 'textarea' }]} />
    if (activeRail === '變數') return <ResourcePanel items={graph.variables} icon={VariableIcon} emptyText={t('尚無變數')} focusedId={focusedResourceId} onAdd={addVariable} onSave={(item) => editVariable(item as Variable)} onDelete={deleteVariable} fields={[{ key: 'name', label: t('變數名稱') }, { key: 'data_type', label: t('資料型態'), kind: 'select', options: [{ value: 'boolean', label: t('布林值') }, { value: 'integer', label: t('整數') }, { value: 'string', label: t('文字') }] }, { key: 'initial_value', label: t('初始值') }, { key: 'description', label: t('用途說明'), kind: 'textarea' }]} />
    if (activeRail === '設定') return <div className="settings-panel"><InterfaceSettingsPanel /><McpSettingsPanel /><BackupSettingsPanel /></div>
    if (activeRail !== '結構') return <div className="empty-section"><Box size={28} /><strong>{activeRail}</strong><p>{t('這個資料區將在下一階段繼續擴充。')}</p></div>
    return (
      <>
        <div className="project-tree-title"><BookOpen size={17} /><strong>{graph.project.name}</strong><button title={t('新增章節')} onClick={() => void createNewChapter()}><Plus size={15} /></button></div>
        {chapterError && <div className="chapter-error"><span>{chapterError}</span><button onClick={() => setChapterError('')}><X size={12} /></button></div>}
        <div className="tree-scroll">
          {[...graph.chapters].sort((a, b) => a.sort_order - b.sort_order).map((chapter, chapterIndex) => {
            const chapterNodes = matchingNodes.filter((node) => node.chapter_id === chapter.id)
            const isOpen = expanded[chapter.id] || !!search
            return (
              <div className="chapter-group" key={chapter.id}>
                <div className="chapter-row-wrap">
                  <button className="chapter-row" onClick={() => setExpanded((value) => ({ ...value, [chapter.id]: !isOpen }))}>
                    {isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}{isOpen ? <FolderOpen size={15} /> : <Folder size={15} />}
                    {editingChapterId === chapter.id ? <input autoFocus value={chapterTitle} onClick={(event) => event.stopPropagation()} onChange={(event) => setChapterTitle(event.target.value)} onBlur={() => void saveChapterTitle()} onKeyDown={(event) => { if (event.key === 'Enter') void saveChapterTitle(); if (event.key === 'Escape') setEditingChapterId(null) }} /> : <span>{chapter.title}</span>}
                  </button>
                  <div className="chapter-actions"><button disabled={chapterIndex === 0} title={t('上移')} onClick={() => void moveChapter(chapter.id, -1)}><ArrowUp size={12} /></button><button disabled={chapterIndex === graph.chapters.length - 1} title={t('下移')} onClick={() => void moveChapter(chapter.id, 1)}><ArrowDown size={12} /></button><button title={t('重新命名')} onClick={() => beginEditChapter(chapter.id, chapter.title)}><Pencil size={12} /></button><button title={t('刪除章節')} onClick={() => void removeChapterRow(chapter.id)}><Trash2 size={12} /></button></div>
                </div>
                {isOpen && chapterNodes.map((node) => (
                  <button key={node.id} className={`tree-node ${selectedNodeId === node.id ? 'active' : ''}`} title={t('按兩下開啟完整編輯頁面')} onClick={() => selectNode(node.id)} onDoubleClick={() => openNodePage(node.id)}><Circle size={12} className={`type-${node.node_type}`} /><span className="tree-id">{node.readable_id}</span><span>{node.title}</span></button>
                ))}
              </div>
            )
          })}
          <div className="library-links"><button onClick={() => openResource('角色')}><Users size={16} />{t('角色')} <small>{graph.characters.length}</small></button><button onClick={() => openResource('地點')}><MapPin size={16} />{t('地點')} <small>{graph.locations.length}</small></button><button onClick={() => openResource('變數')}><VariableIcon size={16} />{t('變數')} <small>{graph.variables.length}</small></button><button onClick={() => openResource('素材')}><Box size={16} />{t('素材庫')}</button></div>
        </div>
        <div className="outline-stats"><strong>{t('大綱統計')}</strong><dl className="node-type-stats"><div className="stat-total"><dt>{t('節點總數')}</dt><dd>{graph.nodes.length}</dd></div>{STORY_NODE_TYPE_OPTIONS.map((type) => <div key={type.value}><dt><i style={{ background: type.color }} />{type.shortLabel}</dt><dd>{graph.nodes.filter((node) => node.node_type === type.value).length}</dd></div>)}</dl></div>
      </>
    )
  }

  return (
    <aside className={`left-shell ${activeRail !== '結構' ? 'rail-panel-open' : ''}`}>
      <nav className="icon-rail" aria-label={t('主要功能')}>{railItems.map(({ label, icon: Icon }) => <button key={label} className={activeRail === label ? 'active' : ''} onClick={() => label === '版本' ? openRevisionCenter() : openResource(label)}><Icon size={20} /><span>{t(label)}</span></button>)}</nav>
      <div className="structure-panel"><div className="panel-title"><strong>{activeRail === '結構' ? t('專案結構') : t(activeRail)}</strong><span><Filter size={15} />{!['素材', '設定'].includes(activeRail) && <button title={t('新增{item}', { item: activeRail === '結構' ? t('節點') : t(activeRail) })} onClick={addCurrent}><Plus size={16} /></button>}</span></div>{renderPanel()}</div>
    </aside>
  )
}
