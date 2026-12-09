import { useCallback, useEffect, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { api } from '../api/client'
import { moodOf } from '../mood'
import { MenuIcon } from './Icons'
import { Card, longDate, percent, PeriodPicker, shortDate, StatTile, SwatchLegend, useChartColors } from './viz'

// ---------- Formatting ----------
const seconds = (ms) => (ms == null ? '–' : `${(ms / 1000).toFixed(1)} s`)
const compact = (n) => (n == null ? '–' : n >= 10000 ? `${(n / 1000).toFixed(1)}K` : n.toLocaleString())
const outOf5 = (v) => (v == null ? '–' : `${v.toFixed(1)} / 5`)
const timeAgo = (iso) => {
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins} min ago`
  if (mins < 24 * 60) return `${Math.round(mins / 60)} h ago`
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

// Plain-language meaning of common error types.
const ERROR_HELP = {
  RateLimitError: 'Too many requests: the plan’s rate limit was reached. Wait a little and try again.',
  APITimeoutError: 'The AI service took too long to answer.',
  AuthenticationError: 'The API key was rejected. Check it in backend/.env.',
  NotFoundError: 'The model name or endpoint is wrong in backend/.env.',
  APIConnectionError: 'The AI service could not be reached (network or endpoint problem).',
  BadRequestError: 'The request was refused, for example by a content filter.',
  NotConfigured: 'The LLM settings are missing in backend/.env.',
}

const CHECK_SHORT = {
  not_empty: 'Empty',
  not_truncated: 'Cut off',
  no_code: 'Code',
  no_analysis_leak: 'Mentions analysis',
}

// ---------- Charts ----------
function ResponseTimeChart({ data, colors }) {
  const lines = [
    { key: 'avg_latency_ms', label: 'Average', color: colors.series1 },
    { key: 'p95_latency_ms', label: '95th percentile (slowest 5%)', color: colors.series2 },
  ]
  const table = (
    <table>
      <thead><tr><th>Day</th><th className="num">Replies</th><th className="num">Average</th><th className="num">95th percentile</th></tr></thead>
      <tbody>
        {data.daily.filter((d) => d.calls > 0).map((d) => (
          <tr key={d.date}>
            <td>{longDate(d.date)}</td>
            <td className="num">{d.calls - d.errors}</td>
            <td className="num">{seconds(d.avg_latency_ms)}</td>
            <td className="num">{seconds(d.p95_latency_ms)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
  return (
    <Card
      title="Response time"
      subtitle="How long users waited for a reply each day. The 95th percentile shows the slow replies the average hides."
      legend={<SwatchLegend items={lines} />}
      table={table}
    >
      <div className="chart" role="img" aria-label="Line chart of average and 95th percentile response time per day. Use Show table for the numbers.">
        <ResponsiveContainer width="100%" height={240}>
          <LineChart data={data.daily} margin={{ top: 8, right: 12, bottom: 0, left: -8 }}>
            <CartesianGrid vertical={false} stroke={colors.grid} />
            <XAxis dataKey="date" tickFormatter={shortDate} tick={{ fill: colors.tick, fontSize: 12 }}
              axisLine={{ stroke: colors.axis }} tickLine={false} minTickGap={16} />
            <YAxis tickFormatter={(v) => `${(v / 1000).toFixed(1)}s`} tick={{ fill: colors.tick, fontSize: 12 }}
              axisLine={false} tickLine={false} width={48} />
            <Tooltip
              cursor={{ stroke: colors.axis }}
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null
                const d = payload[0].payload
                return (
                  <div className="viz-tooltip">
                    <strong>{longDate(d.date)}</strong>
                    {d.calls === 0 ? <span className="sub">No replies</span> : lines.map((l) => (
                      <span key={l.key} className="tip-row">
                        <span className="swatch" style={{ background: l.color }} />
                        {l.label.split(' (')[0]}
                        <b>{seconds(d[l.key])}</b>
                      </span>
                    ))}
                  </div>
                )
              }}
            />
            {lines.map((l) => (
              <Line key={l.key} dataKey={l.key} name={l.label} stroke={l.color} strokeWidth={2}
                dot={{ r: 4, fill: l.color, stroke: colors.surface, strokeWidth: 2 }}
                activeDot={{ r: 5, stroke: colors.surface, strokeWidth: 2 }}
                connectNulls isAnimationActive={false} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </Card>
  )
}

function CallsChart({ data, colors }) {
  const rows = data.daily.map((d) => ({ ...d, ok: d.calls - d.errors }))
  const parts = [
    { key: 'ok', label: 'Successful', color: colors.series1 },
    { key: 'errors', label: 'Failed', color: colors.error },
  ]
  const table = (
    <table>
      <thead><tr><th>Day</th><th className="num">Successful</th><th className="num">Failed</th><th className="num">Tokens</th></tr></thead>
      <tbody>
        {rows.filter((d) => d.calls > 0).map((d) => (
          <tr key={d.date}>
            <td>{longDate(d.date)}</td>
            <td className="num">{d.ok}</td>
            <td className="num">{d.errors}</td>
            <td className="num">{d.tokens.toLocaleString()}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
  return (
    <Card title="AI calls" subtitle="Successful and failed calls to the AI model each day" legend={<SwatchLegend items={parts} />} table={table}>
      <div className="chart" role="img" aria-label="Stacked column chart of successful and failed AI calls per day. Use Show table for the numbers.">
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={rows} margin={{ top: 8, right: 12, bottom: 0, left: -16 }}>
            <CartesianGrid vertical={false} stroke={colors.grid} />
            <XAxis dataKey="date" tickFormatter={shortDate} tick={{ fill: colors.tick, fontSize: 12 }}
              axisLine={{ stroke: colors.axis }} tickLine={false} minTickGap={16} />
            <YAxis allowDecimals={false} tick={{ fill: colors.tick, fontSize: 12 }} axisLine={false} tickLine={false} />
            <Tooltip
              cursor={{ fill: colors.grid, opacity: 0.6 }}
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null
                const d = payload[0].payload
                return (
                  <div className="viz-tooltip">
                    <strong>{longDate(d.date)}</strong>
                    {parts.map((p) => (
                      <span key={p.key} className="tip-row">
                        <span className="swatch" style={{ background: p.color }} />
                        {p.label}<b>{d[p.key]}</b>
                      </span>
                    ))}
                    <span className="tip-row muted">Tokens <b>{d.tokens.toLocaleString()}</b></span>
                  </div>
                )
              }}
            />
            {parts.map((p) => (
              <Bar key={p.key} dataKey={p.key} stackId="calls" fill={p.color} stroke={colors.surface}
                strokeWidth={2} maxBarSize={24} isAnimationActive={false} />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Card>
  )
}

// ---------- Quality ----------
function QualityCard({ quality, onEvaluated }) {
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState(null)

  const run = async () => {
    setRunning(true)
    setResult(null)
    try {
      const r = await api.runEvaluation()
      setResult(r)
      onEvaluated()
    } catch (err) {
      setResult({ error: err.message })
    } finally {
      setRunning(false)
    }
  }

  return (
    <section className="card">
      <header className="card-head">
        <div>
          <h2>Reply quality</h2>
          <p className="sub">Automatic checks run on every reply. The AI evaluation asks the model to grade its own replies.</p>
        </div>
      </header>

      <div className="quality-grid">
        <div className="table-wrap">
          <table>
            <thead><tr><th>Automatic check</th><th className="num">Failed</th><th className="num">Passed</th></tr></thead>
            <tbody>
              {quality.checks.map((c) => (
                <tr key={c.key}>
                  <td>{c.failed > 0 ? '⚠️' : '✅'} {c.label}</td>
                  <td className="num">{c.failed}</td>
                  <td className="num">{percent(c.pass_rate)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="judge">
          <h3>AI evaluation</h3>
          <dl>
            <div><dt>Helpfulness</dt><dd>{outOf5(quality.avg_helpfulness)}</dd></div>
            <div><dt>Tone matches mood</dt><dd>{outOf5(quality.avg_tone_match)}</dd></div>
          </dl>
          <p className="sub">
            {quality.judged} of {quality.replies} replies in this period scored · {quality.pending_judge} waiting overall
          </p>
          <button className="primary" onClick={run} disabled={running || quality.pending_judge === 0}>
            {running ? 'Evaluating…' : quality.pending_judge === 0 ? 'All replies evaluated' : 'Run AI evaluation'}
          </button>
          <p className="sub">Scores the newest waiting replies (5 by default, EVALUATION_BATCH_SIZE). Each one uses an extra AI call.</p>
          {result && !result.error && (
            <p className="sub" role="status">
              Scored {result.evaluated} {result.evaluated === 1 ? 'reply' : 'replies'}
              {result.failed > 0 && `, ${result.failed} failed`}. {result.remaining} still waiting.
            </p>
          )}
          {result?.error && <p className="sub error-text" role="alert">{result.error}</p>}
        </div>
      </div>
    </section>
  )
}

function EmotionTable({ rows }) {
  if (rows.length === 0) return null
  return (
    <Card title="Quality by mood" subtitle="Is MoodGPT serving frustrated or sad users as well as happy ones?">
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>User's mood</th><th className="num">Replies</th><th className="num">Avg response</th>
              <th className="num">👍 / 👎</th><th className="num">Helpfulness</th><th className="num">Tone match</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.emotion}>
                <td>{r.emotion === 'Unknown' ? '❔' : moodOf(r.emotion).emoji} {r.emotion}</td>
                <td className="num">{r.replies}</td>
                <td className="num">{seconds(r.avg_latency_ms)}</td>
                <td className="num">{r.up} / {r.down}</td>
                <td className="num">{outOf5(r.avg_helpfulness)}</td>
                <td className="num">{outOf5(r.avg_tone_match)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function ErrorsCard({ errors }) {
  return (
    <Card title="Errors" subtitle="Failed AI calls by type">
      {errors.length === 0 ? (
        <p className="sub">✅ No errors in this period.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Error</th><th>What it means</th><th className="num">Count</th><th>Last seen</th></tr></thead>
            <tbody>
              {errors.map((e) => (
                <tr key={e.error_type}>
                  <td>❌ {e.error_type}</td>
                  <td className="wrap">{ERROR_HELP[e.error_type.split(' (')[0]] ?? 'The AI service returned an error.'}</td>
                  <td className="num">{e.count}</td>
                  <td>{timeAgo(e.last_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

function CommentsCard({ comments, onOpenChat }) {
  if (comments.length === 0) return null
  return (
    <Card title="User comments" subtitle="What people wrote with their feedback">
      <ul className="comments">
        {comments.map((c) => (
          <li key={c.message_id}>
            <span aria-label={c.rating > 0 ? 'Good reply' : 'Bad reply'}>{c.rating > 0 ? '👍' : '👎'}</span>
            <span className="wrap">“{c.comment}”</span>
            <button className="link" onClick={() => onOpenChat(c.session_id)}>Open chat</button>
            <span className="sub">{timeAgo(c.at)}</span>
          </li>
        ))}
      </ul>
    </Card>
  )
}

function RecentTable({ rows, onOpenChat }) {
  if (rows.length === 0) return null
  return (
    <Card title="Recent replies" subtitle="The latest 20 replies with their measurements. Click a reply to open its chat.">
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>When</th><th>Mood</th><th>Reply</th><th className="num">Time</th><th className="num">Tokens</th>
              <th>Feedback</th><th>Checks</th><th className="num">AI score</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.message_id}>
                <td>{timeAgo(r.created_at)}</td>
                <td title={r.emotion ?? 'Unknown'}>{r.emotion ? moodOf(r.emotion).emoji : '❔'}</td>
                <td><button className="link preview" onClick={() => onOpenChat(r.session_id)} title={r.preview}>{r.preview}</button></td>
                <td className="num">{seconds(r.latency_ms)}</td>
                <td className="num">{compact(r.total_tokens)}</td>
                <td>{r.rating === 1 ? '👍' : r.rating === -1 ? '👎' : <span className="sub">–</span>}</td>
                <td>{r.failed_checks.length === 0 ? '✅' : `⚠️ ${r.failed_checks.map((k) => CHECK_SHORT[k] ?? k).join(', ')}`}</td>
                <td className="num" title={r.judge_reason ?? 'Not evaluated yet'}>
                  {r.helpfulness == null ? <span className="sub">–</span> : `${r.helpfulness} · ${r.tone_match}`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="sub">AI score = helpfulness · tone match, each out of 5. Hover it to read the evaluator’s reason.</p>
    </Card>
  )
}

// ---------- The page ----------
export default function Monitoring({ onOpenChat, onOpenSidebar }) {
  const colors = useChartColors()
  const [days, setDays] = useState(7)
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [reloadKey, setReloadKey] = useState(0)
  const reload = useCallback(() => setReloadKey((k) => k + 1), [])

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    api.monitoring({ days })
      .then((result) => !cancelled && setData(result))
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false))
    return () => { cancelled = true }
  }, [days, reloadKey])

  const c = data?.calls
  const f = data?.feedback
  const q = data?.quality

  return (
    <main className="chat dashboard">
      <header className="chat-header">
        <button className="icon-btn mobile-only" onClick={onOpenSidebar} aria-label="Open chats">
          <MenuIcon />
        </button>
        <h1 className="chat-title">LLM monitoring</h1>
      </header>

      <div className="thread">
        <div className="dash-inner">
          <div className="filters">
            <PeriodPicker days={days} onChange={setDays} />
            <button className="toggle" onClick={reload} disabled={loading}>Refresh</button>
            {loading && data && <span className="sub">Updating…</span>}
          </div>

          {error && <p className="banner error" role="alert">{error}</p>}
          {loading && !data && <p className="sub center">Loading monitoring data…</p>}

          {data && (
            <>
              <div className="stats">
                <StatTile label="AI calls" value={c.total.toLocaleString()}
                  note={c.total ? `${percent(c.error_rate)} failed (${c.errors})` : 'No calls yet'} />
                <StatTile label="Average response time" value={seconds(c.avg_latency_ms)}
                  note={c.p95_latency_ms != null ? `95% under ${seconds(c.p95_latency_ms)}` : ''} />
                <StatTile label="Tokens used" value={compact(c.total_tokens)}
                  note={[
                    c.avg_tokens_per_reply != null ? `${compact(c.avg_tokens_per_reply)} per reply` : '',
                    c.vision_calls ? `+ ${compact(c.vision_tokens)} reading ${c.vision_calls} ${c.vision_calls === 1 ? 'picture' : 'pictures'}` : '',
                    c.speech_calls ? `${c.speech_calls} voice ${c.speech_calls === 1 ? 'message' : 'messages'}` : '',
                  ].filter(Boolean).join(' · ')} />
                <StatTile label="Users satisfied" value={percent(f.satisfaction)}
                  note={f.up + f.down ? `👍 ${f.up} · 👎 ${f.down}` : 'No feedback yet'} />
                <StatTile label="Quality score" value={q.avg_auto_score == null ? '–' : `${Math.round(q.avg_auto_score)}%`}
                  note="of automatic checks passed" />
                <StatTile label="Mood check-ins" value={data.support.check_ins.toLocaleString()}
                  note={`${data.support.crisis} helpline ${data.support.crisis === 1 ? 'card' : 'cards'} shown`} />
              </div>

              <ResponseTimeChart data={data} colors={colors} />
              <CallsChart data={data} colors={colors} />
              <QualityCard quality={q} onEvaluated={reload} />
              <EmotionTable rows={data.by_emotion} />
              <ErrorsCard errors={data.errors_by_type} />
              <CommentsCard comments={f.recent_comments} onOpenChat={onOpenChat} />
              <RecentTable rows={data.recent} onOpenChat={onOpenChat} />
            </>
          )}
        </div>
      </div>
    </main>
  )
}
