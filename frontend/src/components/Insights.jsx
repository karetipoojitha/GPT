import { useEffect, useRef, useState } from 'react'
import { Bar, BarChart, Cell, LabelList, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client'
import { Card, longDate } from './viz'

const MIN_GROUP = 3 // same as the backend: smaller groups are shown grey and not judged
const score100 = (s) => (s == null ? null : Math.round(s * 100))
const signed = (n) => (n > 0 ? `+${n}` : `${n}`)

// ---------- Your week: the AI-written reflection (last 7 days, all chats) ----------
// Opening the dashboard writes today's reflection if there isn't one yet (one LLM call
// a day at most); "Write again" appears once there are new messages to include.
export function WeekReflection() {
  const [week, setWeek] = useState(null)
  const [writing, setWriting] = useState(false)
  const [error, setError] = useState(null)
  const autoTried = useRef(false)

  const write = () => {
    setWriting(true)
    setError(null)
    api.writeInsights()
      .then(setWeek)
      .catch((err) => setError(err.message))
      .finally(() => setWriting(false))
  }

  useEffect(() => {
    api.insights()
      .then((w) => {
        setWeek(w)
        if (!w.is_today && w.can_write && !autoTried.current) {
          autoTried.current = true
          write()
        }
      })
      .catch((err) => setError(err.message))
  }, [])

  const r = week?.reflection
  const actions = week?.is_today && week.can_write && !writing ? (
    <button className="toggle" onClick={write}>Write again ({week.new_messages} new)</button>
  ) : null

  let body
  if (writing && !r) body = <p className="sub">Reading your week and writing a reflection…</p>
  else if (!week && !error) body = <p className="sub">Loading…</p>
  else if (!r && week) {
    body = (
      <p className="sub">
        Your weekly reflection appears here once you've sent at least {week.min_messages} messages in 7 days
        {week.messages ? ` (${week.messages} so far)` : ''}.
      </p>
    )
  } else if (r) {
    body = (
      <div className="reflection">
        <p className="reflection-summary">{r.summary}</p>
        <div className="reflection-lists">
          {r.themes.length > 0 && (
            <div>
              <h3>What came up most</h3>
              <ul>{r.themes.map((t) => <li key={t}>{t}</li>)}</ul>
            </div>
          )}
          {r.lifts.length > 0 && (
            <div>
              <h3>What seemed to help</h3>
              <ul>{r.lifts.map((t) => <li key={t}>{t}</li>)}</ul>
            </div>
          )}
        </div>
        {r.suggestion && (
          <p className="reflection-tip"><strong>An idea for this week: </strong>{r.suggestion}</p>
        )}
        <p className="sub">
          {writing ? 'Writing a new one…' : `Written ${week.is_today ? 'today' : `on ${longDate(r.period_end)}`} from ${r.message_count} messages · ${longDate(r.period_start)} – ${longDate(r.period_end)}`}
          {' · '}AI-written: a reflection, not a diagnosis.
        </p>
      </div>
    )
  }

  return (
    <Card title="Your week" subtitle="Last 7 days, all chats" actions={actions}>
      {error && <p className="banner error" role="alert">{error}</p>}
      {body}
    </Card>
  )
}

// ---------- Patterns: mood by weekday and by time of day ----------
function MoodBars({ title, rows, colors }) {
  const data = rows.map((b) => ({ ...b, score: score100(b.mood_score) ?? 0, few: b.messages < MIN_GROUP }))
  return (
    <figure className="pattern-chart">
      <figcaption>{title}</figcaption>
      <div className="chart" role="img" aria-label={`${title}: mood score per group. Use Show table for the numbers.`}>
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={data} margin={{ top: 18, right: 4, bottom: 0, left: 4 }} barCategoryGap={2}>
            <XAxis dataKey="label" tickFormatter={(l) => l.slice(0, 3)} tick={{ fill: colors.tick, fontSize: 12 }}
              axisLine={false} tickLine={false} interval={0} />
            <YAxis hide domain={[-100, 100]} />
            <ReferenceLine y={0} stroke={colors.axis} />
            <Tooltip
              cursor={{ fill: colors.grid, opacity: 0.6 }}
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null
                const b = payload[0].payload
                return (
                  <div className="viz-tooltip">
                    <strong>{b.label}</strong>
                    {b.messages === 0 ? <span className="sub">No messages</span> : (
                      <>
                        <span>Mood score <b>{signed(b.score)}</b></span>
                        <span className="sub">{b.messages} messages{b.few ? ' (too few to judge)' : ''}</span>
                      </>
                    )}
                  </div>
                )
              }}
            />
            <Bar dataKey="score" radius={4} maxBarSize={28} isAnimationActive={false}>
              {data.map((b) => (
                <Cell key={b.label} fill={b.few ? colors.Neutral : b.score >= 0 ? colors.Positive : colors.Negative} />
              ))}
              <LabelList dataKey="score" position="top" fill={colors.tick} fontSize={11}
                formatter={(v) => v} content={({ x, y, width, height, index }) => {
                  const b = data[index]
                  if (!b || b.messages === 0) return null
                  const top = b.score >= 0 ? y - 4 : y + height + 12
                  return <text x={x + width / 2} y={top} textAnchor="middle" fill={colors.tick} fontSize={11}>{signed(b.score)}</text>
                }} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  )
}

export function Patterns({ data, colors }) {
  const all = [...data.weekdays, ...data.times_of_day]
  const table = (
    <table>
      <thead><tr><th>Group</th><th className="num">Messages</th><th className="num">Mood score</th></tr></thead>
      <tbody>
        {all.map((b) => (
          <tr key={b.label}>
            <td>{b.label}</td>
            <td className="num">{b.messages}</td>
            <td className="num">{b.mood_score == null ? '–' : signed(score100(b.mood_score))}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
  return (
    <Card title="Patterns" subtitle="When your mood tends to be better or harder, in this period (−100 to +100)" table={table}>
      {data.patterns.length > 0 ? (
        <ul className="pattern-list">{data.patterns.map((p) => <li key={p}>{p}</li>)}</ul>
      ) : (
        <p className="sub">No clear pattern yet. Patterns show once a day or time has at least {MIN_GROUP} messages and stands out from your usual mood.</p>
      )}
      <div className="pattern-charts">
        <MoodBars title="By day of the week" rows={data.weekdays} colors={colors} />
        <MoodBars title="By time of day" rows={data.times_of_day} colors={colors} />
      </div>
      <p className="sub">Grey bars have fewer than {MIN_GROUP} messages, too few to judge. Morning 5–12, afternoon 12–17, evening 17–22, night 22–5.</p>
    </Card>
  )
}
