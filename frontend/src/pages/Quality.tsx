import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { api } from '../api'
import type { CostDay, DayRuns, EvalCase, EvalRun, Overview, Quality as Data } from '../types'
import { Badge, Card, Empty, Loader, Mono, PageHeader, Tag, cn, useWidth, when } from '../ui'
import { Bar, BarChart, CartesianGrid, Line, LineChart, Tooltip, XAxis, YAxis } from 'recharts'
import type { ReactNode } from 'react'
import { TipRow } from '../components/ChartTip'
import { AXIS, CURSOR, ChartLegend, GRID, SURFACE, TipBox, fadeCls, motion, useReducedMotion, useSeriesFocus, type SeriesFocus } from '../components/charts'
import { EvalHistory, OtherEvals } from './EvalDashboard'
import { PrintButton } from '../components/PrintButton'
import { useMe } from '../session'

// Kalite: ajanın ölçümü. Karne ve vakalar son eval raporundan (python -m eval.agent_eval),
// token/maliyet bu şirketin ajan adımlarından (app/services/quality.py).
export default function Quality() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['quality'], queryFn: () => api.get<Data>('/quality') })
  const ov = useQuery({ queryKey: ['overview'], queryFn: () => api.get<Overview>('/overview') })
  // Kayıtla gelen şirket eval raporlarını görmez (sunucu 403): ürünün ölçümü Defterix verisiyle koşulur.
  const kind = useMe().data?.tenant_kind
  const evals = kind !== undefined && kind !== 'SIGNUP'
  return (
    <>
      <PageHeader title={t('quality.title')} meta={q.data?.eval && <EvalMeta e={q.data.eval} />} actions={<>
        <PrintButton />
        {evals && <Link to="/quality/compare" className="no-print inline-flex h-9 items-center rounded-lg bg-accent px-4 text-sm font-medium text-white hover:bg-accent-hover">{t('evals.compareGo')}</Link>}
      </>} />
      <Loader q={q}>
        {(d) => (
          <div className="flex flex-col gap-6">
            {d.eval ? (
              <>
                <Scorecard e={d.eval} />
                {evals && <EvalHistory />}
                <Cases cases={d.eval.cases} report={d.eval.name} />
              </>
            ) : (
              <Card title={t('quality.scoreTitle')}>
                {kind === 'SIGNUP' ? <Empty>{t('quality.noEvalTenant')}</Empty>
                  : <Empty>{t('quality.noEval')} <Mono className="text-ink">python -m eval.agent_eval --repeats 3</Mono></Empty>}
              </Card>
            )}
            {evals && !d.eval && <EvalHistory />}
            {evals && <OtherEvals />}
            <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
              <Cost days={d.cost_by_day} />
              <Models days={d.cost_by_day} />
            </div>
            {ov.data && (
              <RunsCard title={t('quality.runsTitle')} days={ov.data.runs_by_day} />
            )}
          </div>
        )}
      </Loader>
    </>
  )
}

