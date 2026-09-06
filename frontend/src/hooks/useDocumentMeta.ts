import { useEffect } from 'react'

/**
 * Per-route <title> + description / Open Graph meta for the public pages
 * (landing "Bold signature", 2026-09-06). The SPA has no head manager and
 * index.html carries one generic description; a small hook beats a
 * dependency for three pages. Restores the previous values on unmount so
 * the app shell never inherits a marketing description.
 */
function setMeta(selector: string, attr: 'name' | 'property', key: string, value: string): () => void {
  let el = document.head.querySelector<HTMLMetaElement>(selector)
  const created = !el
  if (!el) {
    el = document.createElement('meta')
    el.setAttribute(attr, key)
    document.head.appendChild(el)
  }
  const prev = el.getAttribute('content')
  el.setAttribute('content', value)
  return () => {
    if (created) el?.remove()
    else if (prev !== null) el?.setAttribute('content', prev)
  }
}

export function useDocumentMeta({ title, description }: { title: string; description?: string }) {
  useEffect(() => {
    const prevTitle = document.title
    document.title = title
    const restores: Array<() => void> = [setMeta('meta[property="og:title"]', 'property', 'og:title', title)]
    if (description) {
      restores.push(setMeta('meta[name="description"]', 'name', 'description', description))
      restores.push(setMeta('meta[property="og:description"]', 'property', 'og:description', description))
    }
    return () => {
      document.title = prevTitle
      restores.forEach((r) => r())
    }
  }, [title, description])
}
