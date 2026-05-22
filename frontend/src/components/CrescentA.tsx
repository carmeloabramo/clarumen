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
 */
type Variant = 'filled' | 'outline'

type Props = {
  size?: number
  variant?: Variant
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
  className,
  label,
}: Props) {
  const radius = size * 0.22
  const inset = size * 0.23
  const borderWidth = Math.max(0.9, size * 0.055)
  const isOutline = variant === 'outline'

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
        background: isOutline ? 'transparent' : 'hsl(var(--primary))',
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
            isOutline ? 'hsl(var(--primary))' : 'hsl(var(--primary-foreground))'
          }`,
          borderRightColor: 'transparent',
          transform: 'rotate(35deg)',
          boxSizing: 'border-box',
        }}
      />
    </span>
  )
}
