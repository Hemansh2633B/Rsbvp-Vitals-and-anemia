"use client"

import { useEffect, useState } from 'react'
import { Layout } from '../components/Layout'
import { type PageId } from '../components/Nav'
import { MetricCard } from '../components/MetricCard'
import { getConfig, type EngineConfig } from '../api'

export function Dashboard() {
  const [engines, setEngines] = useState<EngineConfig | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    getConfig()
      .then(setEngines)
      .catch((e) => {
        setError(e.message)
        setEngines(null)
      })
      .finally(() => setLoading(false))
  }, [])

  const activePage: PageId = 'dashboard'
  return (
    <Layout activePage={activePage} onSelect={() => {}}>
      <section className="panel">
        <h2>Dashboard</h2>
        <p className="muted">
          Overview of the research engine, available algorithms, and the last
          live session. Values showing "—" are unavailable — never fabricated.
        </p>

        {loading && <p className="muted">Loading engine configuration…</p>}
        {error && <div className="status error">Engine unreachable: {error}</div>}

        {engines && (
          <div className="subcards">
            {Object.entries(engines).map(([engine, info]) => (
              <div key={engine} className="subcard">
                <h3>{engine}</h3>
                <p className="muted small" style={{ marginBottom: 10 }}>
                  {info.available ? 'Available' : 'Unavailable'}{' '}
                  {info.reason ? `— ${info.reason}` : ''}
                </p>
                <MetricCard
                  label="Engine version"
                  value={info.engine_version}
                />
                <MetricCard
                  label="Algorithms"
                  value={info.algorithms.join(', ')}
                  sub={`${info.algorithms.length} supported`}
                />
              </div>
            ))}
          </div>
        )}

        {!engines && !loading && !error && (
          <div className="subcard">
            <h3>No engine data</h3>
            <p className="muted">
              Start the backend ({import.meta.env.VITE_API_BASE || 'same origin'})
              to load engine configuration.
            </p>
          </div>
        )}
      </section>

      <section className="panel">
        <h2>What this cannot tell you</h2>
        <div className="subcards">
          <article className="subcard">
            <h3>Not a medical device</h3>
            <p>Camera-derived pulse rate is an estimate, not a clinical
              measurement. No diagnosis, screening, or treatment advice.</p>
          </article>
          <article className="subcard">
            <h3>PRV ≠ ECG-HRV</h3>
            <p>Pulse-rate variability from camera signals is not ECG-derived
              heart-rate variability and must not be labelled as such.</p>
          </article>
          <article className="subcard">
            <h3>No hemoglobin claim</h3>
            <p>Conjunctival/nailbed appearance cannot establish hemoglobin
              concentration. The anemia module predicts nothing.</p>
          </article>
        </div>
      </section>
    </Layout>
  )
}
