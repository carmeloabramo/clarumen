import { useEffect, useState } from 'react'
import { motion, useReducedMotion, useScroll, useSpring, useTransform } from 'framer-motion'

type Mark = {
  numeral: string
  label: string
  /** Approximate vertical position as fraction of page (0..1) for tick mark */
  at: number
}

type Props = {
  marks: Mark[]
}

/**
 * Vertical timeline that runs the full page height in the left margin.
 * Tick marks correspond to sections; a small dot follows scroll progress.
 * Hidden below lg breakpoint.
 *
 * This is the visual answer to "a coach that holds your whole story" —
 * the page itself has a continuous spine you can see your position on.
 *
 * Accessibility: the anchors are real navigation (jump-to-section), so we
 * do NOT mark the container aria-hidden. Each anchor gets an aria-label
 * built from its numeral and label so screen-reader users get useful
 * announcements rather than empty link text.
 */
export function MarginalTimeline({ marks }: Props) {
  const reduce = useReducedMotion()
  const { scrollYProgress } = useScroll()
  const dotY = useSpring(scrollYProgress, { stiffness: 120, damping: 30, mass: 0.3 })
  // useTransform must be called unconditionally (Rules of Hooks); we gate the
  // *render* of the dot below, not the hook call.
  const dotTop = useTransform(dotY, [0, 1], ['64px', 'calc(100vh - 64px)'])

  const [hoverIdx, setHoverIdx] = useState<number | null>(null)

  // Track which mark is closest to current scroll position
  const [activeIdx, setActiveIdx] = useState(0)
  useEffect(() => {
    return scrollYProgress.on('change', (v) => {
      let nearest = 0
      let bestDist = Infinity
      marks.forEach((m, i) => {
        const d = Math.abs(m.at - v)
        if (d < bestDist) {
          bestDist = d
          nearest = i
        }
      })
      setActiveIdx(nearest)
    })
  }, [marks, scrollYProgress])

  return (
    <aside
      aria-label="Section navigation"
      className="hidden lg:block fixed left-6 xl:left-10 top-0 bottom-0 z-20 w-10 pointer-events-none"
    >
      {/* Vertical hairline running full height */}
      <div className="absolute left-1/2 top-16 bottom-16 w-px -translate-x-1/2 bg-hairline" />

      {/* Tick marks */}
      <nav className="relative h-full">
        {marks.map((m, i) => {
          const top = `calc(64px + (100vh - 128px) * ${m.at})`
          const isActive = i === activeIdx
          const isHovered = hoverIdx === i
          const hasLabel = m.label.trim().length > 0
          return (
            <div
              key={m.numeral}
              className="absolute left-0 right-0 pointer-events-auto"
              style={{ top, transform: 'translateY(-50%)' }}
              onMouseEnter={() => setHoverIdx(i)}
              onMouseLeave={() => setHoverIdx(null)}
            >
              <a
                href={`#sec-${m.numeral.toLowerCase()}`}
                aria-label={hasLabel ? `Jump to section ${m.numeral}: ${m.label}` : `Jump to section ${m.numeral}`}
                className="block group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-background rounded-sm"
              >
                <div className="flex items-center gap-3">
                  <div
                    className={`relative h-px transition-all duration-500 ${
                      isActive ? 'w-5 bg-primary' : 'w-3 bg-border-strong'
                    }`}
                  />
                  <span
                    className={`roman-numeral text-[10px] transition-colors duration-500 ${
                      isActive ? 'text-primary' : 'text-muted-foreground'
                    }`}
                  >
                    {m.numeral}
                  </span>
                </div>
                {hasLabel && (
                  <span
                    aria-hidden
                    className={`absolute left-10 top-1/2 -translate-y-1/2 whitespace-nowrap text-[11px] tracking-tight text-foreground/80 transition-opacity duration-300 ${
                      isHovered ? 'opacity-100' : 'opacity-0'
                    }`}
                  >
                    {m.label}
                  </span>
                )}
              </a>
            </div>
          )
        })}

        {/* Scroll-position dot — render gate is fine here; the hook above runs unconditionally */}
        {!reduce && (
          <motion.div
            aria-hidden
            className="absolute left-1/2 -translate-x-1/2 w-1.5 h-1.5 rounded-full bg-primary shadow-[0_0_0_3px_hsl(var(--background))]"
            style={{ top: dotTop }}
          />
        )}
      </nav>
    </aside>
  )
}
