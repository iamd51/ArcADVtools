import { Fragment, lazy, Suspense, useEffect, useRef, useState } from 'react'
import { ArchiveRestore, BookOpenText, CheckCircle2, ChevronDown, Download, FileDown, FileSpreadsheet, FileText, GitBranchPlus, Globe2, HardDriveDownload, Image as ImageIcon, LoaderCircle, MapPin, MessageSquareText, Paperclip, Plus, Save, Search, Users, Variable as VariableIcon, X } from 'lucide-react'
import { publishToFigma, restoreProject, searchProject } from '../api'
import { STORY_NODE_TYPE_OPTIONS } from '../nodeTypes'
import { useStoryStore } from '../store'
import type { RailSection } from '../store'
import type { SearchResult, SearchResultKind } from '../types'
import { ProjectManager } from './ProjectManager'
import { t } from '../i18n'

const StoryImportDialog = lazy(() => import('./StoryImportDialog').then((module) => ({ default: module.StoryImportDialog })))
const GoogleSheetsPublishDialog = lazy(() => import('./GoogleSheetsPublishDialog').then((module) => ({ default: module.GoogleSheetsPublishDialog })))

const searchKindLabels: Record<SearchResultKind, string> = {
  node: t('節點'), document: t('劇情正文'), script: t('開發腳本'), character: t('角色'), location: t('地點'), variable: t('變數'), asset: t('素材'), attachment: t('附件'),
}

function SearchKindIcon({ kind }: { kind: SearchResultKind }) {
  if (kind === 'document') return <FileText size={15} />
  if (kind === 'script') return <MessageSquareText size={15} />
  if (kind === 'character') return <Users size={15} />
  if (kind === 'location') return <MapPin size={15} />
  if (kind === 'variable') return <VariableIcon size={15} />
  if (kind === 'asset') return <ImageIcon size={15} />
  if (kind === 'attachment') return <Paperclip size={15} />
  return <BookOpenText size={15} />
}

