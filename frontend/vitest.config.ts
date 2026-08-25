// Vitest config — deliberately SEPARATE from vite.config.ts.
//
// Putting a `test` key in vite.config.ts would mean importing `defineConfig`
// from 'vitest/config' there, which makes every production build depend on
// vitest being installed. This file is only ever loaded by the runner, so the
// build keeps zero coupling to test tooling. `mergeConfig` inherits the real
// config's `resolve.alias`, so `@/…` imports resolve in tests for free.
import { defineConfig, mergeConfig } from 'vitest/config'

import viteConfig from './vite.config'

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      // No jsdom, on purpose (2026-08-25). This first tier covers pure logic
      // only. Note that several `lib/` modules LOOK pure but import `../i18n`,
      // which runs i18next's LanguageDetector against localStorage/navigator at
      // import time and throws without a DOM — relativeTime, quotaErrors and
      // coachErrors are all excluded for that reason, not for lack of value.
      environment: 'node',

      // `.ts` only, not `.tsx`. A component test added later won't quietly
      // drift in under a node environment and fail confusingly — it simply
      // won't be collected, which forces the jsdom decision to be made
      // explicitly rather than by accident.
      include: ['src/**/*.test.ts'],

      // Pin a NEGATIVE-offset zone. `lib/dates.ts::fmtMonth` exists to avoid
      // `new Date("2020-09-01")` parsing as UTC midnight and shifting back a
      // day — a bug that is invisible in UTC and in all of EU/CET. Running the
      // suite here makes results deterministic AND exercises the hazard.
      env: { TZ: 'America/New_York' },
    },
  }),
)
