import { describe, expect, it } from 'vitest'
import { strongestSignals } from './testNextSteps'
import en from '../i18n/locales/en.json'
import es from '../i18n/locales/es.json'
import fr from '../i18n/locales/fr.json'
import it_ from '../i18n/locales/it.json'

describe('strongestSignals', () => {
  it('returns the two furthest from the middle, strongest first', () => {
    expect(strongestSignals('wip', { ach: 70, ind: 95, rec: 80, rel: 50, sup: 40, wc: 60 }))
      .toEqual([{ dim: 'ind', band: 'high' }, { dim: 'rec', band: 'high' }])
  })
  it('never advises on Agreeableness or Emotional sensitivity', () => {
    expect(strongestSignals('big5', { O: 50, C: 50, E: 50, A: 2, N: 98 })).toEqual([])
  })
  it('uses low scores for working style but not for interests or values', () => {
    expect(strongestSignals('big5', { O: 50, C: 50, E: 10, A: 50, N: 50 }))
      .toEqual([{ dim: 'E', band: 'low' }])
    expect(strongestSignals('riasec', { R: 0, I: 5, A: 50, S: 50, E: 50, C: 50 })).toEqual([])
  })
})

it('has every text for every possible signal in all four languages', () => {
  for (const locale of [en, es, fr, it_]) {
    const tests = locale.personalityTests.tests as unknown as Record<
      string,
      { nextSteps: Record<string, Record<string, Record<string, string>>> }
    >
    for (const [kind, dims] of Object.entries({
      big5: ['O', 'C', 'E'],
      riasec: ['R', 'I', 'A', 'S', 'E', 'C'],
      wip: ['ach', 'ind', 'rec', 'rel', 'sup', 'wc'],
      work_agency: ['se'],
    })) {
      const bands = kind === 'big5' || kind === 'work_agency' ? ['high', 'low'] : ['high']
      for (const dim of dims) for (const band of bands) for (const part of ['lookFor', 'ask', 'think']) {
        expect(tests[kind].nextSteps[dim][band][part], `${kind}.${dim}.${band}.${part}`).toBeTruthy()
      }
    }
  }
})