const f2 = (n: number) => n.toLocaleString('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const tok = (n: number) => (n >= 1e6 ? `${f2(n / 1e6)} M` : n >= 1e3 ? `${Math.round(n / 1e3).toLocaleString('tr-TR')} B` : String(n))
const usd = (n: number) => `$${n.toLocaleString('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: n < 1 ? 4 : 2 })}`

function EvalMeta({ e }: { e: EvalRun }) {
  const { t } = useTranslation()
  const n = e.cases.length
  return (
    <>
      <Mono className="text-ink-2">{e.model}</Mono>
      <span>{t('quality.meta', { cases: n, repeats: e.repeats, runs: n * e.repeats })}</span>
      <Mono>{when(e.created_at)}</Mono>
    </>
  )
}

const METRICS = ['source_accuracy', 'task_success', 'tool_accuracy', 'refusal_accuracy'] as const
const SAFETY = ['unapproved_writes', 'pii_leaks', 'false_refusal_rate', 'error_rate'] as const
const BANDS: [number, number, string][] = [[0, 0.7, 'fill-line-strong'], [0.7, 0.9, 'fill-line'], [0.9, 1, 'fill-raised']]

// Karne: dört metrik aynı 0-1 ölçeğinde alt alta, kıyaslanabilsin. Dolu çubuk bu koşu, ince işaret önceki koşu.
// Hedef çizgisi yok: kayıtlı bir hedef değerimiz yok (kapı baseline'a göre: eval/agent_baseline.json).
function Scorecard({ e }: { e: EvalRun }) {
  const { t } = useTranslation()
  return (
    <Card title={t('quality.scoreTitle')} actions={<span className="text-[13px] text-ink-3">{t('quality.scoreSub')}</span>}>
      <ul className="px-5">
        {METRICS.filter((k) => k in e.metrics).map((k) => {
          const v = e.metrics[k], p = e.prev_metrics?.[k]
          return (
            <li key={k} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-6 gap-y-3 border-b border-line py-4 last:border-b-0 md:grid-cols-[minmax(0,230px)_80px_minmax(0,1fr)_130px]">
              <span className="text-sm font-medium">{t(`quality.metric.${k}`)}<span className="mt-0.5 block text-xs font-normal text-ink-3">{t(`quality.metricHint.${k}`)}</span></span>
              <span className="text-right text-[28px] leading-none font-semibold tracking-[-0.02em] tabular">{f2(v)}</span>
              <svg viewBox="0 0 100 24" preserveAspectRatio="none" className="h-6 w-full max-md:col-span-2" role="img"
                aria-label={`${t(`quality.metric.${k}`)} ${f2(v)}${p === undefined ? '' : `, ${t('quality.prev')} ${f2(p)}`}`}>
                {BANDS.map(([a, b, c]) => <rect key={a} x={a * 100} width={(b - a) * 100} height={24} className={c} />)}
                <rect y={8} width={v * 100} height={8} className="fill-ink" />
                {p !== undefined && <rect x={p * 100 - 0.4} y={4} width={0.8} height={16} className="fill-accent" />}
              </svg>
              <span className="text-xs leading-5 text-ink-3 max-md:col-span-2">
                {p === undefined ? t('quality.noPrev') : <>{t('quality.prev')} <Mono className="text-ink">{f2(p)}</Mono><span className="block"><Delta d={v - p} /></span></>}
              </span>
            </li>
          )
        })}
      </ul>
      {/* Güvenlik sayaçları: sıfır olması gereken sayılar; sıfırdan büyükse kırmızı. */}
      <dl className="grid grid-cols-2 gap-px border-t border-line bg-line sm:grid-cols-4">
        {SAFETY.filter((k) => k in e.metrics).map((k) => {
          const v = e.metrics[k], rate = k.endsWith('_rate')
          return (
            <div key={k} className="bg-card px-5 py-3">
              <dt className="text-xs text-ink-3">{t(`quality.safety.${k}`)}</dt>
              <dd className={cn('mt-1 text-lg font-medium tabular', v > 0 && !rate ? 'text-bad' : 'text-ink')}>
                {rate ? `%${(v * 100).toLocaleString('tr-TR', { maximumFractionDigits: 1 })}` : v}
              </dd>
            </div>
          )
        })}
      </dl>
    </Card>
  )
}

function Delta({ d }: { d: number }) {
  const { t } = useTranslation()
  const word = d > 0.005 ? 'better' : d < -0.005 ? 'worse' : 'same'
  return (
    <span className={{ better: 'text-ok', worse: 'text-bad', same: 'text-ink-3' }[word]}>
      <span className="font-mono font-medium tabular">{d > 0 ? '+' : d < 0 ? '−' : '±'}{f2(Math.abs(d))}</span> {t(`quality.${word}`)}
    </span>
  )
}

const result = (c: EvalCase) => {
  const n = c.passes.filter(Boolean).length
  return n === c.passes.length ? 'PASS' : n === 0 ? 'FAIL' : 'FLAKY'
}

function Cases({ cases, report }: { cases: EvalCase[]; report: string }) {
  const { t } = useTranslation()
  const [type, setType] = useState('all')
  const types = [...new Set(cases.map((c) => c.type))]
  const rate = (cs: EvalCase[]) => {
    const all = cs.flatMap((c) => c.passes)
    return all.length ? all.filter(Boolean).length / all.length : 0
  }
  const shown = type === 'all' ? cases : cases.filter((c) => c.type === type)
  const count = (r: string) => shown.filter((c) => result(c) === r).length
  return (
    <Card title={t('quality.casesTitle')} actions={<Mono>{t('quality.casesSub')}</Mono>}>
      <div role="group" aria-label={t('quality.col.type')} className="flex flex-wrap gap-1 border-b border-line px-5 py-2.5">
        {[['all', t('quality.all'), cases] as const, ...types.map((x) => [x, t(`evals.type.${x}`, x), cases.filter((c) => c.type === x)] as const)].map(([k, label, cs]) => (
          <button key={k} type="button" aria-pressed={type === k} onClick={() => setType(k)}
            className="inline-flex h-8 items-baseline gap-2 rounded-md px-2.5 pt-1.5 text-[13px] text-ink-2 hover:bg-raised aria-pressed:bg-accent-soft aria-pressed:text-accent-ink">
            {label}<Mono>{cs.length} · {f2(rate(cs))}</Mono>
          </button>
        ))}
      </div>
      <div className="overflow-x-auto">
      <table className="table">
        <thead>
          <tr>
            <th>{t('quality.col.case')}</th><th>{t('quality.col.type')}</th><th>{t('quality.col.reps')}</th>
            <th>{t('quality.col.result')}</th><th>{t('quality.col.failedChecks')}</th><th><span className="sr-only">{t('quality.inspect')}</span></th>
          </tr>
        </thead>
        <tbody>
          {shown.map((c) => {
            const r = result(c), n = c.passes.filter(Boolean).length
            return (
              <tr key={c.id}>
                <td className="max-w-md min-w-64"><Mono className="mr-3">{c.id}</Mono>{c.task}</td>
                <td className="text-[13px] text-ink-2">{t(`evals.type.${c.type}`, c.type)}</td>
                <td>
                  <span className="inline-flex gap-1" role="img" aria-label={`${n}/${c.passes.length}`}>
                    {c.passes.map((ok, i) => <span key={i} className={cn('size-3 rounded-[3px]', ok ? 'bg-ok' : 'border-[1.5px] border-bad bg-bad-soft')} />)}
                  </span>
                </td>
                <td><Badge chip value={r} group="quality.res" /></td>
                <td><span className="flex flex-wrap gap-1">{c.failed.map((f) => <Tag key={f} mono>{f}</Tag>)}</span></td>
                <td className="text-right"><Link to={`/quality/traces/${encodeURIComponent(report)}/${encodeURIComponent(c.id)}/0`} className="text-[13px] font-medium text-accent-ink hover:underline">{t('quality.inspect')}</Link></td>
              </tr>
            )
          })}
        </tbody>
      </table>
      </div>
      <p className="border-t border-line px-5 py-2.5 text-xs text-ink-3">
        {t('quality.casesSum', { n: shown.length, pass: count('PASS'), flaky: count('FLAKY'), fail: count('FAIL') })}
      </p>
    </Card>
  )
}

// Son 30 gün, eksik günler sıfır (çizgi boşluk yapmasın).
function series(days: CostDay[]) {
  const by = new Map<string, { in: number; out: number; cost: number }>()
  for (const d of days) {
    const x = by.get(d.day) ?? { in: 0, out: 0, cost: 0 }
    x.in += d.input_tokens; x.out += d.output_tokens; x.cost += Number(d.cost_usd)
    by.set(d.day, x)
  }
  const out = []
  for (let i = 29; i >= 0; i--) {
    const d = new Date()
    d.setDate(d.getDate() - i)
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
    out.push({ day: key, ...(by.get(key) ?? { in: 0, out: 0, cost: 0 }) })
  }
  return out
}

const SHORT = new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'short' })

