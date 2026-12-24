// SPDX-License-Identifier: AGPL-3.0-only
// Copyright (C) 2026 Carmelo Abramo. Additional terms apply: see NOTICE.md.
import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { ThemeProvider } from './components/ThemeProvider'
import './i18n'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ThemeProvider>
      <App />
    </ThemeProvider>
  </React.StrictMode>,
)
