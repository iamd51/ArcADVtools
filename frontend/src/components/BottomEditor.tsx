import { Fragment, lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { useEditor, EditorContent } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import Placeholder from '@tiptap/extension-placeholder'
import ImageExtension from '@tiptap/extension-image'
import { Table, TableCell, TableHeader, TableRow } from '@tiptap/extension-table'
import { Bold, Check, ChevronDown, ChevronUp, Columns3, Image as ImageIcon, Italic, Link as LinkIcon, Link2Off, List, ListOrdered, Plus, RefreshCw, Rows3, ScanLine, SlidersHorizontal, Table2, Trash2, Underline, Undo2, Redo2, X } from 'lucide-react'
import { fetchAssets, fetchDocument, fetchScripts, importAsset, removeAsset, replaceAsset, saveDocument, saveScripts, useAsset } from '../api'
import { storeDocumentRecoveryDraft, storeScriptRecoveryDraft } from '../recoveryDrafts'
import { useStoryStore } from '../store'
import type { AssetRecord, ScriptBlock } from '../types'
import { VariableEffectsEditor } from './VariableEffectsEditor'
import { t } from '../i18n'

const AssetPicker = lazy(() => import('./AssetPicker').then((module) => ({ default: module.AssetPicker })))
const RevisionHistoryPanel = lazy(() => import('./RevisionHistoryPanel').then((module) => ({ default: module.RevisionHistoryPanel })))
const ImageAnnotationEditor = lazy(() => import('./ImageAnnotationEditor').then((module) => ({ default: module.ImageAnnotationEditor })))

type Tab = 'design' | 'body' | 'script' | 'flow' | 'assets' | 'history'

export function BottomEditor({ mode = 'panel' }: { mode?: 'panel' | 'page' }) {
  const graph = useStoryStore((state) => state.graph)
  const selectedNodeId = useStoryStore((state) => state.selectedNodeId)
  const saveStatus = useStoryStore((state) => state.saveStatus)
  const reloadGraph = useStoryStore((state) => state.load)
  const forceSave = useStoryStore((state) => state.forceSave)
  const revisionTargetId = useStoryStore((state) => state.revisionTargetId)
  const [activeTab, setActiveTab] = useState<Tab>('body')
  const [scripts, setScripts] = useState<ScriptBlock[]>([])
  const [contentSaveState, setContentSaveState] = useState<'saved' | 'saving' | 'recovery' | 'error'>('saved')
  const [wordCount, setWordCount] = useState(0)
  const [loading, setLoading] = useState(false)
  const [assets, setAssets] = useState<AssetRecord[]>([])
  const [replacingAsset, setReplacingAsset] = useState<string | null>(null)
  const [annotatingAssetId, setAnnotatingAssetId] = useState<string | null>(null)
  const [inlinePickerOpen, setInlinePickerOpen] = useState(false)
  const [linkPanelOpen, setLinkPanelOpen] = useState(false)
  const [linkUrl, setLinkUrl] = useState('')
  const [tablePanelOpen, setTablePanelOpen] = useState(false)
  const [expandedScriptId, setExpandedScriptId] = useState<string | null>(null)
  const [contentRefreshKey, setContentRefreshKey] = useState(0)
  const [collapsed, setCollapsed] = useState(false)
  const collapsedBeforePlay = useRef<boolean | null>(null)
  // Play mode needs the canvas height; fold the panel away and restore it afterwards.
  useEffect(() => {
    if (mode !== 'panel') return
    const onPlaythrough = (event: Event) => {
      const active = Boolean((event as CustomEvent<{ active: boolean }>).detail?.active)
      if (active && collapsedBeforePlay.current === null) {
        setCollapsed((current) => { collapsedBeforePlay.current = current; return true })
      } else if (!active && collapsedBeforePlay.current !== null) {
        setCollapsed(collapsedBeforePlay.current)
        collapsedBeforePlay.current = null
      }
    }
    window.addEventListener('arcadvtools:playthrough', onPlaythrough)
    return () => window.removeEventListener('arcadvtools:playthrough', onPlaythrough)
  }, [mode])
  const documentTimer = useRef<ReturnType<typeof setTimeout>>()
  const scriptTimer = useRef<ReturnType<typeof setTimeout>>()
  const documentSnapshot = useRef<{ nodeId: string; json: Record<string, unknown>; text: string; recoveryStored: boolean } | null>(null)
  const scriptSnapshot = useRef<{ nodeId: string; blocks: ScriptBlock[]; recoveryStored: boolean } | null>(null)
  const hydratingEditor = useRef(false)
  const selectedNodeIdRef = useRef(selectedNodeId)
  const projectIdRef = useRef(graph?.project.id)
  selectedNodeIdRef.current = selectedNodeId
  projectIdRef.current = graph?.project.id
  const node = graph?.nodes.find((item) => item.id === selectedNodeId)

  useEffect(() => {
    if (revisionTargetId && selectedNodeId) setActiveTab('history')
  }, [revisionTargetId, selectedNodeId])

  const flushDocument = async () => {
    if (documentTimer.current) clearTimeout(documentTimer.current)
    documentTimer.current = undefined
    const snapshot = documentSnapshot.current
    documentSnapshot.current = null
    if (snapshot) {
      try { await saveDocument(snapshot.nodeId, snapshot.json, snapshot.text); setContentSaveState('saved') }
      catch { setContentSaveState(snapshot.recoveryStored ? 'recovery' : 'error') }
    }
  }

  const flushScripts = async () => {
    if (scriptTimer.current) clearTimeout(scriptTimer.current)
    scriptTimer.current = undefined
    const snapshot = scriptSnapshot.current
    scriptSnapshot.current = null
    if (snapshot) {
      try { await saveScripts(snapshot.nodeId, snapshot.blocks); setContentSaveState('saved') }
      catch { setContentSaveState(snapshot.recoveryStored ? 'recovery' : 'error') }
    }
  }

  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        link: { openOnClick: false, autolink: true, defaultProtocol: 'https' },
        underline: {},
      }),
      Table.configure({ resizable: true }), TableRow, TableHeader, TableCell,
      ImageExtension.configure({ allowBase64: true }),
      Placeholder.configure({ placeholder: t('開始撰寫這個節點的完整劇情……') }),
    ],
    content: '',
    editorProps: { attributes: { class: 'tiptap-editor' } },
    onUpdate: ({ editor: activeEditor }) => {
      const text = activeEditor.getText()
      setWordCount(text.replace(/\s/g, '').length)
      const activeNodeId = selectedNodeIdRef.current
      const projectId = projectIdRef.current
      if (!activeNodeId || !projectId || hydratingEditor.current) return
      if (documentTimer.current) clearTimeout(documentTimer.current)
      const json = activeEditor.getJSON() as Record<string, unknown>
      const recoveryStored = storeDocumentRecoveryDraft(projectId, activeNodeId, json, text)
      setContentSaveState('saving')
      documentSnapshot.current = { nodeId: activeNodeId, json, text, recoveryStored }
      documentTimer.current = setTimeout(() => void flushDocument(), 700)
    },
  })

  const flushCurrentDocument = async () => {
    const activeNodeId = selectedNodeIdRef.current
    if (!editor || !activeNodeId) return flushDocument()
    if (documentTimer.current) clearTimeout(documentTimer.current)
    documentTimer.current = undefined
    documentSnapshot.current = null
    const text = editor.getText()
    const recoveryStored = projectIdRef.current ? storeDocumentRecoveryDraft(projectIdRef.current, activeNodeId, editor.getJSON() as Record<string, unknown>, text) : false
    try {
      await saveDocument(activeNodeId, editor.getJSON() as Record<string, unknown>, text)
      setContentSaveState('saved')
    } catch (reason) {
      setContentSaveState(recoveryStored ? 'recovery' : 'error')
      throw reason
    }
  }

  useEffect(() => {
    if (!selectedNodeId || !editor) return
    void flushDocument()
    void flushScripts()
    let current = true
    setLoading(true)
    Promise.all([fetchDocument(selectedNodeId), fetchScripts(selectedNodeId)]).then(([document, blocks]) => {
      if (!current) return
      hydratingEditor.current = true
      try { editor.commands.setContent(document.tiptap_json, { emitUpdate: false }) }
      finally { hydratingEditor.current = false }
      setWordCount(document.plain_text.replace(/\s/g, '').length)
      setScripts(blocks)
      scriptSnapshot.current = null
      setContentSaveState('saved')
      setLoading(false)
    })
    return () => {
      current = false
      void flushDocument()
      void flushScripts()
    }
  }, [selectedNodeId, graph?.project.id, editor, contentRefreshKey])

  useEffect(() => {
    const flushForSave = (event: Event) => {
      const detail = (event as CustomEvent<{ promises: Promise<void>[] }>).detail
      detail?.promises.push(flushCurrentDocument(), flushScripts())
    }
    window.addEventListener('arcadvtools:flush-editors', flushForSave)
    return () => window.removeEventListener('arcadvtools:flush-editors', flushForSave)
  }, [editor])

  useEffect(() => {
    if (activeTab !== 'assets') return
    fetchAssets().then(setAssets).catch(() => setAssets([]))
  }, [activeTab])

  const updateScript = (id: string, key: keyof ScriptBlock, value: string) => {
    const next = scripts.map((block) => block.id === id ? { ...block, [key]: value } : block)
    setScripts(next)
    if (!selectedNodeId || !graph?.project.id) return
    const recoveryStored = storeScriptRecoveryDraft(graph.project.id, selectedNodeId, next)
    setContentSaveState('saving')
    if (scriptTimer.current) clearTimeout(scriptTimer.current)
    scriptSnapshot.current = { nodeId: selectedNodeId, blocks: next, recoveryStored }
    scriptTimer.current = setTimeout(() => void flushScripts(), 650)
  }

  const addScript = () => {
    if (!selectedNodeId) return
    const next: ScriptBlock[] = [...scripts, {
      id: `script-${crypto.randomUUID()}`, node_id: selectedNodeId, sort_order: scripts.length + 1,
      block_type: 'TALK', speaker: '', text: '', expression: '', command: '', background: '', sound: '', notes: '',
    }]
    setScripts(next)
    const recoveryStored = graph?.project.id ? storeScriptRecoveryDraft(graph.project.id, selectedNodeId, next) : false
    setContentSaveState('saving')
    scriptSnapshot.current = { nodeId: selectedNodeId, blocks: next, recoveryStored }
    void flushScripts()
  }

  const deleteScript = (id: string) => {
    if (!selectedNodeId || !confirm(t('確定刪除這一行開發腳本？'))) return
    const next = scripts.filter((block) => block.id !== id).map((block, index) => ({ ...block, sort_order: index + 1 }))
    setScripts(next)
    const recoveryStored = graph?.project.id ? storeScriptRecoveryDraft(graph.project.id, selectedNodeId, next) : false
    setContentSaveState('saving')
    setExpandedScriptId(null)
    scriptSnapshot.current = { nodeId: selectedNodeId, blocks: next, recoveryStored }
    void flushScripts()
  }

  const openLinkPanel = () => {
    setLinkUrl(String(editor?.getAttributes('link').href ?? ''))
    setLinkPanelOpen((value) => !value)
    setTablePanelOpen(false)
  }

  const applyLink = () => {
    if (!editor) return
    let href = linkUrl.trim()
    if (!href) return
    if (!/^(https?:\/\/|mailto:|#|\/)/i.test(href)) href = `https://${href}`
    editor.chain().focus().extendMarkRange('link').setLink({ href }).run()
    setLinkPanelOpen(false)
  }

  const removeLink = () => {
    editor?.chain().focus().extendMarkRange('link').unsetLink().run()
    setLinkUrl('')
    setLinkPanelOpen(false)
  }

  const insertTable = () => {
    editor?.chain().focus().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run()
    setTablePanelOpen(false)
  }

  const coverAssets = useMemo(() => graph?.nodes.filter((item) => item.cover_url) ?? [], [graph])

  const updateAssetFile = async (asset: AssetRecord, file?: File) => {
    if (!file) return
    setReplacingAsset(asset.id)
    try {
      await replaceAsset(asset.id, file)
      await reloadGraph()
      setAssets(await fetchAssets())
    } finally {
      setReplacingAsset(null)
    }
  }

  const deleteUnusedAsset = async (asset: AssetRecord) => {
    if (asset.usages.length || !confirm(t('確定刪除未使用素材「{name}」？', { name: asset.name }))) return
    await removeAsset(asset.id)
    setAssets((current) => current.filter((item) => item.id !== asset.id))
  }

  const insertExistingImage = async (asset: AssetRecord) => {
    if (!selectedNodeId || !editor) return
    const result = await useAsset(asset.id, selectedNodeId, 'body_inline')
    editor.chain().focus().setImage({ src: result.url, alt: asset.name, title: asset.name }).run()
  }

  const insertUploadedImage = async (file: File) => {
    if (!selectedNodeId || !editor) return
    try {
      const result = await importAsset(file, selectedNodeId, 'body_inline')
      editor.chain().focus().setImage({ src: result.url, alt: file.name, title: file.name }).run()
    } catch {
      const reader = new FileReader()
      reader.onload = () => editor.chain().focus().setImage({ src: String(reader.result), alt: file.name, title: file.name }).run()
      reader.readAsDataURL(file)
    }
  }

  const pasteImage = (event: React.ClipboardEvent<HTMLDivElement>) => {
    const file = Array.from(event.clipboardData.items).find((item) => item.type.startsWith('image/'))?.getAsFile()
    if (!file) return
    event.preventDefault()
    void insertUploadedImage(new File([file], file.name || t('貼上圖片-{v1}.png', { v1: Date.now() }), { type: file.type }))
  }

  if (!node) return <section className="bottom-editor empty-bottom">{t('選取節點後即可撰寫劇情與開發腳本。')}</section>

  return (
    <section className={`bottom-editor ${mode === 'page' ? 'node-page-editor' : ''} ${collapsed ? 'is-collapsed' : ''}`}>
      <div className="editor-tabs">
        <button className={activeTab === 'design' ? 'active' : ''} onClick={() => setActiveTab('design')}>{t('劇情設計')}</button>
        <button className={activeTab === 'body' ? 'active' : ''} onClick={() => setActiveTab('body')}>{t('劇情正文')}</button>
        <button className={activeTab === 'script' ? 'active' : ''} onClick={() => setActiveTab('script')}>{t('開發腳本')}</button>
        <button className={activeTab === 'flow' ? 'active' : ''} onClick={() => setActiveTab('flow')}>{t('流程與變數')}</button>
        <button className={activeTab === 'assets' ? 'active' : ''} onClick={() => setActiveTab('assets')}>{t('素材')}</button>
        <button className={activeTab === 'history' ? 'active' : ''} onClick={() => void forceSave().then(() => setActiveTab('history'))}>{t('版本紀錄')}</button>
        <span className="editor-context">{node.readable_id}　{node.title}</span>
        {mode === 'panel' && <button className="editor-collapse-button" type="button" aria-expanded={!collapsed} aria-label={collapsed ? t('展開底部編輯區') : t('收合底部編輯區')} title={collapsed ? t('展開底部編輯區') : t('收合底部編輯區')} onClick={() => setCollapsed((value) => !value)}>{collapsed ? <ChevronUp size={17} /> : <ChevronDown size={17} />}</button>}
      </div>
      {activeTab === 'design' && (
        <div className="design-grid">
          <article><span>{t('劇情摘要')}</span><p>{node.summary || t('尚未設定')}</p></article>
          <article><span>{t('場景目的')}</span><p>{node.purpose || t('尚未設定')}</p></article>
          <article><span>{t('登場與時空')}</span><p>{[node.location, node.time, node.characters].filter(Boolean).join('　／　') || t('尚未設定')}</p></article>
          <article><span>{t('開發備註')}</span><p>{node.developer_notes || t('尚未設定')}</p></article>
          {node.node_type === 'condition' && <article><span>{t('條件運算式')}</span><p>{node.condition_expression || t('尚未設定')}</p></article>}
        </div>
      )}
      {(activeTab === 'body' || activeTab === 'script') && (
        <div className={'editor-split ' + (activeTab === 'script' ? 'script-focus' : 'body-focus')}>
          <div className="prose-pane">
            <div className="format-toolbar">
              <button title={t('復原')} onClick={() => editor?.chain().focus().undo().run()}><Undo2 size={15} /></button>
              <button title={t('重做')} onClick={() => editor?.chain().focus().redo().run()}><Redo2 size={15} /></button>
              <span className="toolbar-divider-mini" />
              <select onChange={(event) => { const level = Number(event.target.value); if (!level) editor?.chain().focus().setParagraph().run(); else editor?.chain().focus().toggleHeading({ level: level as 1 | 2 | 3 }).run() }} defaultValue="0"><option value="0">{t('段落')}</option><option value="2">{t('標題@heading')}</option><option value="3">{t('小標')}</option></select>
              <button title={t('粗體')} className={editor?.isActive('bold') ? 'active' : ''} onClick={() => editor?.chain().focus().toggleBold().run()}><Bold size={15} /></button>
              <button title={t('斜體')} className={editor?.isActive('italic') ? 'active' : ''} onClick={() => editor?.chain().focus().toggleItalic().run()}><Italic size={15} /></button>
              <button title={t('底線')} className={editor?.isActive('underline') ? 'active' : ''} onClick={() => editor?.chain().focus().toggleUnderline().run()}><Underline size={15} /></button>
              <button title={t('項目清單')} className={editor?.isActive('bulletList') ? 'active' : ''} onClick={() => editor?.chain().focus().toggleBulletList().run()}><List size={15} /></button>
              <button title={t('編號清單')} className={editor?.isActive('orderedList') ? 'active' : ''} onClick={() => editor?.chain().focus().toggleOrderedList().run()}><ListOrdered size={15} /></button>
              <div className="toolbar-control">
                <button title={t('插入連結')} className={editor?.isActive('link') || linkPanelOpen ? 'active' : ''} onClick={openLinkPanel}><LinkIcon size={15} /></button>
                {linkPanelOpen && <div className="toolbar-popover link-popover" onMouseDown={(event) => event.stopPropagation()}><div><strong>{t('文字連結')}</strong><button title={t('關閉連結工具')} onClick={() => setLinkPanelOpen(false)}><X size={13} /></button></div><input autoFocus aria-label={t('連結網址')} placeholder="https://example.com" value={linkUrl} onChange={(event) => setLinkUrl(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') applyLink() }} /><footer><button className="remove" disabled={!editor?.isActive('link')} onClick={removeLink}><Link2Off size={13} />{t('移除')}</button><button className="apply" disabled={!linkUrl.trim()} onClick={applyLink}><Check size={13} />{t('套用')}</button></footer></div>}
              </div>
              <button title={t('插入圖片')} className={inlinePickerOpen ? 'active' : ''} onClick={() => setInlinePickerOpen(true)}><ImageIcon size={15} /></button>
              <div className="toolbar-control">
                <button title={t('表格工具')} className={editor?.isActive('table') || tablePanelOpen ? 'active' : ''} onClick={() => { setTablePanelOpen((value) => !value); setLinkPanelOpen(false) }}><Table2 size={15} /></button>
                {tablePanelOpen && <div className="toolbar-popover table-popover" onMouseDown={(event) => event.stopPropagation()}><strong>{editor?.isActive('table') ? t('編輯表格') : t('插入表格')}</strong>{!editor?.isActive('table') ? <button onClick={insertTable}><Table2 size={14} />{t('插入 3 × 3 表格')}</button> : <><button onClick={() => editor.chain().focus().addRowAfter().run()}><Rows3 size={14} /><Plus size={10} />{t('新增列')}</button><button onClick={() => editor.chain().focus().addColumnAfter().run()}><Columns3 size={14} /><Plus size={10} />{t('新增欄')}</button><button onClick={() => editor.chain().focus().deleteRow().run()}><Rows3 size={14} />{t('刪除列')}</button><button onClick={() => editor.chain().focus().deleteColumn().run()}><Columns3 size={14} />{t('刪除欄')}</button><button className="danger" onClick={() => { editor.chain().focus().deleteTable().run(); setTablePanelOpen(false) }}><Trash2 size={14} />{t('刪除表格')}</button></>}</div>}
              </div>
            </div>
            <div className="prose-scroll" onPasteCapture={pasteImage}>{loading ? <div className="editor-loading">{t('載入內容…')}</div> : <EditorContent editor={editor} />}</div>
            <div className="editor-status"><span>{t('字數：{count}', { count: wordCount })}</span><span className={contentSaveState === 'saved' ? saveStatus : contentSaveState}>{contentSaveState === 'error' ? t('儲存失敗，請先複製內容') : contentSaveState === 'recovery' ? t('已保留復原草稿') : contentSaveState === 'saving' || saveStatus === 'saving' ? t('儲存中…') : t('✓ 已儲存')}</span></div>
          </div>
          <div className="script-pane">
            <div className="script-title"><strong>{t('開發腳本')}</strong><button onClick={addScript}>{t('＋ 新增行')}</button></div>
            <div className="script-scroll">
              <table><thead><tr><th>{t('行號')}</th><th>{t('類型')}</th><th>{t('角色@speaker')}</th><th>{t('內容')}</th><th>{t('背景')}</th><th>{t('音效')}</th><th aria-label={t('演出詳情')} /></tr></thead>
                <tbody>{scripts.map((block, index) => <Fragment key={block.id}>
                  <tr className={expandedScriptId === block.id ? 'expanded' : ''}>
                    <td>{index + 1}</td>
                    <td><select value={block.block_type} onChange={(event) => updateScript(block.id, 'block_type', event.target.value)}><option>TALK</option><option>ACT</option><option>NARRATION</option><option>BG</option><option>BGM</option><option>SE</option><option>CHOICE</option><option>COMMAND</option></select></td>
                    <td><input list="character-options" value={block.speaker} onChange={(event) => updateScript(block.id, 'speaker', event.target.value)} /></td>
                    <td><textarea rows={1} value={block.text} onChange={(event) => updateScript(block.id, 'text', event.target.value)} /></td>
                    <td><input list="location-options" value={block.background} onChange={(event) => updateScript(block.id, 'background', event.target.value)} /></td>
                    <td><input value={block.sound} onChange={(event) => updateScript(block.id, 'sound', event.target.value)} /></td>
                    <td><button className="script-detail-button" title={t('編輯第 {v1} 行演出欄位', { v1: index + 1 })} onClick={() => setExpandedScriptId((value) => value === block.id ? null : block.id)}><SlidersHorizontal size={13} /></button></td>
                  </tr>
                  {expandedScriptId === block.id && <tr className="script-detail-row"><td colSpan={7}><div className="script-detail-grid"><label>{t('表情／姿勢')}<input value={block.expression} onChange={(event) => updateScript(block.id, 'expression', event.target.value)} placeholder={t('例如：困惑、微笑、轉身')} /></label><label>{t('演出指令')}<textarea rows={2} value={block.command} onChange={(event) => updateScript(block.id, 'command', event.target.value)} placeholder={t('例如：camera shake 0.3')} /></label><label>{t('製作備註')}<textarea rows={2} value={block.notes} onChange={(event) => updateScript(block.id, 'notes', event.target.value)} placeholder={t('交付給程式、美術或配音的備註')} /></label><button className="delete-script-row" onClick={() => deleteScript(block.id)}><Trash2 size={13} />{t('刪除此行')}</button></div></td></tr>}
                </Fragment>)}</tbody>
              </table>
              <datalist id="character-options">{graph?.characters.map((item) => <option key={item.id} value={item.name} />)}</datalist>
              <datalist id="location-options">{graph?.locations.map((item) => <option key={item.id} value={item.name} />)}</datalist>
              {!scripts.length && <div className="empty-script"><p>{t('這個節點還沒有開發腳本。')}</p><button onClick={addScript}>{t('新增第一行')}</button></div>}
            </div>
          </div>
        </div>
      )}
      {activeTab === 'flow' && <VariableEffectsEditor nodeId={node.id} />}
      {activeTab === 'history' && <Suspense fallback={<div className="revision-detail-empty">{t('載入版本工具…')}</div>}><RevisionHistoryPanel nodeId={node.id} initialRevisionId={revisionTargetId ?? ''} onBeforeAction={forceSave} onRestored={async () => { await reloadGraph(); setContentRefreshKey((value) => value + 1) }} /></Suspense>}
      {activeTab === 'assets' && <div className="asset-library-grid">
        {(assets.length ? assets : coverAssets.map((item) => ({ id: item.id, name: item.title, url: String(item.cover_url), thumbnail_url: String(item.cover_url), kind: 'scene', width: 0, height: 0, status: item.status, annotation_count: 0, usages: [{ entity_id: item.id, usage_role: 'cover', label: `${item.readable_id} ${item.title}` }] }))).map((asset) => (
          <figure key={asset.id}>
            <img src={asset.thumbnail_url} alt={asset.name} loading="lazy" decoding="async" />
            <figcaption><strong>{asset.name}</strong><span>{asset.usages.length ? asset.usages.map((usage) => usage.label).join('、') : t('尚未引用')}</span><button className="annotate-asset" onClick={() => setAnnotatingAssetId(asset.id)}><ScanLine size={12} />{t('圖片標註')}{asset.annotation_count > 0 && <i>{asset.annotation_count}</i>}</button><label className="replace-asset"><RefreshCw size={12} />{replacingAsset === asset.id ? t('替換中…') : t('替換所有引用')}<input hidden type="file" accept="image/*" disabled={replacingAsset === asset.id} onChange={(event) => void updateAssetFile(asset, event.target.files?.[0])} /></label>{!asset.usages.length && <button className="delete-unused-asset" onClick={() => void deleteUnusedAsset(asset)}><Trash2 size={12} />{t('刪除未使用素材')}</button>}</figcaption>
          </figure>
        ))}
      </div>}
      {inlinePickerOpen && <Suspense fallback={null}><AssetPicker open title={t('插入正文圖片')} confirmLabel={t('插入圖片')} onClose={() => setInlinePickerOpen(false)} onSelect={insertExistingImage} onUpload={insertUploadedImage} /></Suspense>}
      {annotatingAssetId && <Suspense fallback={null}><ImageAnnotationEditor assetId={annotatingAssetId} onClose={() => setAnnotatingAssetId(null)} onSaved={(count) => setAssets((items) => items.map((item) => item.id === annotatingAssetId ? { ...item, annotation_count: count } : item))} /></Suspense>}
    </section>
  )
}
