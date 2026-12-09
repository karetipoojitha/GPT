import { useEffect, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { api } from '../api/client'
import { EMOTION_ORDER, moodOf, SENTIMENT_ORDER } from '../mood'
import { MenuIcon } from './Icons'
import { Patterns, WeekReflection } from './Insights'
import { Card, longDate, percent, PeriodPicker, shortDate, StatTile, SwatchLegend, useChartColors } from './viz'

// ---------- Formatting ----------
// Mood score -1..+1 is shown as -100..+100.
const score100 = (s) => (s == null ? null : Math.round(s * 100))
const signed = (n) => (n > 0 ? `+${n}` : `${n}`)
const scoreWord = (s) => (s == null ? '' : s >= 0.2 ? 'Mostly positive' : s <= -0.2 ? 'Mostly negative' : 'Balanced')

// ---------- Small building blocks ----------
// "▲ 12 vs previous 30 days": the arrow and the word carry the direction, not only the colour.
function ScoreDelta({ data }) {
  const now = score100(data.mood_score)
  const before = score100(data.previous_mood_score)
  if (now == null || before == null || !data.days) return null
  const diff = now - before
  const dir = diff > 0 ? 'up' : diff < 0 ? 'down' : 'same'
  const arrow = { up: '▲', down: '▼', same: '■' }[dir]
  return (
    <span className={`stat-delta ${dir}`}>
      {arrow} {diff === 0 ? 'No change' : `${Math.abs(diff)} ${dir === 'up' ? 'better' : 'lower'}`} vs previous {data.days} days
    </span>
  )
}

function Legend({ colors }) {
  return <SwatchLegend items={SENTIMENT_ORDER.map((s) => ({ label: s, color: colors[s] }))} />
}

function DayTooltip({ active, payload, colors }) {
  if (!active || !payload?.length) return null
  const day = payload[0].payload
  return (
    <div className="viz-tooltip">
      <strong>{longDate(day.date)}</strong>
      {day.total === 0 ? (
        <span className="sub">No messages</span>
      ) : (
        <>
          {SENTIMENT_ORDER.map((s) => (
            <span key={s} className="tip-row">
              <span className="swatch" style={{ background: colors[s] }} />
              {s}
              <b>{day[s.toLowerCase()]}</b>
            </span>
          ))}
          <span className="tip-row muted">Mood score <b>{signed(score100(day.mood_score))}</b></span>
        </>
      )}
    </div>
  )
}

// ---------- Charts ----------
function SentimentByDay({ data, colors }) {
  const many = data.daily.length > 31
  const table = (
    <table>
      <thead>
        <tr><th>Day</th>{SENTIMENT_ORDER.map((s) => <th key={s} className="num">{s}</th>)}<th className="num">Mood score</th></tr>
      </thead>
      <tbody>
        {data.daily.filter((d) => d.total > 0).map((d) => (
          <tr key={d.date}>
            <td>{longDate(d.date)}</td>
            {SENTIMENT_ORDER.map((s) => <td key={s} className="num">{d[s.toLowerCase()]}</td>)}
            <td className="num">{signed(score100(d.mood_score))}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
  return (
    <Card
      title="Sentiment by day"
      subtitle="How many of your messages were positive, neutral or negative each day"
      legend={<Legend colors={colors} />}
      table={table}
    >
      <div className="chart" role="img" aria-label="Stacked column chart of messages per day by sentiment. Use Show table for the numbers.">
        <ResponsiveContainer width="100%" height={260}>
          <BarChart data={data.daily} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
            <CartesianGrid vertical={false} stroke={colors.grid} />
            <XAxis
              dataKey="date"
              tickFormatter={shortDate}
              tick={{ fill: colors.tick, fontSize: 12 }}
              axisLine={{ stroke: colors.axis }}
              tickLine={false}
              minTickGap={many ? 24 : 12}
            />
            <YAxis allowDecimals={false} tick={{ fill: colors.tick, fontSize: 12 }} axisLine={false} tickLine={false} />
            <Tooltip content={<DayTooltip colors={colors} />} cursor={{ fill: colors.grid, opacity: 0.6 }} />
            {SENTIMENT_ORDER.map((s) => (
              <Bar
                key={s}
                dataKey={s.toLowerCase()}
                name={s}
                stackId="mood"
                fill={colors[s]}
                stroke={colors.surface}   /* 2px gap between stacked parts */
                strokeWidth={2}
                maxBarSize={24}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Card>
  )
}

function EmotionBreakdown({ data, colors }) {
  const rows = EMOTION_ORDER
    .map((e) => ({ emotion: e, label: `${moodOf(e).emoji} ${e}`, count: data.emotion_counts[e] ?? 0 }))
    .sort((a, b) => b.count - a.count)
  const total = data.total_messages
  const table = (
    <table>
      <thead><tr><th>Emotion</th><th className="num">Messages</th><th className="num">Share</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.emotion}>
            <td>{r.label}</td>
            <td className="num">{r.count}</td>
            <td className="num">{percent(total ? r.count / total : null)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
  return (
    <Card title="Emotions" subtitle="How often each emotion was detected" table={table}>
      <div className="chart" role="img" aria-label="Bar chart of messages per emotion. Use Show table for the numbers.">
        <ResponsiveContainer width="100%" height={rows.length * 38 + 16}>
          <BarChart data={rows} layout="vertical" margin={{ top: 0, right: 40, bottom: 0, left: 0 }}>
            <XAxis type="number" hide allowDecimals={false} />
            <YAxis
              type="category"
              dataKey="label"
              width={120}
              tick={{ fill: colors.tick, fontSize: 13 }}
              axisLine={{ stroke: colors.axis }}
              tickLine={false}
            />
            <Tooltip
              cursor={{ fill: colors.grid, opacity: 0.6 }}
              content={({ active, payload }) =>
                active && payload?.length ? (
                  <div className="viz-tooltip">
                    <strong>{payload[0].payload.label}</strong>
                    <span>{payload[0].payload.count} messages · {percent(total ? payload[0].payload.count / total : null)}</span>
                  </div>
                ) : null
              }
            />
            <Bar dataKey="count" fill={colors.bar} radius={[0, 4, 4, 0]} maxBarSize={20} isAnimationActive={false}>
              <LabelList dataKey="count" position="right" fill={colors.tick} fontSize={12} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Card>
  )
}

function ChatsTable({ data, onOpenChat }) {
  if (data.sessions.length === 0) return null
  return (
    <section className="card">
      <header className="card-head">
        <div>
          <h2>Mood by chat</h2>
          <p className="sub">Most recent first. Click a chat to open it.</p>
        </div>
      </header>
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>Chat</th><th className="num">Messages</th><th>Main emotion</th><th className="num">Mood score</th></tr>
          </thead>
          <tbody>
            {data.sessions.map((s) => (
              <tr key={s.id}>
                <td><button className="link" onClick={() => onOpenChat(s.id)}>{s.title}</button></td>
                <td className="num">{s.messages}</td>
                <td>{moodOf(s.top_emotion).emoji} {s.top_emotion}</td>
                <td className="num">{signed(score100(s.mood_score))} <span className="sub">{scoreWord(s.mood_score)}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

// ---------- The page ----------
export default function Dashboard({ sessions, onOpenChat, onOpenSidebar }) {
  const colors = useChartColors()
  const [days, setDays] = useState(30)
  const [sessionId, setSessionId] = useState('')
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false // ignore an old answer if the filters changed meanwhile
    setLoading(true)
    setError(null)
    api.dashboard({ days, sessionId })
      .then((result) => !cancelled && setData(result))
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false))
    return () => { cancelled = true }
  }, [days, sessionId])

  const empty = data && data.total_messages === 0
  const top = data?.top_emotion

  return (
    <main className="chat dashboard">
      <header className="chat-header">
        <button className="icon-btn mobile-only" onClick={onOpenSidebar} aria-label="Open chats">
          <MenuIcon />
        </button>
        <h1 className="chat-title">Mood dashboard</h1>
      </header>

      <div className="thread">
        <div className="dash-inner">
          <WeekReflection />

          <div className="filters">
            <PeriodPicker days={days} onChange={setDays} />
            <select aria-label="Chat" value={sessionId} onChange={(e) => setSessionId(e.target.value)}>
              <option value="">All chats</option>
              {sessions.map((s) => <option key={s.id} value={s.id}>{s.title}</option>)}
            </select>
            {loading && data && <span className="sub">Updating…</span>}
          </div>

          {error && <p className="banner error" role="alert">{error}</p>}
          {loading && !data && <p className="sub center">Loading your mood data…</p>}

          {data && (
            <>
              <div className="stats">
                <StatTile label="Messages analysed" value={data.total_messages.toLocaleString()}
                  note={`in ${data.total_sessions} chat${data.total_sessions === 1 ? '' : 's'}`} />
                <StatTile label="Mood score (−100 to +100)" value={empty ? '–' : signed(score100(data.mood_score))}
                  note={scoreWord(data.mood_score)}>
                  <ScoreDelta data={data} />
                </StatTile>
                <StatTile label="Positive messages" value={percent(data.positive_share)}
                  note={empty ? '' : `${percent(data.negative_share)} negative`} />
                <StatTile label="Most common emotion" value={top ? `${moodOf(top).emoji} ${top}` : '–'}
                  note={top ? `${data.emotion_counts[top]} of ${data.total_messages} messages` : ''} />
              </div>

              {empty ? (
                <p className="empty-note">
                  No mood data for this period yet. Chat with MoodGPT and your moods will show up here.
                </p>
              ) : (
                <>
                  <SentimentByDay data={data} colors={colors} />
                  <Patterns data={data} colors={colors} />
                  <EmotionBreakdown data={data} colors={colors} />
                  <ChatsTable data={data} onOpenChat={onOpenChat} />
                </>
              )}
            </>
          )}
        </div>
      </div>
    </main>
  )
}
