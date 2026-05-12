// Type augmentation for i18next so `t('namespace.key')` is compile-time
// validated against the actual shape of en.json. Other locales (it/es/fr) are
// permitted to be partial — i18next falls back to en when a key is missing.

import 'i18next'
import en from './locales/en.json'

declare module 'i18next' {
  interface CustomTypeOptions {
    defaultNS: 'translation'
    resources: {
      translation: typeof en
    }
  }
}
