// Shared language metadata for the i18n layer.

export const SUPPORTED_UI_LANGUAGES = ['en', 'it', 'es', 'fr'] as const
export type SupportedLanguage = (typeof SUPPORTED_UI_LANGUAGES)[number]

// Language names in their own language (used in the UI selectors).
export const LANGUAGE_LABELS: Record<string, string> = {
  en: 'English',
  it: 'Italiano',
  es: 'Español',
  fr: 'Français',
  // JD-only languages that may appear in `jobs.detected_language`:
  de: 'Deutsch',
  pt: 'Português',
  nl: 'Nederlands',
}

export function isSupportedUILanguage(lang: string): lang is SupportedLanguage {
  return (SUPPORTED_UI_LANGUAGES as readonly string[]).includes(lang)
}
