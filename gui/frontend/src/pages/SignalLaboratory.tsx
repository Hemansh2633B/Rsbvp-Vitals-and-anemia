"use client"

import { useEffect, useState } from 'react'
import { Layout } from '../components/Layout'
import { type PageId } from '../components/Nav'
import { MetricCard } from '../components/MetricCard'
import {
  getEngineMethods,
  runInference,
  type MethodInfo,
  type InferenceResponse,
} from '../api'

export function SignalLaboratory() {
  const activePage: PageId = 'laboratory'
  const [methods, setMethods] = useState<MethodInfo | null>(null)
  const [result, setResult] = useState<InferenceResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [algorithm, setAlgorithm] = useState('POS')
  const [engine, setEngine] = useState('rsbvp_reference')

  useEffect(() => {
    getEngineMethods(engine)
      .then(setMethods)
      .catch(() => setMethods(null))
  }, [engine])

  const algorithms = methods?.algorithms.filter(
    (a) => a !== 'LGI' && a !== 'OMIT', // video-domain only
  )

  const windowsWith = result?.windows_with_measurement ?? 0
  const windowsTotal = result?.windows_total ?? 0
  const windowsRejected = result?.windows_rejected ?? 0
  const availabilityPct =
    windowsTotal > 0 ? ((windowsWith / windowsTotal) * 100).toFixed(0) : '—'
  const latencyS = result?.latency_s.toFixed(2) ?? '—'
  const configId = result?.records[0]?.config_id ?? '—'

  const run = () => {
    setLoading(true)
    setError(null)
    runInference({ algorithm, engine })
      .then(setResult)
      .catch((e) => {
        setError(e.message)
        setResult(null)
      })
      .finally(() => setLoading(false))
  }

  return (
    <Layout activePage={activePage} onSelect={() => {}}>
      <section className="panel">
        <h2>Signal Laboratory</h2>
        <p className="muted">
          Run a unified inference on a trace. Algorithm, engine, windowing and
          quality settings are recorded per result (config hash). Missing
          values stay "—"; nothing is fabricated.
        </p>

        <div className="live-controls" style={{ marginBottom: 14 }}>
          <div className="ctl">
            <label>Engine</label>
            <select
              value={engine}
              onChange={(e) => {
                setEngine(e.target.value)
                setAlgorithm('POS')
              }}
            >
              <option value="rsbvp_reference">rsbvp_reference (in-process)</option>
              <option value="rppg_toolbox">rppg_toolbox (subprocess)</option>
            </select>
          </div>
          <div className="ctl">
            <label>Algorithm</label>
            <select value={algorithm} onChange={(e) => setAlgorithm(e.target.value)}>
              {algorithms?.map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
            </select>
          </div>
          <div className="ctl">
            <label>Window (s)</label>
            <input type="number" value="12" readOnly />
          </div>
          <button className="primary" onClick={run} disabled={loading}>
            {loading ? 'Running…' : 'Run inference'}
          </button>
        </div>

        {error && <div className="status error">{error}</div>}
        {loading && <p className="muted">Running inference…</p>}

        {result && (
          <div className="metric-grid" style={{ marginTop: 14 }}>
            <MetricCard label="Windows" value={windowsTotal} />
            <MetricCard
              label="With measurement"
              value={windowsWith}
              sub={`${availabilityPct}% availability`}
            />
            <MetricCard label="Rejected" value={windowsRejected} />
            <MetricCard label="Latency (s)" value={latencyS} />
            <MetricCard label="Config id" value={configId} sub="content-addressed config hash" />
          </div>
        )}

        {result && result.records.length > 0 && (
          <div className="panel" style={{ marginTop: 14 }}>
            <h3 style={{ margin: '0 0 10 0', fontSize: 14 }}>
              Per-window records (first 8)
            </h3>
            <table className="segments" style={{ fontSize: 12 }}>
              <thead>
                <tr>
                  <th>Window (s)</th>
                  <th>ROI</th>
                  <th>HR (bpm)</th>
                  <th>Quality</th>
                  <th>Available</th>
                </tr>
              </thead>
              <tbody>
                {result.records.slice(0, 8).map((r, i) => {
                  const hr =
                    r.estimated_hr_bpm === null ? '—' : r.estimated_hr_bpm.toFixed(1)
                  return (
                    <tr key={i}>
                      <td>{r.timestamp_s.toFixed(1)}</td>
                      <td>{r.roi}</td>
                      <td>{hr}</td>
                      <td>{r.signal_quality}</td>
                      <td>{r.measurement_available ? 'yes' : 'no'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            {result.records.length > 8 && (
              <p className="muted small" style={{ marginTop: 6 }}>
                {result.records.length - 8} more window(s) not shown.
              </p>
            )}
            {Object.entries(result.rejection_reasons).length > 0 && (
              <div className="subcard" style={{ marginTop: 10 }}>
                <h4 style={{ margin: '0 0 6 0', fontSize: 12 }}>
                  Rejection reasons
                </h4>
                {Object.entries(result.rejection_reasons).map(([k, v]) => (
                  <div key={k} className="muted small">
                    {k}: {v}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </section>
    </Layout>
  )
}
