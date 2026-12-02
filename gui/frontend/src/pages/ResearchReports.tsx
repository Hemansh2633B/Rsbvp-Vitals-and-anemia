"use client"

import { useState } from 'react'
import { Layout } from '../components/Layout'
import { type PageId } from '../components/Nav'
import { MetricCard } from '../components/MetricCard'
import { runBenchmark, type BenchmarkResponse } from '../api'

export function ResearchReports() {
  const activePage: PageId = 'reports'
  const [result, setResult] = useState<BenchmarkResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [backend, setBackend] = useState('rsbvp_native')
  const [algorithm, setAlgorithm] = useState('POS')

  const windowsWith = result?.availability.windows_with_estimate ?? 0
  const windowsTotal = result?.availability.windows_total ?? 0
  const estimatePct =
    result?.availability.estimate_availability === null
      ? '—'
      : ((result?.availability.estimate_availability ?? 0) * 100).toFixed(0) + '%'
  const latencyS =
    result && Object.keys(result.latency_s).length > 0
      ? Object.values(result.latency_s).map((v) => v.toFixed(2)).join(', ')
      : '—'
  const rejectionEntries = result
    ? Object.entries(result.availability.rejection_or_unavailability_reasons)
    : []
  const hasRejections = rejectionEntries.length > 0

  const run = () => {
    setLoading(true)
    setError(null)
    runBenchmark({ algorithm, backend })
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
        <h2>Research & Reports</h2>
        <p className="muted">
          Standardized benchmark on a trace fixture. Backend, algorithm, config
          hash and per-window records are exported. No datasets are downloaded
          here; the fixture must already be present on the server.
        </p>

        <div className="live-controls" style={{ marginBottom: 14 }}>
          <div className="ctl">
            <label>Backend</label>
            <select value={backend} onChange={(e) => setBackend(e.target.value)}>
              <option value="rsbvp_native">rsbvp_native</option>
              <option value="rsbvp_reference">rsbvp_reference</option>
            </select>
          </div>
          <div className="ctl">
            <label>Algorithm</label>
            <select value={algorithm} onChange={(e) => setAlgorithm(e.target.value)}>
              <option value="GREEN">GREEN</option>
              <option value="ICA">ICA</option>
              <option value="CHROM">CHROM</option>
              <option value="POS">POS</option>
              <option value="PBV">PBV</option>
            </select>
          </div>
          <button className="primary" onClick={run} disabled={loading}>
            {loading ? 'Running benchmark…' : 'Run benchmark'}
          </button>
        </div>

        {error && <div className="status error">{error}</div>}
        {loading && <p className="muted">Running benchmark…</p>}

        {result && (
          <div className="metric-grid" style={{ marginTop: 14 }}>
            <MetricCard label="Backend" value={result.backend} />
            <MetricCard label="Algorithm" value={result.algorithm} />
            <MetricCard
              label="Windows with estimate"
              value={windowsWith}
              sub={`of ${windowsTotal}`}
            />
            <MetricCard label="Estimate availability" value={estimatePct} />
            <MetricCard label="Latency (s)" value={latencyS} />
          </div>
        )}

        {hasRejections && (
          <div className="subcard" style={{ marginTop: 14 }}>
            <h4 style={{ margin: '0 0 6 0', fontSize: 12 }}>
              Rejection / unavailability reasons
            </h4>
            {rejectionEntries.map(([k, v]) => (
              <div key={k} className="muted small" style={{ marginBottom: 2 }}>
                {k}: {v}
              </div>
            ))}
          </div>
        )}

        {!result && !loading && !error && (
          <p className="muted">No benchmark run yet. Select backend/algorithm and run.</p>
        )}
      </section>

      <section className="panel">
        <h2>Session history & exports</h2>
        <p className="muted">
          Session records are produced per window and carried in JSON with the
          full schema (algorithm, engine, engine version, model version, session
          id, config id, fs, window duration, quality status, measurement
          availability, rejection reasons, errors). Use the backend
          <code>/api/results</code> endpoint for a live session's traces.
        </p>
        <div className="subcard">
          <p className="muted small">
            Benchmark methodology, dataset licence terms and limitations are
            documented under <code>docs/</code> (BASELINE_BENCHMARKS.md,
            MIGRATION_AUDIT.md, DEPENDENCY_COMPATIBILITY.md).
          </p>
        </div>
      </section>
    </Layout>
  )
}
