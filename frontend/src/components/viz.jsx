// Shared building blocks for the Mood dashboard and the Monitoring page:
// chart colours, date helpers, stat tiles, cards with a "Show table" switch.
import { useEffect, useState } from 'react'

// ---------- Colours ----------
// Chart colours are separate from the mood-badge colours: these were checked
// for colour-blind readers. Recharts draws SVG, which can't read CSS
// light-dark(), so both sets live here and we pick one with matchMedia.
//   Positive / Neutral / Negative  diverging: two opposite hues, grey in the middle
//   series1 / series2               two lines on one chart (blue, orange)
//   error                           reserved "critical" red, always shown with a label
const COLORS = {
  light: {
    Positive: '#257de0', Neutral: '#a3a3a3', Negative: '#ec4647', bar: '#257de0',
    series1: '#257de0', series2: '#f47230', error: '#dc3c3d',
    grid: '#e7e7e7', axis: '#c2c2c2', tick: '#666666', surface: '#ffffff',
  },
  dark: {
    Positive: '#338ced', Neutral: '#6b6b6b', Negative: '#eb6263', bar: '#338ced',
    series1: '#338ced', series2: '#e76624', error: '#dc3c3d',
    grid: '#303030', axis: '#474747', tick: '#9c9c9c', surface: '#212121',
  },
}

export function useChartColors() {
  const query = '(prefers-color-scheme: dark)'
  const [dark, setDark] = useState(() => window.matchMedia(query).matches)
  useEffect(() => {
    const media = window.matchMedia(query)
    const onChange = (e) => setDark(e.matches)
    media.addEventListener('change', onChange)
    return () => media.removeEventListener('change', onChange)
  }, [])
  return COLORS[dark ? 'dark' : 'light']
}

// ---------- Formatting ----------
export const PERIODS = [
  { days: 7, label: '7 days' },
  { days: 30, label: '30 days' },
  { days: 90, label: '90 days' },
  { days: 0, label: 'All time' },
]

// "2026-12-08" -> a local Date (new Date("2026-12-08") would be midnight UTC).
export const toDate = (iso) => {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d)
}
export const shortDate = (iso) => toDate(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
export const longDate = (iso) =>
  toDate(iso).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })
export const percent = (v) => (v == null ? '–' : `${Math.round(v * 100)}%`)

// ---------- Components ----------
export function PeriodPicker({ days, onChange }) {
  return (
    <div className="segmented" role="group" aria-label="Period">
      {PERIODS.map((p) => (
        <button key={p.days} aria-pressed={days === p.days} onClick={() => onChange(p.days)}>
          {p.label}
        </button>
      ))}
    </div>
  )
}

export function StatTile({ label, value, note, children }) {
  return (
    <div className="stat">
      <span className="stat-label">{label}</span>
      <span className="stat-value">{value}</span>
      {note && <span className="stat-note">{note}</span>}
      {children}
    </div>
  )
}

// A titled box. With `table`, a button switches between the chart and its numbers.
export function Card({ title, subtitle, table, children, legend, actions }) {
  const [showTable, setShowTable] = useState(false)
  return (
    <section className="card">
      <header className="card-head">
        <div>
          <h2>{title}</h2>
          {subtitle && <p className="sub">{subtitle}</p>}
        </div>
        {actions}
        {table && (
          <button className="toggle" onClick={() => setShowTable((v) => !v)} aria-pressed={showTable}>
            {showTable ? 'Show chart' : 'Show table'}
          </button>
        )}
      </header>
      {!showTable && legend}
      {showTable ? <div className="table-wrap">{table}</div> : children}
    </section>
  )
}

// items: [{ label, color }]
export function SwatchLegend({ items }) {
  return (
    <ul className="legend" aria-hidden="true">
      {items.map((i) => (
        <li key={i.label}>
          <span className="swatch" style={{ background: i.color }} />
          {i.label}
        </li>
      ))}
    </ul>
  )
}
