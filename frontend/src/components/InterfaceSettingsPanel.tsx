import { useState } from 'react'
import { Check, Eye, Type } from 'lucide-react'
import { applyInterfaceFontScale, INTERFACE_FONT_SCALE_OPTIONS, readInterfaceFontScale, type InterfaceFontScale } from '../interfaceFontScale'

export function InterfaceSettingsPanel() {
  const [scale, setScale] = useState<InterfaceFontScale>(readInterfaceFontScale)

  const selectScale = (next: InterfaceFontScale) => {
    setScale(next)
    applyInterfaceFontScale(next)
  }

  return (
    <section className="interface-settings" aria-labelledby="interface-font-size-title">
      <header>
        <span><Type size={20} /></span>
        <div><strong id="interface-font-size-title">介面字體大小</strong><p>放大選單、側欄、節點、表格與編輯器文字，不影響畫布縮放。</p></div>
      </header>
      <div className="font-scale-options" role="radiogroup" aria-label="介面字體大小">
        {INTERFACE_FONT_SCALE_OPTIONS.map((option) => (
          <button key={option.id} type="button" role="radio" aria-checked={scale === option.id} aria-label={`${option.label} ${option.percent}%`} className={scale === option.id ? 'active' : ''} onClick={() => selectScale(option.id)}>
            <span><strong>{option.label}</strong><small>{option.percent}%</small></span>
            <em>{option.description}</em>
            {scale === option.id ? <Check size={14} /> : null}
          </button>
        ))}
      </div>
      <div className="font-scale-preview"><Eye size={18} /><div><strong>文字預覽：幽町奇譚</strong><p>選擇後立即套用，重新開啟程式也會保留。</p></div></div>
    </section>
  )
}
