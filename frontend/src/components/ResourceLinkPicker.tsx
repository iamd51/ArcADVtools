import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, ChevronDown, Search, X } from 'lucide-react'
import { t } from '../i18n'

type PickerItem = { id: string; name: string; meta?: string }

export function ResourceLinkPicker({ items, value, mode, placeholder, searchPlaceholder, onChange }: {
  items: PickerItem[]
  value: string[]
  mode: 'single' | 'multiple'
  placeholder: string
  searchPlaceholder: string
  onChange: (ids: string[]) => void
}) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const rootRef = useRef<HTMLDivElement>(null)
  const selectedItems = useMemo(() => {
    const itemById = new Map(items.map((item) => [item.id, item]))
    return value.map((id) => itemById.get(id)).filter((item): item is PickerItem => Boolean(item))
  }, [items, value])
  const filteredItems = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase('zh-TW')
    if (!needle) return items
    return items.filter((item) => `${item.name} ${item.meta ?? ''}`.toLocaleLowerCase('zh-TW').includes(needle))
  }, [items, query])

  useEffect(() => {
    if (!open) return
    const close = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])

  const toggle = (id: string) => {
    if (mode === 'single') {
      onChange([id])
      setOpen(false)
      setQuery('')
      return
    }
    onChange(value.includes(id) ? value.filter((item) => item !== id) : [...value, id])
  }

  return (
    <div className={`resource-link-picker ${open ? 'open' : ''}`} ref={rootRef}>
      <div className="resource-link-control">
        <div className="resource-link-values">
          {selectedItems.length ? selectedItems.map((item) => (
            <span className="resource-link-chip" key={item.id}>{item.name}<button type="button" title={t('移除{name}', { name: item.name })} onClick={() => onChange(value.filter((id) => id !== item.id))}><X size={11} /></button></span>
          )) : <span className="resource-link-placeholder">{placeholder}</span>}
        </div>
        <button type="button" className="resource-link-toggle" aria-expanded={open} title={t('搜尋並選擇')} onClick={() => setOpen((current) => !current)}><ChevronDown size={14} /></button>
      </div>
      {open && <div className="resource-link-menu">
        <label><Search size={14} /><input autoFocus value={query} onChange={(event) => setQuery(event.target.value)} placeholder={searchPlaceholder} /></label>
        <div className="resource-link-options">
          {!filteredItems.length && <div className="resource-link-empty">{t('沒有符合的資料，請先到左側資料區建立。')}</div>}
          {filteredItems.map((item) => {
            const selected = value.includes(item.id)
            return <button type="button" className={selected ? 'selected' : ''} key={item.id} onClick={() => toggle(item.id)}><span><strong>{item.name}</strong>{item.meta && <small>{item.meta}</small>}</span>{selected && <Check size={14} />}</button>
          })}
        </div>
        {mode === 'multiple' && <div className="resource-link-menu-footer"><span>{t('已選 {count} 個角色', { count: selectedItems.length })}</span><button type="button" onClick={() => { setOpen(false); setQuery('') }}>{t('完成')}</button></div>}
      </div>}
    </div>
  )
}
