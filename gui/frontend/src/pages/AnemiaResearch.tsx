"use client"

import { useEffect, useState } from 'react'
import { Layout } from '../components/Layout'
import { type PageId } from '../components/Nav'
import { MetricCard } from '../components/MetricCard'
import { analyzeAnemia, type AnemiaAnalyzeResponse } from '../api'

export function AnemiaResearch() {
  const activePage: PageId = 'anemia'
  const [report, setReport] = useState<AnemiaAnalyzeResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setLoading(true)
    analyzeAnemia()
      .then(setReport)
      .catch((e) => {
        setError(e.message)
        setReport(null)
      })
      .finally(() => setLoading(false))
  }, [])

  return (
    <Layout activePage={activePage} onSelect={() => {}}>
      <section className="panel">
        <h2>Anemia Research</h2>
        <p className="muted">
          Independent of the rPPG-Toolbox. Software image QA only: conjunctiva
          / nailbed image usability, mask validation, colour-feature accounting
          and rejection reasons. <strong>No hemoglobin estimate, no diagnosis,
          no prediction model.</strong>
        </p>

        {loading && <p className="muted">Loading QA contract…</p>}
        {error && <div className="status error">{error}</div>}

        {report && (
          <div>
            <div className="subcards">
              <div className="subcard">
                <h3>Toolbox independence</h3>
                <MetricCard label="Independent of rPPG-Toolbox" value={report.independent_of_toolbox ? 'yes' : 'no'} />
              </div>
              <div className="subcard">
                <h3>Available QA checks</h3>
                {report.checks.map((c) => (
                  <div key={c} className="muted small" style={{ marginBottom: 2 }}>
                    • {c}
                  </div>
                ))}
              </div>
              <div className="subcard">
                <h3>Explicitly not claimed</h3>
                {report.no_claims.map((c) => (
                  <div key={c} className="muted small" style={{ marginBottom: 2 }}>
                    • {c}
                  </div>
                ))}
              </div>
            </div>
            <div className="status" style={{ marginTop: 14, background: '#15233a', borderColor: '#244067' }}>
              <p style={{ margin: 0, fontSize: 13 }}>
                {report.note}
              </p>
            </div>
          </div>
        )}
      </section>

      <section className="panel">
        <h2>Limitations</h2>
        <div className="subcards">
          <article className="subcard">
            <h3>Pallor ≠ hemoglobin</h3>
            <p>Conjunctival or nailbed colour visible to a camera is not a
              laboratory measurement. No Hb concentration is estimated.</p>
          </article>
          <article className="subcard">
            <h3>No diagnostic accuracy</h3>
            <p>Outputs are experimental research results only. Not a screening
              tool, risk score, or substitute for a blood test.</p>
          </article>
          <article className="subcard">
            <h3>Capture dependence</h3>
            <p>RGB/HSV/CIELAB values are strongly affected by camera
              auto-white-balance, exposure, illumination spectrum and JPEG
              quantification. Cross-device comparisons are uninterpretable
              without controlled capture.</p>
          </article>
        </div>
      </section>
    </Layout>
  )
}
