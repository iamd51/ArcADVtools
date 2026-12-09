import en from './locales/en'
import ja from './locales/ja'

/**
 * Lightweight UI localisation.
 *
 * Source strings are written in Traditional Chinese and double as translation keys
 * (gettext style), so `t('節點')` returns the English or Japanese entry when one exists
 * and falls back to the Chinese text otherwise. Placeholders use `{name}` syntax.
 *
 * The locale is resolved once at start-up; switching language stores the choice and
 * reloads the page, which keeps module-level label tables simple.
 */
export type Locale = 'zh-TW' | 'en' | 'ja'

export const LOCALE_STORAGE_KEY = 'arcnote-locale-v1'

export const LOCALE_OPTIONS: Array<{ id: Locale; label: string }> = [
  { id: 'en', label: 'English' },
  { id: 'ja', label: '日本語' },
  { id: 'zh-TW', label: '繁體中文' },
]

const dictionaries: Record<Locale, Record<string, string> | null> = { 'zh-TW': null, en, ja }

function isLocale(value: unknown): value is Locale {
  return value === 'zh-TW' || value === 'en' || value === 'ja'
}

export function detectLocale(): Locale {
  try {
    const stored = localStorage.getItem(LOCALE_STORAGE_KEY)
    if (isLocale(stored)) return stored
  } catch {
    // Storage can be unavailable (private mode); fall back to the browser language.
  }
  const languages = typeof navigator === 'undefined' ? [] : (navigator.languages?.length ? navigator.languages : [navigator.language])
  for (const language of languages) {
    const lower = (language || '').toLowerCase()
    if (lower.startsWith('ja')) return 'ja'
    if (lower.startsWith('zh')) return 'zh-TW'
    if (lower.startsWith('en')) return 'en'
  }
  return 'en'
}

export const locale: Locale = detectLocale()

/** BCP 47 tag for Intl / toLocaleString. */
export const intlLocale = locale === 'zh-TW' ? 'zh-TW' : locale === 'ja' ? 'ja-JP' : 'en-US'

if (typeof document !== 'undefined') document.documentElement.lang = intlLocale === 'en-US' ? 'en' : intlLocale

const active = dictionaries[locale]

/**
 * Translate a source string. A key may carry a context suffix (`'標題@heading'`) when the same
 * Chinese word needs different translations; the suffix is dropped for the Chinese fallback.
 */
export function t(key: string, vars?: Record<string, string | number | null | undefined>): string {
  const template = active?.[key] ?? key.replace(/@[\w-]+$/, '')
  if (!vars) return template
  return template.replace(/\{(\w+)\}/g, (match, name: string) => (name in vars ? String(vars[name] ?? '') : match))
}

/** Separator used when joining short lists (names, tags). */
export const listSeparator = locale === 'en' ? ', ' : '、'

export function setLocale(next: Locale): void {
  try {
    localStorage.setItem(LOCALE_STORAGE_KEY, next)
  } catch {
    // Without storage the choice cannot persist; reload would just re-detect.
    return
  }
  window.location.reload()
}
