"use client"

export function MetricCard({
  label,
  value,
  sub,
  accent,
  unavailable,
}: {
  label: string
  value: string | number
  sub?: string
  accent?: string
  unavailable?: boolean
}) {
  return (
    <div
      className="metric-card"
      style={{
        borderTopColor: accent || (unavailable ? '#6b2626' : undefined),
        opacity: unavailable ? 0.6 : 1,
      }}
    >
      <div className="metric-label">{label}</div>
      <div className="metric-value">
        {unavailable ? '—' : value}
      </div>
      {sub && <div className="metric-sub muted">{sub}</div>}
      {unavailable && <div className="metric-sub muted">unavailable</div>}
    </div>
  )
}
