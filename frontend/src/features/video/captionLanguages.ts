// Caption track language (S2 UX follow-up): the dropdown's languages, the
// language-tag check and the regional-forms rule. The language is metadata:
// it marks which language a subtitle track is in, so AI Kinz can warn about
// font and regional character support. It does not translate, detect speech
// or make subtitles. The rules mirror studio_api/video/timeline.valid_language
// and fonts.regional.

export interface LanguageOption { code: string; label: string }

/** Common languages, in menu order. "Other…" (a custom code) is always added last by the menu. */
export const LANGUAGES: LanguageOption[] = [
  { code: 'en', label: 'English' },
  { code: 'ms', label: 'Bahasa Melayu' },
  { code: 'zh-Hans', label: 'Chinese (Simplified)' },
  { code: 'zh-Hant', label: 'Chinese (Traditional)' },
  { code: 'yue', label: 'Cantonese' },
  { code: 'ta', label: 'Tamil' },
  { code: 'id', label: 'Indonesian' },
  { code: 'th', label: 'Thai' },
  { code: 'vi', label: 'Vietnamese' },
  { code: 'ja', label: 'Japanese' },
  { code: 'ko', label: 'Korean' },
  { code: 'hi', label: 'Hindi' },
  { code: 'ar', label: 'Arabic' },
  { code: 'es', label: 'Spanish' },
  { code: 'fr', label: 'French' },
  { code: 'de', label: 'German' },
  { code: 'pt-BR', label: 'Portuguese (Brazil)' },
]
export const OTHER = '__other__'
export const LANG_MAX = 35

// S2's rule: every value it accepted stays valid, so older projects still load.
const LANG_S2 = /^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$/
// A defined subset of BCP 47 (not every valid tag): a 2–3 letter language, an optional 4-letter
// Script, an optional REGION (2 letters or 3 digits) and at most two variants, case-insensitive.
// Extended language subtags, extensions (-u-, -t-), private use (-x-) and irregular tags are refused.
// validLanguage checks a stored value; typed input goes through canonicalLanguage first, which turns
// "_" into "-", so "en_US" typed in the field is stored as "en-US".
const LANG_BCP47 = /^[A-Za-z]{2,3}(-[A-Za-z]{4})?(-(?:[A-Za-z]{2}|[0-9]{3}))?(-(?:[A-Za-z0-9]{5,8}|[0-9][A-Za-z0-9]{3})){0,2}$/

export const validLanguage = (v: string) => v.length <= LANG_MAX && (LANG_S2.test(v) || LANG_BCP47.test(v))

/** Conventional casing for a tag typed by hand: language lower case, Script title case,
 *  REGION upper case, variants lower case ("ZH-hant-hk" → "zh-Hant-HK"). */
export function canonicalLanguage(raw: string): string {
  const parts = raw.trim().replace(/_/g, '-').split('-')
  return parts.map((p, i) => {
    if (i === 0) return p.toLowerCase()
    if (/^[A-Za-z]{4}$/.test(p) && i === 1) return p[0]!.toUpperCase() + p.slice(1).toLowerCase()
    if (/^[A-Za-z]{2}$/.test(p) || /^[0-9]{3}$/.test(p)) return p.toUpperCase()
    return p.toLowerCase()
  }).join('-')
}

/** The menu entry for a stored value: a listed language (matched case-insensitively) or Other. */
export function languageChoice(code: string): string {
  const hit = LANGUAGES.find((l) => l.code.toLowerCase() === code.toLowerCase())
  return hit ? hit.code : OTHER
}

export const languageLabel = (code: string) => LANGUAGES.find((l) => l.code.toLowerCase() === code.toLowerCase())?.label ?? code

// ── regional glyph forms ───────────────────────────────────────────────────

export const REGIONAL_LANGS = ['ja', 'ko', 'zh-TW', 'zh-HK', 'zh-MO', 'zh-Hant', 'yue']

/** Japanese, Korean, Traditional Chinese (any region) and Cantonese need glyph
 *  forms the bundled Simplified Chinese font does not have. */
export function isRegionalLang(language: string): boolean {
  const lang = language.toLowerCase()
  if (REGIONAL_LANGS.some((x) => x.toLowerCase() === lang)) return true
  if (lang.startsWith('yue-')) return !lang.startsWith('yue-hans')
  return ['ja-', 'ko-', 'zh-hant-', 'zh-tw-', 'zh-hk-', 'zh-mo-'].some((p) => lang.startsWith(p))
}
