type Point = { date: string; score: number }

export default function MoodSparkline({ points }: { points: Point[] }) {
  if (points.length < 2) return null
  const W = 90
  const H = 28
  const P = 2
  const xs = points.map((_, i) => P + (i * (W - 2 * P)) / (points.length - 1))
  const ys = points.map((p) => P + (H - 2 * P) * (1 - (p.score - 1) / 4))
  const d = xs.map((x, i) => `${i === 0 ? 'M' : 'L'} ${x.toFixed(1)} ${ys[i].toFixed(1)}`).join(' ')
  const last = points[points.length - 1]
  return (
    <svg
      width={W}
      height={H}
      viewBox={`0 0 ${W} ${H}`}
      aria-label={`Mood trend, latest ${last.score}/5`}
      role="img"
      className="text-primary"
    >
      <path d={d} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
      <circle cx={xs[xs.length - 1]} cy={ys[ys.length - 1]} r="2" fill="currentColor" />
    </svg>
  )
}