function FigmaMark({ size = 16 }: { size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 18 24"><path fill="#F24E1E" d="M1 0h8v8H5a4 4 0 0 1-4-4Z"/><path fill="#FF7262" d="M9 0h4a4 4 0 0 1 0 8H9Z"/><path fill="#A259FF" d="M1 8h8v8H5a4 4 0 0 1-4-4Z"/><path fill="#1ABCFE" d="M9 8h4a4 4 0 1 1-4 4Z"/><path fill="#0ACF83" d="M1 16h8v4a4 4 0 0 1-8 0Z"/></svg>
}

export function TopBar() {
  const graph = useStoryStore((state) => state.graph)
  const saveStatus = useStoryStore((state) => state.saveStatus)
  const search = useStoryStore((state) => state.search)
  const setSearch = useStoryStore((state) => state.setSearch)
  const selectNode = useStoryStore((state) => state.selectNode)
  const openResource = useStoryStore((state) => state.openResource)
  const addNode = useStoryStore((state) => state.addNode)
  const forceSave = useStoryStore((state) => state.forceSave)
  const runValidation = useStoryStore((state) => state.runValidation)
  const loadGraph = useStoryStore((state) => state.load)
  const requestCanvasFocus = useStoryStore((state) => state.requestCanvasFocus)
  const [importOpen, setImportOpen] = useState(false)
  const [newMenuOpen, setNewMenuOpen] = useState(false)
  const [exportMenuOpen, setExportMenuOpen] = useState(false)
  const [restoring, setRestoring] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const [searching, setSearching] = useState(false)
  const [figmaPublishing, setFigmaPublishing] = useState(false)
  const [googleSheetsOpen, setGoogleSheetsOpen] = useState(false)
  const [figmaNotice, setFigmaNotice] = useState<{ message: string; error?: boolean } | null>(null)
  const [searchResults, setSearchResults] = useState<SearchResult[]>([])
  const [activeResult, setActiveResult] = useState(0)
  const menuRef = useRef<HTMLDivElement>(null)
  const restoreRef = useRef<HTMLInputElement>(null)
  const searchRef = useRef<HTMLDivElement>(null)
  const searchInputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const handleKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'f') {
        event.preventDefault()
        setSearchOpen(true)
        searchInputRef.current?.focus()
        searchInputRef.current?.select()
      }
      if (event.key === 'Escape' && searchOpen) setSearchOpen(false)
    }
    const handlePointer = (event: PointerEvent) => {
      if (!searchRef.current?.contains(event.target as globalThis.Node)) setSearchOpen(false)
    }
    window.addEventListener('keydown', handleKey)
    window.addEventListener('pointerdown', handlePointer)
    return () => { window.removeEventListener('keydown', handleKey); window.removeEventListener('pointerdown', handlePointer) }
  }, [searchOpen])

  useEffect(() => {
    const value = search.trim()
    setActiveResult(0)
    if (!value) { setSearchResults([]); setSearching(false); return }
    let current = true
    setSearching(true)
    const timer = window.setTimeout(() => {
      searchProject(value).then((results) => { if (current) setSearchResults(results) }).finally(() => { if (current) setSearching(false) })
    }, 180)
    return () => { current = false; window.clearTimeout(timer) }
  }, [search])

  const openSearchResult = (result: SearchResult) => {
    if (result.node_id) {
      openResource('結構')
      selectNode(result.node_id)
    } else {
      const sections: Partial<Record<SearchResultKind, RailSection>> = { character: '角色', location: '地點', variable: '變數', asset: '素材' }
      const section = sections[result.kind]
      if (section) openResource(section, result.id)
    }
    setSearchOpen(false)
    setSearch('')
  }

  const handleSearchKey = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown') { event.preventDefault(); setActiveResult((value) => Math.min(value + 1, searchResults.length - 1)) }
    if (event.key === 'ArrowUp') { event.preventDefault(); setActiveResult((value) => Math.max(value - 1, 0)) }
    if (event.key === 'Enter' && searchResults[activeResult]) { event.preventDefault(); openSearchResult(searchResults[activeResult]) }
  }

  const download = (kind: 'html' | 'xlsx' | 'pdf') => {
    window.location.href = `/api/projects/${graph?.project.id}/exports/${kind}`
  }

  const restoreBackup = async (file?: File) => {
    if (!file) return
    setRestoring(true)
    try {
      const result = await restoreProject(file)
      alert(t('備份已安全還原到：\n{restored_path}', { restored_path: result.restored_path }))
    } catch {
      alert('無法還原這個備份，請確認檔案是有效的 .storyzip。')
    } finally {
      setRestoring(false)
      if (restoreRef.current) restoreRef.current.value = ''
    }
  }

  const publishFigma = async () => {
    const projectId = graph?.project.id
    if (!projectId || figmaPublishing) return
    const figmaTab = window.open('about:blank', '_blank')
    setFigmaPublishing(true)
    setFigmaNotice(null)
    try {
      await forceSave()
      const result = await publishToFigma(projectId)
      setFigmaNotice({ message: t('已發佈 {node_count} 個節點、{edge_count} 條連線。請在 Figma 執行「敘事工坊接收器」。', { node_count: result.node_count, edge_count: result.edge_count }) })
      if (figmaTab) figmaTab.location.replace(result.figma_url)
      else window.open(result.figma_url, '_blank', 'noopener,noreferrer')
    } catch (error) {
      figmaTab?.close()
      setFigmaNotice({ message: error instanceof Error ? error.message : t('無法建立 Figma 發佈快照。'), error: true })
    } finally {
      setFigmaPublishing(false)
    }
  }

  return (
    <header className="topbar">
      <div className="brand-block">
        <div className="brand-mark" aria-hidden="true">{t('羽')}</div>
        <div><strong>{t('敘事工坊')}</strong><span>v0.1.8</span></div>
      </div>
      <ProjectManager />
      <div className="new-node-wrap" ref={menuRef}>
        <button className="button primary" onClick={() => setNewMenuOpen((value) => !value)}><Plus size={18} />{t('新增節點')}</button>
        {newMenuOpen && (
          <div className="dropdown-menu new-node-menu">
            {STORY_NODE_TYPE_OPTIONS.map((item) => <button key={item.value} onClick={() => { void addNode(item.value); setNewMenuOpen(false) }}><i style={{ background: item.color }} /><span><strong>{item.label}</strong><small>{item.description}</small></span></button>)}
            <button className="new-node-import" onClick={() => { setImportOpen(true); setNewMenuOpen(false) }}><GitBranchPlus size={16} /><span><strong>{t('從規劃匯入…')}</strong><small>{t('貼上章節大綱或 Mermaid 流程圖，自動產生節點、連線並排版')}</small></span></button>
          </div>
        )}
      </div>
      <button className="button" onClick={() => void forceSave()}><Save size={17} />{t('儲存')}</button>
      <div className="export-wrap">
        <button className="button" onClick={() => setExportMenuOpen((value) => !value)}><Download size={17} />{t('匯出')}<ChevronDown size={14} /></button>
        {exportMenuOpen && <div className="dropdown-menu export-menu">
          <button onClick={() => { download('html'); setExportMenuOpen(false) }}><Globe2 size={15} />{t('離線 HTML')}</button>
          <button onClick={() => { download('xlsx'); setExportMenuOpen(false) }}><FileSpreadsheet size={15} />{t('Excel 開發資料')}</button>
          <button onClick={() => { window.location.href = `/api/projects/${graph?.project.id}/backup`; setExportMenuOpen(false) }}><HardDriveDownload size={15} />{t('建立 .storyzip 備份')}</button>
          <button disabled={restoring} onClick={() => restoreRef.current?.click()}><ArchiveRestore size={15} />{restoring ? t('還原中…') : t('還原備份到新位置')}</button>
          <input ref={restoreRef} hidden type="file" accept=".storyzip" onChange={(event) => void restoreBackup(event.target.files?.[0])} />
        </div>}
      </div>
      <button className="button" onClick={() => download('html')}><Globe2 size={17} />{t('發布唯讀網頁')}</button>
      <button className="button sheet" disabled={!graph} onClick={() => setGoogleSheetsOpen(true)}><FileSpreadsheet size={17} />Google Sheets</button>
      <button className="button pdf" onClick={() => download('pdf')}><FileDown size={17} />PDF</button>
      <button className="button figma" disabled={figmaPublishing || !graph} onClick={() => void publishFigma()}>{figmaPublishing ? <LoaderCircle className="spin" size={17} /> : <FigmaMark size={17} />}{figmaPublishing ? t('發佈中…') : 'Figma'}</button>
      <button className="button check" onClick={() => void runValidation()}><CheckCircle2 size={17} />{t('檢查流程')}</button>
      <div className="search-wrap" ref={searchRef}>
        <label className={`searchbox ${searchOpen ? 'active' : ''}`}><Search size={16} /><input ref={searchInputRef} value={search} onFocus={() => setSearchOpen(true)} onKeyDown={handleSearchKey} onChange={(event) => { setSearch(event.target.value); setSearchOpen(true) }} placeholder={t('搜尋節點／素材')} role="combobox" aria-expanded={searchOpen} aria-controls="project-search-results" />{search ? <button type="button" title={t('清除搜尋')} onClick={() => { setSearch(''); searchInputRef.current?.focus() }}><X size={13} /></button> : <kbd>Ctrl+F</kbd>}</label>
        {searchOpen && <div className="search-results" id="project-search-results">
          {!search.trim() ? <div className="search-hint"><Search size={18} /><strong>{t('搜尋整個專案')}</strong><span>{t('節點、正文、腳本、角色、地點、變數與素材')}</span></div> : searching ? <div className="search-hint"><LoaderCircle className="spin" size={18} /><span>{t('正在搜尋…')}</span></div> : searchResults.length ? <><div className="search-result-summary"><span>{t('找到 {count} 筆結果', { count: searchResults.length })}</span><small>{t('↑↓ 選取　Enter 開啟')}</small></div><div className="search-result-scroll">{searchResults.map((result, index) => <Fragment key={`${result.kind}-${result.id}`}>{(index === 0 || searchResults[index - 1].kind !== result.kind) && <div className="search-group-title">{searchKindLabels[result.kind]}</div>}<button className={activeResult === index ? 'active' : ''} onMouseEnter={() => setActiveResult(index)} onClick={() => openSearchResult(result)}>{result.thumbnail_url ? <img src={result.thumbnail_url} alt="" loading="lazy" decoding="async" /> : <span className={`search-kind-icon kind-${result.kind}`}><SearchKindIcon kind={result.kind} /></span>}<span className="search-result-copy"><span><strong>{result.title}</strong><small>{result.subtitle}</small></span><em>{result.excerpt || result.subtitle}</em></span></button></Fragment>)}</div></> : <div className="search-hint"><Search size={18} /><strong>{t('找不到「{query}」', { query: search.trim() })}</strong><span>{t('試試節點編號、角色名稱或正文中的關鍵字')}</span></div>}
        </div>}
      </div>
      <div className={`save-state ${saveStatus}`}>
        <CheckCircle2 size={14} />
        <span>{saveStatus === 'saving' ? t('儲存中') : saveStatus === 'error' ? t('儲存失敗') : t('已自動儲存')}</span>
        <time>{new Date().toLocaleTimeString('zh-TW', { hour: '2-digit', minute: '2-digit' })}</time>
      </div>
      {figmaNotice && <div className={`figma-publish-notice ${figmaNotice.error ? 'error' : ''}`} role="status" aria-live="polite"><FigmaMark size={16} /><span>{figmaNotice.message}</span><button title={t('關閉通知')} onClick={() => setFigmaNotice(null)}><X size={14} /></button></div>}
      {importOpen && graph && <Suspense fallback={null}><StoryImportDialog graph={graph} onBeforeImport={forceSave} onClose={() => setImportOpen(false)} onImported={async (result) => {
        await loadGraph()
        if (result.node_ids[0]) selectNode(result.node_ids[0])
        requestCanvasFocus(result.node_ids)
        setImportOpen(false)
      }} /></Suspense>}
      {googleSheetsOpen && graph && <Suspense fallback={null}><GoogleSheetsPublishDialog projectId={graph.project.id} projectName={graph.project.name} onBeforePublish={forceSave} onClose={() => setGoogleSheetsOpen(false)} /></Suspense>}
    </header>
  )
}
