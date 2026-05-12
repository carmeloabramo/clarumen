// i18next initialisation for clarumen.
//
// Locales are eager-imported — the four files together are well under 50 KB
// minified, so async/Suspense lazy-loading adds complexity without payoff.
//
// Detection order for unauthenticated visitors:
//   1. localStorage key `i18nextLng`
//   2. navigator.language (mapped to the closest supported language)
//   3. fallback 'en'
//
// Once a user logs in, the `useAccount` hook calls `i18n.changeLanguage()`
// with `account.interface_language` to pin the UI to the saved preference.

import i18n from 'i18next'
import LanguageDetector from 'i18next-browser-languagedetector'
import { initReactI18next } from 'react-i18next'

import en from './locales/en.json'
import it from './locales/it.json'
import es from './locales/es.json'
import fr from './locales/fr.json'
import { SUPPORTED_UI_LANGUAGES } from './languages'

// `.init()` returns a promise but resolves synchronously here because every
// `resources` entry is statically bundled. There is no race window before the
// first React render, so no <Suspense> boundary is needed; the `void` discards
// the trivially-resolved promise.
void i18n
  .use(LanguageDetector)
  .use(initReactI18next)
  .init({
    resources: {
      en: { translation: en },
      it: { translation: it },
      es: { translation: es },
      fr: { translation: fr },
    },
    supportedLngs: SUPPORTED_UI_LANGUAGES as readonly string[],
    fallbackLng: 'en',
    nonExplicitSupportedLngs: true, // 'en-US' → 'en', 'it-IT' → 'it', etc.
    interpolation: {
      escapeValue: false, // React already escapes
    },
    detection: {
      // localStorage wins over navigator deliberately: once a user picks a
      // language (via signup form or Settings), that choice persists across
      // visits even if the browser's locale is different. Once logged in, the
      // useAccount hook overrides this with account.interface_language.
      order: ['localStorage', 'navigator'],
      lookupLocalStorage: 'i18nextLng',
      caches: ['localStorage'],
    },
  })

export default i18n