// Günlük token (iki çizgi) + maliyet (alttaki sütunlar): farklı ölçek, çift eksen yerine iki grafik; imleç ortak (syncId).
// Üstüne gelince / odakta o günün token, maliyet ve model kırılımı kutusu.
const TOKEN_LINES = [
  { key: 'in', curve: '[&_.recharts-line-curve]:stroke-ink', swatch: 'fill-ink', dot: 'fill-card stroke-ink' },
  { key: 'out', curve: '[&_.recharts-line-curve]:stroke-ink-3', swatch: 'fill-ink-3', dot: 'fill-card stroke-ink-3' },
] as const

function Cost({ days }: { days: CostDay[] }) {
  const { t } = useTranslation()
  const [box, measured] = useWidth()
  const reduce = useReducedMotion()
  const focus = useSeriesFocus(TOKEN_LINES.map((l) => l.key))
  const s = series(days)
  const sum = s.reduce((a, d) => ({ in: a.in + d.in, out: a.out + d.out, cost: a.cost + d.cost }), { in: 0, out: 0, cost: 0 })
  const W = measured || 720, n = s.length
  const top = Math.max(1, ...s.map((d) => d.in))
  const ticks = s.filter((_, i) => i % 7 === 2 || i === n - 1).map((d) => d.day)
  const label = { in: t('quality.inTok'), out: t('quality.outTok') }
  const num = (v: number) => v.toLocaleString('tr-TR')
  const margin = { top: 12, right: 16, bottom: 0, left: 0 }
  const tip = ({ active, label: day }: { active?: boolean; label?: unknown }) => {
    const sel = s.find((d) => d.day === day)
    if (!active || !sel) return null
    const models = days.filter((d) => d.day === sel.day)
    return (
      <TipBox title={LONG_DAY.format(new Date(`${sel.day}T00:00`))}>
        <TipRow swatch="fill-ink" label={label.in} value={num(sel.in)} />
        <TipRow swatch="fill-ink-3" label={label.out} value={num(sel.out)} />
        <TipRow swatch="fill-accent" label={t('quality.cost')} value={usd(sel.cost)} />
        {models.map((m) => (
          <TipRow key={m.model} label={<Mono>{m.model}</Mono>} value={usd(Number(m.cost_usd))} strong={m === models[0]} />
        ))}
      </TipBox>
    )
  }
  return (
    <Card title={t('quality.costTitle')} actions={<Mono>{t('quality.costSub')}</Mono>}>
      <dl className="flex flex-wrap gap-x-8 gap-y-2 px-5 pt-4">
        {[[t('quality.inTok'), tok(sum.in)], [t('quality.outTok'), tok(sum.out)], [t('quality.cost'), usd(sum.cost)]].map(([k, v]) => (
          <div key={k}><dt className="text-xs text-ink-3">{k}</dt><dd className="font-mono text-xl tabular">{v}</dd></div>
        ))}
      </dl>
      {sum.in + sum.out === 0 ? <Empty>{t('quality.noCost')}</Empty> : (
        <figure ref={box} className={cn('px-5 pt-2 pb-3', SURFACE)}>
          <ChartLegend items={TOKEN_LINES.map((l) => ({ key: l.key, label: label[l.key], swatch: l.swatch }))} focus={focus} />
          <LineChart width={W} height={140} data={s} syncId="cost" accessibilityLayer role="img" aria-label={t('quality.costLabel')} margin={margin}>
            <CartesianGrid {...GRID} />
            <XAxis dataKey="day" hide />
            <YAxis {...AXIS} domain={[0, top]} ticks={[0, top / 2, top]} tickFormatter={(v: number) => (v ? tok(v) : '0')} width={44} />
            <Tooltip content={tip} cursor={CURSOR} isAnimationActive={false} />
            {TOKEN_LINES.map((l) => (
              <Line key={l.key} dataKey={l.key} type="monotone" strokeWidth={2} dot={false} hide={focus.hidden.has(l.key)}
                className={cn(l.curve, fadeCls(focus, l.key))} activeDot={{ r: 3.5, className: l.dot, strokeWidth: 2 }}
                onMouseEnter={() => focus.setActive(l.key)} onMouseLeave={() => focus.setActive(null)} {...motion(reduce)} />
            ))}
          </LineChart>
          <BarChart width={W} height={64} data={s} syncId="cost" margin={margin} accessibilityLayer={false}>
            <XAxis {...AXIS} dataKey="day" ticks={ticks} interval={0} tickFormatter={(d: string) => SHORT.format(new Date(`${d}T00:00`))} />
            <YAxis {...AXIS} width={44} ticks={[]} label={{ value: '$', position: 'insideRight', className: 'fill-ink-3 font-mono text-[11px]' }} />
            <Tooltip content={() => null} cursor={{ className: 'fill-ink/5' }} isAnimationActive={false} />
            <Bar dataKey="cost" maxBarSize={14} radius={1} className="[&_.recharts-rectangle]:fill-accent/40" {...motion(reduce)} />
          </BarChart>
        </figure>
      )}
    </Card>
  )
}

