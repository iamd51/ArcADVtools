import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowRight, Download, FileText, GitBranch, ImagePlus, Link2, LoaderCircle, Paperclip, Pin, ScanLine, Trash2, X } from 'lucide-react'
import { fetchAttachments, fetchCoverAnnotations, importAsset, removeAttachment, uploadAttachment, useAsset } from '../api'
import { STORY_NODE_TYPE_OPTIONS } from '../nodeTypes'
import { useStoryStore } from '../store'
import type { NodeAttachment, StoryNodeData } from '../types'
import { ResourceLinkPicker } from './ResourceLinkPicker'
import { t } from '../i18n'

const AssetPicker = lazy(() => import('./AssetPicker').then((module) => ({ default: module.AssetPicker })))
const ImageAnnotationEditor = lazy(() => import('./ImageAnnotationEditor').then((module) => ({ default: module.ImageAnnotationEditor })))

function Field({ label, children, wide = false }: { label: string; children: React.ReactNode; wide?: boolean }) {
  return <label className={`inspector-field ${wide ? 'wide' : ''}`}><span>{label}</span>{children}</label>
}

export function Inspector() {
  const graph = useStoryStore((state) => state.graph)
  const selectedNodeId = useStoryStore((state) => state.selectedNodeId)
  const selectedEdgeId = useStoryStore((state) => state.selectedEdgeId)
  const updateNode = useStoryStore((state) => state.updateNode)
  const updateEdge = useStoryStore((state) => state.updateEdge)
  const selectNode = useStoryStore((state) => state.selectNode)
  const selectEdge = useStoryStore((state) => state.selectEdge)
  const deleteSelected = useStoryStore((state) => state.deleteSelected)
  const fileRef = useRef<HTMLInputElement>(null)
  const attachmentRef = useRef<HTMLInputElement>(null)
  const [uploading, setUploading] = useState(false)
  const [attachmentBusy, setAttachmentBusy] = useState(false)
  const [attachments, setAttachments] = useState<NodeAttachment[]>([])
  const [assetPickerOpen, setAssetPickerOpen] = useState(false)
  const [annotationEditorOpen, setAnnotationEditorOpen] = useState(false)
  const [annotationCount, setAnnotationCount] = useState(0)
  const node = graph?.nodes.find((item) => item.id === selectedNodeId)
  const edge = graph?.edges.find((item) => item.id === selectedEdgeId)

  useEffect(() => {
    if (!selectedNodeId) { setAttachments([]); return }
    let current = true
    fetchAttachments(selectedNodeId).then((items) => { if (current) setAttachments(items) }).catch(() => { if (current) setAttachments([]) })
    return () => { current = false }
  }, [selectedNodeId])

  useEffect(() => {
    if (!selectedNodeId || !node?.cover_url) { setAnnotationCount(0); return }
    let current = true
    fetchCoverAnnotations(selectedNodeId).then((value) => { if (current) setAnnotationCount(value.annotations.length) }).catch(() => { if (current) setAnnotationCount(0) })
    return () => { current = false }
  }, [node?.cover_url, selectedNodeId])

  const flow = useMemo(() => {
    if (!graph || !node) return { prev: [], next: [] }
    return {
      prev: graph.edges.filter((edge) => edge.target_node_id === node.id).map((edge) => graph.nodes.find((item) => item.id === edge.source_node_id)).filter(Boolean) as StoryNodeData[],
      next: graph.edges.filter((edge) => edge.source_node_id === node.id).map((edge) => graph.nodes.find((item) => item.id === edge.target_node_id)).filter(Boolean) as StoryNodeData[],
    }
  }, [graph, node])

  if (edge && graph) {
    const source = graph.nodes.find((item) => item.id === edge.source_node_id)
    const target = graph.nodes.find((item) => item.id === edge.target_node_id)
    return <aside className="inspector edge-inspector">
      <div className="inspector-title"><strong>{t('連線屬性')}</strong><span><Pin size={14} /><button title={t('關閉連線屬性')} onClick={() => selectEdge(null)}><X size={15} /></button></span></div>
      <div className="inspector-scroll">
        <section className="edge-overview"><span><GitBranch size={18} /></span><div><strong>{source?.readable_id ?? t('未知來源')} <ArrowRight size={13} /> {target?.readable_id ?? t('未知目標')}</strong><small>{t('設定分支標籤與成立條件')}</small></div></section>
        <section className="inspector-section fields-grid">
          <Field label={t('來源節點')}><div className="token-field"><button onClick={() => source && selectNode(source.id)}>{source ? `${source.readable_id}　${source.title}` : t('節點已遺失')}</button></div></Field>
          <Field label={t('目標節點')}><div className="token-field"><button onClick={() => target && selectNode(target.id)}>{target ? `${target.readable_id}　${target.title}` : t('節點已遺失')}</button></div></Field>
          <Field label={t('連線類型')}><select value={edge.edge_type} onChange={(event) => void updateEdge(edge.id, { edge_type: event.target.value })}><option value="normal">{t('一般流程')}</option><option value="condition">{t('條件分支')}</option><option value="choice">{t('選項分支')}</option><option value="reference">{t('關聯／待確認（不計入流程）')}</option></select></Field>
          <Field label={t('顯示標籤')}><input value={edge.label} onChange={(event) => void updateEdge(edge.id, { label: event.target.value })} placeholder={t('例如：是、否、接受')} /></Field>
          {(edge.edge_type === 'condition' || edge.condition_expression) && <Field label={t('條件運算式')} wide><textarea rows={3} value={edge.condition_expression} onChange={(event) => void updateEdge(edge.id, { condition_expression: event.target.value })} placeholder={t('例如：has_key == true')} /></Field>}
        </section>
        <section className="edge-help"><strong>{t('操作提示')}</strong><p>{t('在畫布切換到「選取」模式後點擊連線；按 Delete 也能刪除目前連線。')}</p></section>
        <section className="danger-section"><button onClick={() => { if (confirm(t('確定刪除這條連線？'))) void deleteSelected() }}><Trash2 size={15} />{t('刪除連線')}</button></section>
      </div>
    </aside>
  }

  if (!node || !graph) {
    return <aside className="inspector empty-inspector"><div className="inspector-title"><strong>{t('節點屬性')}</strong></div><div><Link2 size={30} /><strong>{t('尚未選取節點')}</strong><p>{t('從路線圖或左側樹狀清單選擇一個節點。')}</p></div></aside>
  }

  const change = (key: keyof StoryNodeData, value: string) => updateNode(node.id, { [key]: value })

  const uploadCover = async (file?: File) => {
    if (!file) return
    setUploading(true)
    try {
      const asset = await importAsset(file, node.id, 'cover')
      updateNode(node.id, { cover_url: asset.url })
    } catch {
      const reader = new FileReader()
      reader.onload = () => updateNode(node.id, { cover_url: String(reader.result) })
      reader.readAsDataURL(file)
    } finally {
      setUploading(false)
    }
  }

  const chooseCover = async (assetId: string) => {
    const result = await useAsset(assetId, node.id, 'cover')
    updateNode(node.id, { cover_url: result.url })
  }

  const addAttachment = async (file?: File) => {
    if (!file || !node) return
    setAttachmentBusy(true)
    try {
      const item = await uploadAttachment(node.id, file)
      setAttachments((current) => [...current, item])
    } finally {
      setAttachmentBusy(false)
      if (attachmentRef.current) attachmentRef.current.value = ''
    }
  }

  const deleteAttachment = async (id: string) => {
    await removeAttachment(id)
    setAttachments((current) => current.filter((item) => item.id !== id))
  }

  return (
    <aside className="inspector">
      <div className="inspector-title"><strong>{t('節點屬性')}</strong><span><Pin size={14} /><X size={15} /></span></div>
      <div className="inspector-scroll">
        <section className="inspector-section fields-grid">
          <Field label={t('節點 ID')}><input value={node.readable_id} onChange={(event) => change('readable_id', event.target.value)} /></Field>
          <Field label={t('標題')}><input value={node.title} onChange={(event) => change('title', event.target.value)} /></Field>
          <Field label={t('類型')}><select value={node.node_type} onChange={(event) => change('node_type', event.target.value)}>{node.node_type === 'info' && <option value="info">{t('舊版資訊')}</option>}{STORY_NODE_TYPE_OPTIONS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></Field>
          <Field label={t('狀態')}><select value={node.status} onChange={(event) => change('status', event.target.value)}><option value="draft">{t('草稿')}</option><option value="in_progress">{t('進行中')}</option><option value="review">{t('待確認')}</option><option value="final">{t('已定稿')}</option></select></Field>
          <Field label={t('前置節點')}><div className="token-field">{flow.prev.length ? flow.prev.map((item) => <button key={item.id} onClick={() => selectNode(item.id)}>{item.readable_id}　{item.title}</button>) : <span>{t('無')}</span>}</div></Field>
          <Field label={t('下一節點')}><div className="token-field">{flow.next.length ? flow.next.map((item) => <button key={item.id} onClick={() => selectNode(item.id)}>{item.readable_id}　{item.title}</button>) : <span>{t('無')}</span>}</div></Field>
          <Field label={t('地點@field')}><ResourceLinkPicker mode="single" items={graph.locations.map((item) => ({ id: item.id, name: item.name, meta: item.region }))} value={node.location_id ? [node.location_id] : []} placeholder={t('選擇地點')} searchPlaceholder={t('搜尋地點或區域')} onChange={(ids) => updateNode(node.id, { location_id: ids[0] ?? null })} /></Field>
          <Field label={t('時間')}><input value={node.time} onChange={(event) => change('time', event.target.value)} placeholder={t('設定時間')} /></Field>
          <Field label={t('登場人物')}><ResourceLinkPicker mode="multiple" items={graph.characters.map((item) => ({ id: item.id, name: item.name, meta: item.role }))} value={node.character_ids ?? []} placeholder={t('選擇登場角色')} searchPlaceholder={t('搜尋角色或劇情定位')} onChange={(character_ids) => updateNode(node.id, { character_ids })} /></Field>
          <Field label={t('劇情摘要')} wide><textarea rows={3} value={node.summary} onChange={(event) => change('summary', event.target.value)} /></Field>
          <Field label={t('本段目的')} wide><textarea rows={2} value={node.purpose} onChange={(event) => change('purpose', event.target.value)} /></Field>
          <Field label={t('開發備註')} wide><textarea rows={2} value={node.developer_notes} onChange={(event) => change('developer_notes', event.target.value)} /></Field>
          {node.node_type === 'condition' && <Field label={t('條件運算式')} wide><input value={node.condition_expression ?? ''} onChange={(event) => change('condition_expression', event.target.value)} /></Field>}
        </section>
        <section className="asset-section">
          <h3>{t('插入圖片')} <small>{t('（場景參考）')}</small></h3>
          <div className="asset-row">
            {node.cover_url ? (
              <div className="cover-preview"><img src={node.cover_url} alt={t('{title}場景參考', { title: node.title })} /><button title={t('移除封面')} onClick={() => updateNode(node.id, { cover_url: '' })}><Trash2 size={15} /></button></div>
            ) : <div className="cover-placeholder"><ImagePlus size={24} /><span>{t('尚無封面')}</span></div>}
            <button className="dropzone" onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); void uploadCover(event.dataTransfer.files[0]) }} onClick={() => fileRef.current?.click()}><ImagePlus size={22} /><span>{uploading ? t('匯入中…') : t('拖曳圖片到這裡\n／點擊選擇圖片')}</span></button>
            <input ref={fileRef} hidden type="file" accept="image/*" onChange={(event) => void uploadCover(event.target.files?.[0])} />
          </div>
          <div className="asset-section-actions"><button className="asset-library-button" onClick={() => setAssetPickerOpen(true)}><ImagePlus size={14} />{t('從素材庫選擇')}</button>{node.cover_url && <button className="annotation-open-button" onClick={() => setAnnotationEditorOpen(true)}><ScanLine size={14} />{t('標註圖片')}{annotationCount > 0 && <i>{annotationCount}</i>}</button>}</div>
        </section>
        <section className="attachment-section">
          <h3>{t('附件')}</h3>
          <button className="button" disabled={attachmentBusy} onClick={() => attachmentRef.current?.click()}>{attachmentBusy ? <LoaderCircle className="spin" size={15} /> : <Paperclip size={15} />}{t('新增附件')}</button>
          <input ref={attachmentRef} hidden type="file" onChange={(event) => void addAttachment(event.target.files?.[0])} />
          {!attachments.length && <span>{t('尚未新增附件')}</span>}
          {!!attachments.length && <div className="attachment-list">{attachments.map((item) => (
            <div key={item.id}><FileText size={14} /><span title={item.name}>{item.name}<small>{Math.max(1, Math.ceil(item.size / 1024))} KB</small></span><a href={item.download_url} title={t('下載附件')}><Download size={14} /></a><button title={t('刪除附件')} onClick={() => void deleteAttachment(item.id)}><Trash2 size={14} /></button></div>
          ))}</div>}
        </section>
        <section className="danger-section"><button onClick={() => { if (confirm(t('確定刪除 {readable_id} {title}？相關連線也會移除。', { readable_id: node.readable_id, title: node.title }))) void deleteSelected() }}><Trash2 size={15} />{t('刪除節點')}</button></section>
      </div>
      {assetPickerOpen && <Suspense fallback={null}><AssetPicker open title={t('選擇節點封面')} confirmLabel={t('套用封面')} onClose={() => setAssetPickerOpen(false)} onSelect={(asset) => chooseCover(asset.id)} onUpload={uploadCover} /></Suspense>}
      {annotationEditorOpen && <Suspense fallback={null}><ImageAnnotationEditor nodeId={node.id} onClose={() => setAnnotationEditorOpen(false)} onSaved={setAnnotationCount} /></Suspense>}
    </aside>
  )
}
