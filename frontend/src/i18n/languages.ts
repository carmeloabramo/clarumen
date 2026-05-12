// Shared language metadata for the i18n layer.

export const SUPPORTED_UI_LANGUAGES = ['en', 'it', 'es', 'fr'] as const
export type SupportedLanguage = (typeof SUPPORTED_UI_LANGUAGES)[number]

// Language names in their own language (used in the UI selectors and the
// per-job confirmation modal). The four UI languages are the selectable
// set for signup + Settings; the JD-only entries (de/pt/nl) are intentionally
// absent from `SUPPORTED_UI_LANGUAGES` — they appear here only because the
// normalizer may detect them as a job ad's language, and the confirmation
// modal needs to label that case to the user. Do not add them to the UI
// whitelist unless the app is also translated into those languages.
export const LANGUAGE_LABELS: Record<string, string> = {
  en: 'English',
  it: 'Italiano',
  es: 'Español',
  fr: 'Français',
  de: 'Deutsch',
  pt: 'Português',
  nl: 'Nederlands',
}

export function isSupportedUILanguage(lang: string): lang is SupportedLanguage {
  return (SUPPORTED_UI_LANGUAGES as readonly string[]).includes(lang)
}
