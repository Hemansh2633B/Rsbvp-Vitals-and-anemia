"use client"

// Navigation items for the reorganised RSBVP UI (Phase 9).
const NAV: { id: string; label: string; hint?: string }[] = [
  { id: 'dashboard', label: 'Dashboard', hint: 'Sessions, camera & quality at a glance' },
  { id: 'live', label: 'Live rPPG', hint: 'Webcam acquisition, face & ROI tracking' },
  { id: 'laboratory', label: 'Signal Laboratory', hint: 'Offline analysis & algorithm comparison' },
  { id: 'anemia', label: 'Anemia Research', hint: 'Image QA & colour features (independent of toolbox)' },
  { id: 'reports', label: 'Research & Reports', hint: 'Benchmarks, session history, exports' },
  { id: 'settings', label: 'Settings / Engine Config', hint: 'Engine, algorithm & quality thresholds' },
]

export type PageId = (typeof NAV)[number]['id']

export function Nav({
  activePage,
  onSelect,
}: {
  activePage: PageId
  onSelect: (id: PageId) => void
}) {
  return (
    <nav className="topbar" aria-label="Main navigation">
      <h1>
        RSBVP <span className="muted">· research prototype</span>
      </h1>
      <p className="muted">
        Remote Signal-Based Vitals and Anemia Research — built around the
        rPPG-Toolbox (ubicomplab/rPPG-Toolbox, commit b7500b8).
      </p>
      <div className="tabs">
        {NAV.map((item) => (
          <button
            key={item.id}
            className={`tab${activePage === item.id ? ' active' : ''}`}
            onClick={() => onSelect(item.id)}
            title={item.hint}
          >
            {item.label}
          </button>
        ))}
      </div>
    </nav>
  )
}
