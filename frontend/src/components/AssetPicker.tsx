import { useEffect, useRef, useState } from 'react'
import { Check, ImagePlus, LoaderCircle, Search, Upload, X } from 'lucide-react'
import { fetchAssets } from '../api'
import type { AssetRecord } from '../types'
import { t } from '../i18n'

export function AssetPicker({ open, title, confirmLabel, onClose, onSelect, onUpload }: {
  open: boolean
  title: string
  confirmLabel: string
  onClose: () => void
  onSelect: (asset: AssetRecord) => Promise<void>
  onUpload: (file: File) => Promise<void>
}) {
  const [assets, setAssets] = useState<AssetRecord[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!open) return
    setLoading(true)
    setSelectedId(null)
    fetchAssets().then(setAssets).catch(() => setAssets([])).finally(() => setLoading(false))
  }, [open])

  if (!open) return null
  const visible = assets.filter((asset) => `${asset.name} ${asset.kind} ${asset.status}`.toLowerCase().includes(search.trim().toLowerCase()))
  const selected = assets.find((asset) => asset.id === selectedId)
  const choose = async () => {
    if (!selected) return
    setBusy(true)
    try { await onSelect(selected); onClose() } finally { setBusy(false) }
  }
  const upload = async (file?: File) => {
    if (!file) return
    setBusy(true)
    try { await onUpload(file); onClose() } finally { setBusy(false); if (fileRef.current) fileRef.current.value = '' }
  }

  return (
    <div className="asset-picker-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section className="asset-picker" role="dialog" aria-modal="true" aria-label={title}>
        <header><div><ImagePlus size={19} /><span><strong>{title}</strong><small>{t('從專案素材庫選擇，或匯入新的圖片')}</small></span></div><button title={t('關閉')} onClick={onClose}><X size={17} /></button></header>
        <div className="asset-picker-tools"><label><Search size={14} /><input aria-label={t('搜尋素材')} placeholder={t('搜尋圖片名稱')} value={search} onChange={(event) => setSearch(event.target.value)} /></label><button disabled={busy} onClick={() => fileRef.current?.click()}><Upload size={14} />{t('從電腦匯入')}</button><input ref={fileRef} hidden type="file" accept="image/*" onChange={(event) => void upload(event.target.files?.[0])} /></div>
        <div className="asset-picker-grid">
          {loading && <div className="asset-picker-empty"><LoaderCircle className="spin" size={22} />{t('載入素材庫…')}</div>}
          {!loading && !visible.length && <div className="asset-picker-empty"><ImagePlus size={24} />{t('找不到可用圖片')}</div>}
          {!loading && visible.map((asset) => <button key={asset.id} className={selectedId === asset.id ? 'selected' : ''} onClick={() => setSelectedId(asset.id)}><span className="asset-picker-image"><img src={asset.thumbnail_url} alt={asset.name} loading="lazy" decoding="async" />{selectedId === asset.id && <i><Check size={14} /></i>}</span><strong>{asset.name}</strong><small>{asset.width} × {asset.height} · {t('{count} 個引用', { count: asset.usages.length })}{asset.annotation_count > 0 ? t(' · {annotation_count} 標註', { annotation_count: asset.annotation_count }) : ''}</small></button>)}
        </div>
        <footer><span>{selected ? t('已選擇：{name}', { name: selected.name }) : t('尚未選擇素材')}</span><button onClick={onClose}>{t('取消')}</button><button className="primary" disabled={!selected || busy} onClick={() => void choose()}>{busy ? <LoaderCircle className="spin" size={14} /> : <Check size={14} />}{confirmLabel}</button></footer>
      </section>
    </div>
  )
}
