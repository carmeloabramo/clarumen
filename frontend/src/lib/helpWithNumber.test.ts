import { describe, expect, it } from 'vitest'
import i18n from '../i18n'
import { helpWithNumberMessage } from './helpWithNumber'

// The coach learns what was clicked only from this message, so the
// achievement must be in it in every language.
describe('helpWithNumberMessage', () => {
  for (const lng of ['en', 'it', 'es', 'fr']) {
    it(`names the achievement and its role (${lng})`, () => {
      const t = i18n.getFixedT(lng)
      const title = 'Cut "no-shows" & delays'
      const withRole = helpWithNumberMessage(t, { title, roleTitle: 'Nurse', company: 'Ward & Co' })
      expect(withRole).toContain(title)
      expect(withRole).toContain('Nurse')
      expect(withRole).toContain('Ward & Co')
      expect(helpWithNumberMessage(t, { title })).toContain(title)
    })
  }
})
