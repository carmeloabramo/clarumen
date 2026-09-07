/**
 * Crescent A — Clarumen brand mark.
 *
 * Direct port of the spec in `clarumen-redesign-may-2026/project/Clarumen Logos.html`:
 * a sage-filled rounded square with an inset circular crescent (border on three
 * sides, right side transparent) rotated 35°. Sized parametrically — pass `size`
 * in CSS pixels.
 *
 * Variants:
 *   - 'filled' (default): sage square + light crescent. For nav, footer, app icon.
 *   - 'outline': transparent square with sage border + sage crescent. For
 *     inverted contexts (e.g. on a dark surface where the filled square would
 *     clash with the background).
 *
 * Tone (2026-09-07): `on-dark` inverts the filled mark — cream square, sage
 * crescent — for the marketing band, where sage-on-dark-green all but
 * disappears. It is the same mark, not a second one; the app is unaffected.
 */
type Variant = 'filled' | 'outline'
type Tone = 'default' | 'on-dark'

type Props = {
  size?: number
  variant?: Variant
  tone?: Tone
  className?: string
  /**
   * Pass a label only when the mark stands alone as an icon (e.g. a favicon).
   * When it sits next to the wordmark "Clarumen", omit it — the surrounding
   * text is the accessible name.
   */
  label?: string
}

export default function CrescentA({
  size = 20,
  variant = 'filled',
  tone = 'default',
  className,
  label,
}: Props) {
  const radius = size * 0.22
  const inset = size * 0.23
  const borderWidth = Math.max(0.9, size * 0.055)
  const isOutline = variant === 'outline'
  const onDark = tone === 'on-dark'
  // The square carries the ground, the crescent carries the brand colour —
  // swapped on dark so both stay legible.
  const squareFill = onDark ? 'hsl(var(--marketing-cream))' : 'hsl(var(--primary))'
  const crescentColor = onDark ? 'hsl(var(--primary))' : 'hsl(var(--primary-foreground))'

  return (
    <span
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      className={className}
      style={{
        display: 'inline-block',
        flexShrink: 0,
        width: size,
        height: size,
        position: 'relative',
        background: isOutline ? 'transparent' : squareFill,
        border: isOutline
          ? `${Math.max(1.2, size * 0.08)}px solid hsl(var(--primary))`
          : undefined,
        borderRadius: radius,
        boxSizing: 'border-box',
      }}
    >
      <span
        aria-hidden
        style={{
          position: 'absolute',
          inset,
          borderRadius: '50%',
          border: `${borderWidth}px solid ${
            isOutline ? 'hsl(var(--primary))' : crescentColor
          }`,
          borderRightColor: 'transparent',
          transform: 'rotate(35deg)',
          boxSizing: 'border-box',
        }}
      />
    </span>
  )
}
