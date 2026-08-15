/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_SITE_PASSWORD?: string
  // Absolute API base for the production build where the SPA (clarumen.com)
  // and API (api.clarumen.com) are different origins, e.g.
  // "https://api.clarumen.com/api". Unset in dev → api.ts falls back to '/api'.
  readonly VITE_API_BASE?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
