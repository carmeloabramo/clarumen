import { ReactNode } from 'react'

type Props = {
  letter: string
  children: ReactNode
}

/**
 * Editorial drop cap. The first letter floats large, with body text wrapping
 * around it via float. Uses Fraunces at a large optical size.
 */
export function DropCap({ letter, children }: Props) {
  return (
    <div className="editorial-body text-[17px] md:text-[19px] text-foreground">
      <span
        aria-hidden
        className="float-left mr-3 mt-[0.18em] select-none text-primary"
        style={{
          fontFamily: "'Fraunces', ui-serif, Georgia, serif",
          fontVariationSettings: "'opsz' 144, 'SOFT' 80, 'wght' 600",
          fontSize: '4.2em',
          lineHeight: '0.85',
          letterSpacing: '-0.04em',
        }}
      >
        {letter}
      </span>
      {children}
    </div>
  )
}
