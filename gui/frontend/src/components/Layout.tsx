"use client"

import { Nav, type PageId } from './Nav'

export function Layout({
  activePage,
  onSelect,
  children,
}: {
  activePage: PageId
  onSelect: (id: PageId) => void
  children: React.ReactNode
}) {
  return (
    <div className="app">
      <Nav activePage={activePage} onSelect={onSelect} />
      <main>{children}</main>
    </div>
  )
}
