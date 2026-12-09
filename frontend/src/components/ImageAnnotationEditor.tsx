import { useEffect, useMemo, useState } from 'react'
import { ArrowUpRight, Check, Hash, LoaderCircle, MousePointer2, Save, ScanLine, Square, Trash2, Type, X } from 'lucide-react'
import { fetchAssetAnnotations, fetchCoverAnnotations, saveAssetAnnotations } from '../api'
import type { ImageAnnotation, ImageAnnotationDocument, ImageAnnotationType } from '../types'
import { t } from '../i18n'

type Tool = 'select' | ImageAnnotationType
type Point = { x: number; y: number }

const COLORS = ['#ef4444', '#f59e0b', '#176fe5', '#22c55e', '#ffffff']
const TOOL_OPTIONS: Array<{ value: Tool; label: string; hint: string; icon: typeof MousePointer2 }> = [
  { value: 'select', label: t('選取'), hint: t('選取與編輯標註'), icon: MousePointer2 },
  { value: 'arrow', label: t('箭頭'), hint: t('拖曳指出重點'), icon: ArrowUpRight },
  { value: 'rectangle', label: t('矩形'), hint: t('框出畫面區域'), icon: Square },
  { value: 'number', label: t('編號'), hint: t('點擊放置順序'), icon: Hash },
  { value: 'text', label: t('文字'), hint: t('點擊加入說明'), icon: Type },
  { value: 'blur', label: t('模糊'), hint: t('拖曳遮蔽內容'), icon: ScanLine },
]

const TYPE_LABELS: Record<ImageAnnotationType, string> = {
  arrow: t('箭頭'), rectangle: t('矩形'), number: t('編號'), text: t('文字'), blur: t('模糊'),
}

function annotationLabel(annotation: ImageAnnotation) {
  if (annotation.type === 'number') return t('編號 {number}', { number: annotation.number })
  if (annotation.type === 'text') return annotation.text || t('文字標註')
  return TYPE_LABELS[annotation.type]
}

function clamp(value: number) {
  return Math.max(0, Math.min(1, value))
}

function dragAnnotation(type: 'arrow' | 'rectangle' | 'blur', start: Point, end: Point, color: string): ImageAnnotation {
  if (type === 'arrow') return { id: `annotation-${crypto.randomUUID()}`, type, color, x: start.x, y: start.y, x2: end.x, y2: end.y }
  return {
    id: `annotation-${crypto.randomUUID()}`,
    type,
    color,
    x: Math.min(start.x, end.x),
    y: Math.min(start.y, end.y),
    width: Math.abs(end.x - start.x),
    height: Math.abs(end.y - start.y),
  }
}

