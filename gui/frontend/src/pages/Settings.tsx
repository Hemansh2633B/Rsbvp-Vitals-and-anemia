"use client"

import { useEffect, useState } from 'react'
import { Layout } from '../components/Layout'
import { type PageId } from '../components/Nav'
import { MetricCard } from '../components/MetricCard'
import {
  getConfig,
  getEngineMethods,
  type EngineConfig,
  type MethodInfo,
} from '../api'

export function Settings() {
  const activePage: PageId = 'settings'
  const [engines, setEngines] = useState<EngineConfig | null>(null)
  const [selectedEngine, setSelectedEngine] = useState('rsbvp_reference')
  const [methods, setMethods] = useState<MethodInfo | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true)
    getConfig()
      .then((e) => {
        setEngines(e)
        setSelectedEngine(Object.keys(e)[0] ?? 'rsbvp_reference')
      })
      .catch((err) => {
        setError(err.message)
        setEngines(null)
      })
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    if (!engines) return
    getEngineMethods(selectedEngine)
      .then(setMethods)
      .catch(() => setMethods(null))
  }, [selectedEngine, engines])

  return (
    <Layout activePage={activePage} onSelect={() => {}}>
      <section className="panel">
        <h2>Settings / Engine Configuration</h2>
        <p className="muted">
          Engine selection, available algorithms, and quality configuration.
          Thresholds are research heuristics, not calibrated clinical cut-offs.
        </p>

        {loading && <p className="muted">Loading engine configuration…</p>}
        {error && <div className="status error">{error}</div>}

        {engines && (
          <div className="subcards">
            {Object.entries(engines).map(([engine, info]) => (
              <div
                key={engine}
                className={`subcard${selectedEngine === engine ? ' active' : ''}`}
                style={{
                  borderLeft:
                    selectedEngine === engine
                      ? '3px solid var(--accent)'
                      : undefined,
                }}
                onClick={() =>
                  setSelectedEngine(
                    engine as 'rsbvp_reference' | 'rppg_toolbox',
                  )
                }
              >
                <h3 style={{ margin: '0 0 6 0' }}>{engine}</h3>
                <div className="muted small" style={{ marginBottom: 8 }}>
                  {info.available ? 'Available' : 'Unavailable'}
                  {info.reason ? ` — ${info.reason}` : ''}
                </div>
                <MetricCard label="Engine version" value={info.engine_version} />
                <MetricCard label="Available" value={info.available ? 'yes' : 'no'} />
                <MetricCard
                  label="Algorithms"
                  value={
                    info.algorithms.length > 0
                      ? info.algorithms.join(', ')
                      : '—'
                  }
                  sub={`${info.algorithms.length} supported`}
                  unavailable={info.algorithms.length === 0}
                />
              </div>
            ))}
          </div>
        )}

        {methods && (
          <div className="panel" style={{ marginTop: 14 }}>
            <h3 style={{ margin: '0 0 8 0', fontSize: 14 }}>
              Algorithms for {methods.engine}
            </h3>
            <div className="subcard">
              {methods.algorithms.map((a) => (
                <div key={a} className="muted small" style={{ marginBottom: 2 }}>
                  • {a}
                </div>
              ))}
              {methods.algorithms.length === 0 && (
                <p className="muted small">None supported.</p>
              )}
            </div>
          </div>
        )}

        {!engines && !loading && !error && (
          <p className="muted">Engine configuration unavailable.</p>
        )}
      </section>

      <section className="panel">
        <h2>Quality & behaviour notes</h2>
        <div className="subcards">
          <article className="subcard">
            <h3>Missing ≠ zero</h3>
            <p>
              When inference fails, estimated HR is null and the result is
              marked unavailable — never substituted with a value.
            </p>
          </article>
          <article className="subcard">
            <h3>Agreement ≠ accuracy</h3>
            <p>
              Algorithm agreement is reported as agreement; it is not
              validation against a reference.
            </p>
          </article>
          <article className="subcard">
            <h3>No GPU claims</h3>
            <p>
              GPU compatibility is untested in this environment. CPU-only
              operation is supported and tested.
            </p>
          </article>
          <article className="subcard">
            <h3>No auto-downloads</h3>
            <p>No datasets or model weights are downloaded at startup.</p>
          </article>
        </div>
      </section>
    </Layout>
  )
}
