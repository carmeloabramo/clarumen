import { ReactNode } from 'react'
import { motion, useReducedMotion } from '@/components/motion'

type Props = {
  children: ReactNode
  delay?: number
  /** Color override; defaults to currentColor */
  stroke?: string
  /** Stroke weight in px */
  weight?: number
}

/**
 * A hand-drawn-feeling underline that animates with pathLength on view.
 * Wraps inline text — set color via parent or via `stroke` prop.
 */
export function SquigglyUnderline({ children, delay = 0.2, stroke, weight = 2 }: Props) {
  const reduce = useReducedMotion()
  return (
    <span className="relative inline-block">
      <span className="relative z-10">{children}</span>
      <svg
        aria-hidden
        viewBox="0 0 400 12"
        preserveAspectRatio="none"
        className="absolute left-0 -bottom-1 w-full h-[0.5em] overflow-visible"
        style={{ pointerEvents: 'none' }}
      >
        {/* Denser path: six peaks across 400 units so horizontal stretch at
            wide text spans keeps a recognisable hand-drawn wave instead of
            flattening into a near-straight line. */}
        <motion.path
          d="M 2 7 Q 18 3, 36 6 T 70 6 T 104 5.5 T 138 6.5 T 172 5.5 T 206 6.5 T 240 5.5 T 274 6.5 T 308 5.5 T 342 6.5 T 376 5.5 T 398 6"
          fill="none"
          stroke={stroke ?? 'currentColor'}
          strokeWidth={weight}
          strokeLinecap="round"
          strokeLinejoin="round"
          initial={reduce ? { pathLength: 1 } : { pathLength: 0 }}
          whileInView={{ pathLength: 1 }}
          viewport={{ once: true, margin: '-40px' }}
          transition={{ duration: 0.9, delay, ease: [0.65, 0, 0.35, 1] }}
        />
      </svg>
    </span>
  )
}
