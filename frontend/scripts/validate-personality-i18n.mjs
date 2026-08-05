#!/usr/bin/env node
// Validates that the personality-test i18n content arrays are present and
// correctly sized in each locale. Run from frontend/:
//   node scripts/validate-personality-i18n.mjs [--require=en,it,es,fr]
// No frontend test runner exists; this is the automated guard for the
// index-locked item arrays. See
// docs/superpowers/specs/2026-08-05-assessment-test-i18n-design.md
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const LOCALES = join(here, '..', 'src', 'i18n', 'locales')
const ALL_LANGS = ['en', 'it', 'es', 'fr']

// [kind, itemsKey, expectedCount]
const ITEM_ARRAYS = [
  ['big5', 'items', 50],
  ['big5', 'deepItems', 120],
  ['riasec', 'items', 30],
  ['wip', 'items', 20],
  ['work_agency', 'items', 10],
]
const SCALES = ['accuracy', 'likeDislike', 'importance']
const SCALE_LEN = 5

const arg = process.argv.find((a) => a.startsWith('--require='))
const required = arg ? arg.slice('--require='.length).split(',') : ['en']

const errors = []
const coverage = []
const nonEmptyStrings = (a) => Array.isArray(a) && a.every((s) => typeof s === 'string' && s.trim() !== '')

function checkLang(lang, data, mustExist) {
  const pt = data.personalityTests ?? {}
  const tests = pt.tests ?? {}
  for (const [kind, key, count] of ITEM_ARRAYS) {
    const arr = tests?.[kind]?.[key]
    if (arr === undefined) {
      if (mustExist) errors.push(`${lang}: missing personalityTests.tests.${kind}.${key}`)
      continue
    }
    if (!Array.isArray(arr) || arr.length !== count)
      errors.push(`${lang}: personalityTests.tests.${kind}.${key} must be array[${count}] (got ${Array.isArray(arr) ? arr.length : typeof arr})`)
    else if (!nonEmptyStrings(arr))
      errors.push(`${lang}: personalityTests.tests.${kind}.${key} has empty/non-string entries`)
    else coverage.push(`${lang} ${kind}.${key} (${count})`)
  }
  const stem = tests?.wip?.stem
  if (stem === undefined) { if (mustExist) errors.push(`${lang}: missing personalityTests.tests.wip.stem`) }
  else if (typeof stem !== 'string' || stem.trim() === '')
    errors.push(`${lang}: personalityTests.tests.wip.stem must be a non-empty string`)
  const scales = pt.scales ?? {}
  for (const s of SCALES) {
    const arr = scales?.[s]
    if (arr === undefined) { if (mustExist) errors.push(`${lang}: missing personalityTests.scales.${s}`); continue }
    if (!Array.isArray(arr) || arr.length !== SCALE_LEN)
      errors.push(`${lang}: personalityTests.scales.${s} must be array[${SCALE_LEN}] (got ${Array.isArray(arr) ? arr.length : typeof arr})`)
    else if (!nonEmptyStrings(arr))
      errors.push(`${lang}: personalityTests.scales.${s} has empty/non-string entries`)
  }
}

for (const lang of ALL_LANGS) {
  let data
  try { data = JSON.parse(readFileSync(join(LOCALES, `${lang}.json`), 'utf8')) }
  catch (e) { errors.push(`${lang}: cannot read locale (${e.message})`); continue }
  checkLang(lang, data, required.includes(lang))
}

if (coverage.length) console.log('Coverage:\n  ' + coverage.join('\n  '))
if (errors.length) { console.error('\nFAIL:\n  ' + errors.join('\n  ')); process.exit(1) }
console.log('\nOK: personality-test i18n arrays valid for required=[' + required.join(',') + ']')