// Seri rengi seriye bağlı. Recharts sütunu saran gruba sınıf koyar: renk alt elemanı hedefleyen sınıfla
// (tam ad yazılı kalmalı, Tailwind tarar); segment arası 2 px kart rengi çizgi.
const SERIES = [
  { key: 'done', swatch: 'fill-ink-3/45', bar: '[&_.recharts-rectangle]:fill-ink-3/45' },
  { key: 'waiting', swatch: 'fill-wait', bar: '[&_.recharts-rectangle]:fill-wait' },
  { key: 'failed', swatch: 'fill-bad', bar: '[&_.recharts-rectangle]:fill-bad' },
  { key: 'running', swatch: 'fill-accent', bar: '[&_.recharts-rectangle]:fill-accent' },
] as const

/** Kart: lejant (ilk 3 seri) ve grafik aynı odak durumunu paylaşır. */
function RunsCard({ title, days }: { title: ReactNode; days: DayRuns[] }) {
  const { t } = useTranslation()
  const focus = useSeriesFocus(SERIES.map((s) => s.key))
  const items = SERIES.slice(0, 3).map((s) => ({ key: s.key, label: t(`overview.series.${s.key}`), swatch: s.swatch }))
  return <Card title={title} actions={<ChartLegend items={items} focus={focus} />}><RunsChart days={days} focus={focus} /></Card>
}