function AnnotationOverlay({ annotations, width, height, selectedId, onSelect }: {
  annotations: ImageAnnotation[]
  width: number
  height: number
  selectedId?: string | null
  onSelect?: (id: string) => void
}) {
  const strokeWidth = Math.max(3, Math.min(width, height) * 0.006)
  const fontSize = Math.max(18, Math.min(width, height) * 0.045)
  return <>
    {annotations.filter((item) => item.type === 'blur').map((item) => <button
      key={item.id}
      type="button"
      aria-label={t('選取{v1}', { v1: annotationLabel(item) })}
      className={`annotation-blur ${selectedId === item.id ? 'selected' : ''}`}
      style={{ left: `${item.x * 100}%`, top: `${item.y * 100}%`, width: `${(item.width ?? 0) * 100}%`, height: `${(item.height ?? 0) * 100}%` }}
      onPointerDown={(event) => { event.stopPropagation(); onSelect?.(item.id) }}
    />)}
    <svg className="annotation-overlay" viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <defs>{annotations.filter((item) => item.type === 'arrow').map((item) => <marker key={item.id} id={`marker-${item.id}`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill={item.color} /></marker>)}</defs>
      {annotations.filter((item) => item.type !== 'blur').map((item) => {
        const common = { onPointerDown: (event: React.PointerEvent) => { event.stopPropagation(); onSelect?.(item.id) }, className: selectedId === item.id ? 'selected' : '', style: { pointerEvents: 'all' as const, cursor: onSelect ? 'pointer' : 'default' } }
        if (item.type === 'arrow') return <line key={item.id} {...common} x1={item.x * width} y1={item.y * height} x2={(item.x2 ?? item.x) * width} y2={(item.y2 ?? item.y) * height} stroke={item.color} strokeWidth={strokeWidth} markerEnd={`url(#marker-${item.id})`} />
        if (item.type === 'rectangle') return <rect key={item.id} {...common} x={item.x * width} y={item.y * height} width={(item.width ?? 0) * width} height={(item.height ?? 0) * height} rx={strokeWidth} fill="transparent" stroke={item.color} strokeWidth={strokeWidth} />
        if (item.type === 'number') return <g key={item.id} {...common} transform={`translate(${item.x * width} ${item.y * height})`}><circle r={fontSize * .72} fill={item.color} stroke="#fff" strokeWidth={strokeWidth * .55} /><text y={fontSize * .32} textAnchor="middle" fill="#fff" fontSize={fontSize} fontWeight="800">{item.number}</text></g>
        return <text key={item.id} {...common} x={item.x * width} y={item.y * height} fill={item.color} stroke="rgba(0,0,0,.58)" strokeWidth={strokeWidth * .8} paintOrder="stroke" fontSize={fontSize} fontWeight="750">{item.text}</text>
      })}
    </svg>
  </>
}

export function ImageAnnotationEditor({ assetId, nodeId, onClose, onSaved }: {
  assetId?: string
  nodeId?: string
  onClose: () => void
  onSaved?: (count: number) => void
}) {
  const [document, setDocument] = useState<ImageAnnotationDocument | null>(null)
  const [annotations, setAnnotations] = useState<ImageAnnotation[]>([])
  const [baseline, setBaseline] = useState('[]')
  const [tool, setTool] = useState<Tool>('select')
  const [color, setColor] = useState(COLORS[0])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [drawingStart, setDrawingStart] = useState<Point | null>(null)
  const [preview, setPreview] = useState<ImageAnnotation | null>(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let current = true
    const request = assetId ? fetchAssetAnnotations(assetId) : nodeId ? fetchCoverAnnotations(nodeId) : Promise.reject(new Error(t('找不到圖片素材')))
    request.then((value) => {
      if (!current) return
      setDocument(value)
      setAnnotations(value.annotations)
      setBaseline(JSON.stringify(value.annotations))
    }).catch(() => { if (current) setError(t('這張圖片尚未納入素材庫，請重新匯入或從素材庫選擇。')) })
    return () => { current = false }
  }, [assetId, nodeId])

  const dirty = JSON.stringify(annotations) !== baseline
  const selected = annotations.find((item) => item.id === selectedId)
  const visibleAnnotations = preview ? [...annotations, preview] : annotations
  const nextNumber = useMemo(() => Math.max(0, ...annotations.filter((item) => item.type === 'number').map((item) => item.number ?? 0)) + 1, [annotations])

  const close = () => {
    if (dirty && !confirm(t('尚有未儲存的圖片標註，確定關閉？'))) return
    onClose()
  }

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable) return
      if ((event.key === 'Delete' || event.key === 'Backspace') && selectedId) {
        event.preventDefault()
        setAnnotations((items) => items.filter((item) => item.id !== selectedId))
        setSelectedId(null)
      }
      if (event.key === 'Escape') close()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [dirty, selectedId])

  const pointFromEvent = (event: React.PointerEvent<HTMLDivElement>): Point => {
    const bounds = event.currentTarget.getBoundingClientRect()
    return { x: clamp((event.clientX - bounds.left) / bounds.width), y: clamp((event.clientY - bounds.top) / bounds.height) }
  }

  const beginDraw = (event: React.PointerEvent<HTMLDivElement>) => {
    if (!document) return
    if (tool === 'select') { setSelectedId(null); return }
    const point = pointFromEvent(event)
    if (tool === 'number') {
      const item: ImageAnnotation = { id: `annotation-${crypto.randomUUID()}`, type: 'number', color, x: point.x, y: point.y, number: nextNumber }
      setAnnotations((items) => [...items, item]); setSelectedId(item.id); return
    }
    if (tool === 'text') {
      const item: ImageAnnotation = { id: `annotation-${crypto.randomUUID()}`, type: 'text', color, x: point.x, y: point.y, text: t('輸入標註') }
      setAnnotations((items) => [...items, item]); setSelectedId(item.id); setTool('select'); return
    }
    event.currentTarget.setPointerCapture(event.pointerId)
    setDrawingStart(point)
    setPreview(dragAnnotation(tool, point, point, color))
  }

  const moveDraw = (event: React.PointerEvent<HTMLDivElement>) => {
    if (!drawingStart || !['arrow', 'rectangle', 'blur'].includes(tool)) return
    setPreview(dragAnnotation(tool as 'arrow' | 'rectangle' | 'blur', drawingStart, pointFromEvent(event), color))
  }

  const finishDraw = (event: React.PointerEvent<HTMLDivElement>) => {
    if (!drawingStart || !['arrow', 'rectangle', 'blur'].includes(tool)) return
    const end = pointFromEvent(event)
    const item = dragAnnotation(tool as 'arrow' | 'rectangle' | 'blur', drawingStart, end, color)
    const distance = Math.hypot(end.x - drawingStart.x, end.y - drawingStart.y)
    if (distance >= .012) {
      setAnnotations((items) => [...items, item])
      setSelectedId(item.id)
    }
    setDrawingStart(null)
    setPreview(null)
  }

  const updateSelected = (updates: Partial<ImageAnnotation>) => {
    if (!selectedId) return
    setAnnotations((items) => items.map((item) => item.id === selectedId ? { ...item, ...updates } : item))
  }

  const save = async () => {
    if (!document || saving) return
    setSaving(true)
    setError('')
    try {
      const result = await saveAssetAnnotations(document.asset_id, annotations)
      setDocument(result)
      setAnnotations(result.annotations)
      setBaseline(JSON.stringify(result.annotations))
      onSaved?.(result.annotations.length)
    } catch {
      setError(t('標註儲存失敗，請檢查內容後再試一次。'))
    } finally {
      setSaving(false)
    }
  }

  return <div className="annotation-backdrop" role="presentation">
    <section className="annotation-editor" role="dialog" aria-modal="true" aria-label={t('圖片標註編輯器')}>
      <header className="annotation-header"><div><span className="annotation-title-icon"><ArrowUpRight size={18} /></span><span><strong>{t('圖片標註')}</strong><small>{document ? `${document.name} · ${document.width} × ${document.height}` : t('正在載入圖片…')}</small></span></div><div className="annotation-header-actions"><span className={dirty ? 'dirty' : ''}>{dirty ? t('有未儲存變更') : t('所有標註已儲存')}</span><button className="button primary" disabled={!dirty || saving || !document} onClick={() => void save()}>{saving ? <LoaderCircle className="spin" size={15} /> : <Save size={15} />}{t('儲存標註')}</button><button title={t('關閉圖片標註')} onClick={close}><X size={18} /></button></div></header>
      <div className="annotation-body">
        <aside className="annotation-tools"><strong>{t('標註工具')}</strong>{TOOL_OPTIONS.map((item) => { const Icon = item.icon; return <button key={item.value} className={tool === item.value ? 'active' : ''} onClick={() => setTool(item.value)}><span><Icon size={16} /></span><div><b>{item.label}</b><small>{item.hint}</small></div>{tool === item.value && <Check size={13} />}</button> })}<div className="annotation-colors"><strong>{t('標註顏色')}</strong><div>{COLORS.map((value) => <button key={value} aria-label={t('標註顏色 {value}', { value })} className={color === value ? 'active' : ''} style={{ backgroundColor: value }} onClick={() => { setColor(value); if (selected) updateSelected({ color: value }) }} />)}</div></div><p>{t('拖曳建立箭頭、矩形或模糊區域；點擊放置編號與文字。')}</p></aside>
        <main className="annotation-canvas-shell">
          {error && <div className="annotation-load-error"><ScanLine size={26} /><strong>{error}</strong><button onClick={close}>{t('返回')}</button></div>}
          {!error && !document && <div className="annotation-loading"><LoaderCircle className="spin" size={24} />{t('載入原圖與標註…')}</div>}
          {document && <div className="annotation-image-frame" data-tool={tool} data-testid="annotation-stage" style={{ aspectRatio: `${document.width} / ${document.height}` }} onPointerDown={beginDraw} onPointerMove={moveDraw} onPointerUp={finishDraw}><img draggable={false} src={document.url} alt={document.name} /><AnnotationOverlay annotations={visibleAnnotations} width={document.width} height={document.height} selectedId={selectedId} onSelect={(id) => { setSelectedId(id); setTool('select') }} /></div>}
          <footer><span>{t('所有座標以圖片比例保存，替換同一素材時仍會保留標註。')}</span><span>{t('{count} 個標註', { count: annotations.length })}</span></footer>
        </main>
        <aside className="annotation-layers"><header><strong>{t('標註清單')}</strong><span>{annotations.length}</span></header><div className="annotation-layer-list">{annotations.map((item, index) => <button key={item.id} className={selectedId === item.id ? 'active' : ''} onClick={() => { setSelectedId(item.id); setTool('select') }}><i style={{ background: item.type === 'blur' ? '#94a3b8' : item.color }} /><span><strong>{annotationLabel(item)}</strong><small>{t('標註 {n}', { n: index + 1 })}</small></span></button>)}{!annotations.length && <div className="annotation-empty"><ArrowUpRight size={22} /><strong>{t('尚無標註')}</strong><span>{t('從左側選擇工具開始。')}</span></div>}</div>{selected && <section className="annotation-properties"><header><strong>{t('編輯標註')}</strong><button title={t('刪除標註')} onClick={() => { setAnnotations((items) => items.filter((item) => item.id !== selected.id)); setSelectedId(null) }}><Trash2 size={14} /></button></header><label>{t('類型')}<input readOnly value={TYPE_LABELS[selected.type]} /></label>{selected.type === 'text' && <label>{t('文字')}<textarea autoFocus rows={4} maxLength={300} value={selected.text ?? ''} onChange={(event) => updateSelected({ text: event.target.value })} /></label>}{selected.type === 'number' && <label>{t('編號')}<input type="number" min={1} max={999} value={selected.number ?? 1} onChange={(event) => updateSelected({ number: Math.max(1, Math.min(999, Number(event.target.value) || 1)) })} /></label>}<label>{t('顏色')}<div className="property-colors">{COLORS.map((value) => <button key={value} aria-label={t('套用顏色 {value}', { value })} className={selected.color === value ? 'active' : ''} style={{ backgroundColor: value }} onClick={() => { setColor(value); updateSelected({ color: value }) }} />)}</div></label><small>{t('按 Delete 可刪除目前標註。')}</small></section>}</aside>
      </div>
    </section>
  </div>
}
