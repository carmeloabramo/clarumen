import { ApiError } from '../../api'

/** Helpers shared by the Model lab tabs (AdminModelLab, ModelLabSuites). */

export type Status = { configured: boolean; max_models: number; prompt_kinds: string[] }

export type ModelInfo = {
  id: string
  name: string
  context_length: number | null
  input_usd_per_mtok: number
  output_usd_per_mtok: number
  applies_as: string | null
}

export function usd(n: number | null): string {
  if (n === null || n === undefined) return '—'
  return n < 0.01 ? `$${n.toFixed(4)}` : `$${n.toFixed(3)}`
}

export function seconds(ms: number | null): string {
  return ms === null || ms === undefined ? '—' : `${(ms / 1000).toFixed(1)} s`
}

export function errorText(e: unknown, fallback: string): string {
  if (e instanceof ApiError) {
    const d = e.detail as unknown
    if (typeof d === 'string') return d
    return e.message || fallback
  }
  return e instanceof Error ? e.message : fallback
}
