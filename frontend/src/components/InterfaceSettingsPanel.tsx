import { useState } from 'react'
import { Check, Eye, Languages, Type } from 'lucide-react'
import { applyInterfaceFontScale, INTERFACE_FONT_SCALE_OPTIONS, readInterfaceFontScale, type InterfaceFontScale } from '../interfaceFontScale'
import { locale, LOCALE_OPTIONS, setLocale, t } from '../i18n'

export function InterfaceSettingsPanel() {
  const [scale, setScale] = useState<InterfaceFontScale>(readInterfaceFontScale)

  const selectScale = (next: InterfaceFontScale) => {
    setScale(next)
    applyInterfaceFontScale(next)
  }

  return (
    <>
    <section className="interface-settings" aria-labelledby="interface-language-title">
      <header>
        <span><Languages size={20} /></span>
        <div><strong id="interface-language-title">Language / 言語 / 語言</strong><p>{t('切換介面語言，套用後會重新載入畫面；專案內容不會被翻譯。')}</p></div>
      </header>
      <div className="font-scale-options language-options" role="radiogroup" aria-label="Language">
        {LOCALE_OPTIONS.map((option) => (
          <button key={option.id} type="button" role="radio" lang={option.id} aria-checked={locale === option.id} className={locale === option.id ? 'active' : ''} onClick={() => { if (option.id !== locale) setLocale(option.id) }}>
            <span><strong>{option.label}</strong></span>
            {locale === option.id ? <Check size={14} /> : null}
          </button>
        ))}
      </div>
    </section>
    <section className="interface-settings" aria-labelledby="interface-font-size-title">
      <header>
        <span><Type size={20} /></span>
        <div><strong id="interface-font-size-title">{t('介面字體大小')}</strong><p>{t('放大選單、側欄、節點、表格與編輯器文字，不影響畫布縮放。')}</p></div>
      </header>
      <div className="font-scale-options" role="radiogroup" aria-label={t('介面字體大小')}>
        {INTERFACE_FONT_SCALE_OPTIONS.map((option) => (
          <button key={option.id} type="button" role="radio" aria-checked={scale === option.id} aria-label={`${option.label} ${option.percent}%`} className={scale === option.id ? 'active' : ''} onClick={() => selectScale(option.id)}>
            <span><strong>{option.label}</strong><small>{option.percent}%</small></span>
            <em>{option.description}</em>
            {scale === option.id ? <Check size={14} /> : null}
          </button>
        ))}
      </div>
      <div className="font-scale-preview"><Eye size={18} /><div><strong>{t('文字預覽：幽町奇譚')}</strong><p>{t('選擇後立即套用，重新開啟程式也會保留。')}</p></div></div>
    </section>
    </>
  )
}