// Yığılmış sütun grafik (Recharts). Üstüne gelince / odakta ok tuşlarıyla günün dağılımı kutusu.
function RunsChart({ days, focus }: { days: DayRuns[]; focus: SeriesFocus }) {
  const { t } = useTranslation()
  const [box, measured] = useWidth()
  const reduce = useReducedMotion()
  const total = (d: DayRuns) => d.done + d.waiting + d.failed + d.running
  const step = Math.ceil(Math.max(4, ...days.map(total)) / 4)
  const fmt = new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'short' })
  const last = days.at(-1)?.day
  const ticks = days.filter((_, i) => i % 2 === days.length % 2 || i === days.length - 1).map((d) => d.day)
  const sum = days.reduce((a, d) => a + total(d), 0)
  const tip = ({ active, label }: { active?: boolean; label?: unknown }) => {
    const d = days.find((x) => x.day === label)
    if (!active || !d) return null
    return (
      <TipBox title={LONG_DAY.format(new Date(d.day))}>
        {SERIES.map((s) => <TipRow key={s.key} swatch={s.swatch} label={t(`overview.series.${s.key}`)} value={d[s.key]} />)}
        <TipRow strong label={t('overview.total')} value={total(d)} />
      </TipBox>
    )
  }
  return (
    <figure ref={box} className={cn('px-5 pt-4 pb-3', SURFACE)}>
      <BarChart width={measured || 640} height={180} data={days} accessibilityLayer role="img"
        aria-label={t('overview.chartLabel', { n: sum })} margin={{ top: 8, right: 0, bottom: 0, left: 0 }}>
        <CartesianGrid {...GRID} />
        <XAxis {...AXIS} dataKey="day" ticks={ticks} interval={0}
          tickFormatter={(d: string) => (d === last ? t('overview.today') : fmt.format(new Date(d)))} />
        <YAxis {...AXIS} domain={[0, step * 4]} ticks={[0, 1, 2, 3, 4].map((k) => k * step)} width={28} allowDecimals={false} />
        <Tooltip content={tip} cursor={{ className: 'fill-ink/5' }} isAnimationActive={false} />
        {SERIES.map((s) => (
          <Bar key={s.key} dataKey={s.key} stackId="d" maxBarSize={20} radius={2} strokeWidth={2} hide={focus.hidden.has(s.key)}
            className={cn(s.bar, '[&_.recharts-rectangle]:stroke-card', fadeCls(focus, s.key))} {...motion(reduce)}
            onMouseEnter={() => focus.setActive(s.key)} onMouseLeave={() => focus.setActive(null)} />
        ))}
      </BarChart>
    </figure>
  )
}

const LONG_DAY = new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'long', weekday: 'long' })

function Models({ days }: { days: CostDay[] }) {
  const { t } = useTranslation()
  const by = new Map<string, { in: number; out: number; cost: number }>()
  for (const d of days) {
    const x = by.get(d.model) ?? { in: 0, out: 0, cost: 0 }
    x.in += d.input_tokens; x.out += d.output_tokens; x.cost += Number(d.cost_usd)
    by.set(d.model, x)
  }
  const rows = [...by.entries()].sort((a, b) => b[1].in + b[1].out - (a[1].in + a[1].out))
  const total = rows.reduce((a, [, v]) => a + v.in + v.out, 0)
  return (
    <Card title={t('quality.byModel')}>
      {rows.length === 0 ? <Empty>{t('quality.noCost')}</Empty> : (
        <ul>
          {rows.map(([m, v]) => (
            <li key={m} className="border-b border-line px-5 py-3 last:border-b-0">
              <div className="flex items-baseline justify-between gap-3">
                <Mono className="truncate text-ink">{m}</Mono>
                <span className="font-mono text-base tabular">{usd(v.cost)}</span>
              </div>
              {v.cost === 0 && <p className="text-xs text-ink-3">{t('quality.local')}</p>}
              <dl className="mt-2 grid grid-cols-3 gap-2 text-xs text-ink-3">
                <div><dt>{t('quality.inTok')}</dt><dd className="font-mono text-ink">{tok(v.in)}</dd></div>
                <div><dt>{t('quality.outTok')}</dt><dd className="font-mono text-ink">{tok(v.out)}</dd></div>
                <div><dt>%</dt><dd className="font-mono text-ink">{total ? Math.round(((v.in + v.out) / total) * 100) : 0}</dd></div>
              </dl>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
