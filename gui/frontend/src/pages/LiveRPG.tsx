"use client"

import { Live } from '../Live'
import { Layout } from '../components/Layout'
import { type PageId } from '../components/Nav'

export function LiveRPG() {
  const activePage: PageId = 'live'
  return (
    <Layout activePage={activePage} onSelect={() => {}}>
      <section className="panel">
        <h2>Live rPPG</h2>
        <p className="muted">
          Webcam acquisition from <strong>the device that opened this page</strong>.
          The server never opens its own webcam for this pathway. Results are
          unavailable (not zero) when signal quality is inadequate.
        </p>
        <Live />
      </section>
    </Layout>
  )
}
