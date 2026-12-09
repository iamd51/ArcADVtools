import { t } from './i18n'
export const INTERFACE_FONT_SCALE_STORAGE_KEY = 'arcnote-interface-font-scale-v1'

export const INTERFACE_FONT_SCALE_OPTIONS = [
  { id: 'standard', label: t('標準'), percent: 100, description: t('接近原本的介面大小') },
  { id: 'comfortable', label: t('舒適'), percent: 115, description: t('日常使用建議') },
  { id: 'large', label: t('大字'), percent: 130, description: t('更容易閱讀') },
  { id: 'extra-large', label: t('特大'), percent: 145, description: t('適合遠距與老花眼') },
] as const

export type InterfaceFontScale = typeof INTERFACE_FONT_SCALE_OPTIONS[number]['id']

const validScales = new Set<InterfaceFontScale>(INTERFACE_FONT_SCALE_OPTIONS.map((option) => option.id))

export function readInterfaceFontScale(): InterfaceFontScale {
  try {
    const stored = localStorage.getItem(INTERFACE_FONT_SCALE_STORAGE_KEY) as InterfaceFontScale | null
    return stored && validScales.has(stored) ? stored : 'comfortable'
  } catch {
    return 'comfortable'
  }
}

export function applyInterfaceFontScale(scale: InterfaceFontScale): void {
  document.documentElement.dataset.fontScale = scale
  try {
    localStorage.setItem(INTERFACE_FONT_SCALE_STORAGE_KEY, scale)
  } catch {
    // The setting still applies for this session when storage is unavailable.
  }
}
