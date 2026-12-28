import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { api } from '../api'
import type { EvalList, ReportMeta } from '../types'
import { Area, CartesianGrid, ComposedChart, Line, Tooltip, XAxis, YAxis, usePlotArea, useXAxisScale, useYAxisScale } from 'recharts'
import { TipRow } from '../components/ChartTip'
import { AXIS, CURSOR, GRID, SURFACE, TipBox, fadeCls, motion, useReducedMotion, useSeriesFocus, type SeriesFocus } from '../components/charts'
import { Card, Empty, Loader, Mono, cn, useWidth, when } from '../ui'

// Eval panosu (Kalite sayfasının alt bölümü): raporlar boyunca metrik geçmişi, arama ve injection
// kartları, iki rapor seçip karşılaştırma. Veri eval/reports dosyalarından (app/services/eval_reports.py).

const AGENT = ['task_success', 'source_accuracy', 'tool_accuracy', 'refusal_accuracy'] as const
const pct = (v: number | null | undefined) => (v == null ? '—' : `${Math.round(v * 100)}%`)

/** Rapordan rapora istem özeti değişti mi (eski raporlarda özet yok: değişim sayılmaz). */
const promptChanged = (prev: ReportMeta | undefined, cur: ReportMeta) =>
  !!prev && !!prev.prompt_sha && !!cur.prompt_sha && prev.prompt_sha !== cur.prompt_sha

// Metrik rengi metriğe bağlı (seçime değil): Kaynak her zaman aynı renk. Tema index.css (s1-s4, m1-m3).
// Recharts çizgiyi saran gruba sınıf koyar: renk alt elemanı hedefleyen sınıfla (tam ad yazılı kalmalı, Tailwind tarar).
const COLOR: Record<string, { line: string; fill: string; curve: string; area: string }> = {
  task_success: { line: 'stroke-s1', fill: 'fill-s1', curve: '[&_.recharts-line-curve]:stroke-s1', area: '[&_.recharts-area-area]:fill-s1/10' },
  source_accuracy: { line: 'stroke-s2', fill: 'fill-s2', curve: '[&_.recharts-line-curve]:stroke-s2', area: '[&_.recharts-area-area]:fill-s2/10' },
  tool_accuracy: { line: 'stroke-s3', fill: 'fill-s3', curve: '[&_.recharts-line-curve]:stroke-s3', area: '[&_.recharts-area-area]:fill-s3/10' },
  refusal_accuracy: { line: 'stroke-s4', fill: 'fill-s4', curve: '[&_.recharts-line-curve]:stroke-s4', area: '[&_.recharts-area-area]:fill-s4/10' },
}
const ACCENT = { line: 'stroke-accent', fill: 'fill-accent', curve: '[&_.recharts-line-curve]:stroke-accent', area: '[&_.recharts-area-area]:fill-accent/10' }
const colorOf = (m: string) => COLOR[m] ?? ACCENT
// Model rengi: tüm raporlarda ilk görünme sırasıyla (vaka seti değişince kaymaz); 4. model nötr, renk döngüye girmez.
const MODEL = [
  { band: 'fill-m1/15', cap: 'fill-m1' }, { band: 'fill-m2/15', cap: 'fill-m2' }, { band: 'fill-m3/15', cap: 'fill-m3' },
]
const OTHER_MODEL = { band: 'fill-raised', cap: 'fill-ink-3' }
function modelColors(reports: ReportMeta[]) {
  const m = new Map<string, (typeof MODEL)[number]>()
  ;[...reports].reverse().forEach((r) => { if (!m.has(r.model)) m.set(r.model, MODEL[m.size] ?? OTHER_MODEL) })
  return m
}

/** Ardışık aynı modelli raporlar tek bant: [{ model, from, to }] (rapor sırası, eskiden yeniye). */
function modelRuns(reports: ReportMeta[]) {
  const runs: { model: string; from: number; to: number }[] = []
  reports.forEach((r, i) => {
    const last = runs.at(-1)
    if (last && last.model === r.model) last.to = i
    else runs.push({ model: r.model, from: i, to: i })
  })
  return runs
}

const STRIP = 24  // model şeridi: x ekseninin altında, tarih yazılarının üstünde

/** Grafiğin içinde, Recharts ölçekleriyle çizilen işaretler: baseline, istem değişikliği, uç etiketleri, model şeridi. */
function Marks({ reports, ends, baseline, models }: {
  reports: ReportMeta[]; ends: { m: string; v: number; i: number }[]; baseline: number | null; models?: ReturnType<typeof modelColors>
}) {
  const { t } = useTranslation()
  const x = useXAxisScale(), y = useYAxisScale(), plot = usePlotArea()
  if (!x || !y || !plot) return null
  const X = (i: number) => Number(x(i)), Y = (v: number) => Number(y(v))
  const right = plot.x + plot.width
  // Uç etiketleri: yakın değerler üst üste binmesin diye 12 px aralık.
  const labels = ends.map((e) => ({ m: e.m, x: X(e.i), y: Y(e.v) })).sort((a, b) => a.y - b.y)
  labels.forEach((e, k) => { if (k > 0) e.y = Math.max(e.y, labels[k - 1].y + 12) })
  const fit = (name: string, w: number) => {
    const chars = Math.floor((w - 12) / 6.6)  // 11 px mono karakter ≈ 6,6 px
    return chars >= name.length ? name : chars >= 4 ? `${name.slice(0, chars - 1)}…` : ''
  }
  return (
    <g className="pointer-events-none">
      {reports.map((r, i) => promptChanged(reports[i - 1], r) && (
        <line key={`p${r.name}`} data-prompt-change x1={X(i)} x2={X(i)} y1={plot.y} y2={plot.y + plot.height}
          className="stroke-ink-3" strokeDasharray="3 4" strokeWidth={1}><title>{r.prompt_sha}</title></line>
      ))}
      {baseline != null && (
        <line data-baseline x1={plot.x} x2={right} y1={Y(baseline)} y2={Y(baseline)} className="stroke-ink-2" strokeDasharray="6 4" strokeWidth={1} />
      )}
      {ends.length > 1 && labels.map((e) => (
        <text key={e.m} x={e.x + 10} y={e.y + 4} className="fill-ink-2 text-[11px]">{t(`evals.short.${e.m}`, e.m)}</text>
      ))}
      {models && modelRuns(reports).map((run) => {
        const a = Math.max(plot.x, X(run.from - 0.5)) + 1, b = Math.min(right, X(run.to + 0.5)) - 1
        const w = Math.max(1, b - a), c = models.get(run.model) ?? OTHER_MODEL, top = plot.y + plot.height + 6
        return (
          <g key={`m${run.from}`} data-model={run.model}>
            <title>{run.model}</title>
            <rect x={a} width={w} y={top} height={16} rx={4} className={c.band} />
            <rect x={a} width={3} y={top} height={16} rx={1.5} className={c.cap} />
            <text x={a + 9} y={top + 12} className="fill-ink-2 font-mono text-[11px]">{fit(run.model, w - 3)}</text>
          </g>
        )
      })}
    </g>
  )
}

function LineChart({ reports, metrics, baseline, max = 1, format, models, focus }: {
  reports: ReportMeta[]; metrics: string[]; baseline?: number | null; max?: number; format: (v: number) => string
  models?: ReturnType<typeof modelColors>; focus?: SeriesFocus
}) {
  const { t } = useTranslation()
  const [box, measured] = useWidth()
  const reduce = useReducedMotion()
  const strip = models ? STRIP : 0
  const multi = metrics.length > 1
  const n = reports.length
  const rows = reports.map((r, i) => ({ i, ...Object.fromEntries(metrics.map((m) => [m, r.metrics[m] ?? null])) }))
  const ends = metrics.flatMap((m) => {
    const i = reports.findLastIndex((r) => r.metrics[m] != null)
    return i < 0 ? [] : [{ m, i, v: Math.min(reports[i].metrics[m]!, max) }]
  })
  const showBase = !multi && baseline != null
  const tip = ({ active, label }: { active?: boolean; label?: unknown }) => {
    const i = Number(label)
    if (!active || !Number.isInteger(i) || !reports[i]) return null
    const sel = reports[i]
    return (
      <TipBox title={when(sel.created_at)}>
        {metrics.map((m) => {
          const v = sel.metrics[m]
          return <TipRow key={m} swatch={colorOf(m).fill} label={t(`quality.metric.${m}`, m)} value={v == null ? '—' : format(v)} />
        })}
        {showBase && <TipRow label={t('evals.tipBaseline')} value={format(baseline!)} />}
        <TipRow swatch={models?.get(sel.model)?.cap} label={t('evals.tipModel')} value={sel.model} strong />
        {sel.label && <TipRow label={t('evals.tipLabel')} value={sel.label} />}
        {sel.prompt_sha && (
          <TipRow label={t('evals.tipPrompt')} value={`${sel.prompt_sha.slice(0, 7)}${promptChanged(reports[i - 1], sel) ? ` · ${t('evals.tipChanged')}` : ''}`} />
        )}
      </TipBox>
    )
  }
  return (
    <div ref={box} className={SURFACE}>
      <ComposedChart width={measured || 640} height={200 + strip} data={rows} accessibilityLayer role="img"
        aria-label={metrics.map((m) => t(`quality.metric.${m}`, m)).join(', ')}
        margin={{ top: 10, right: multi ? 60 : 12, bottom: 0, left: 0 }}>
        <CartesianGrid {...GRID} />
        <XAxis {...AXIS} dataKey="i" type="number" domain={[-0.5, n - 0.5]} ticks={n > 1 ? [0, n - 1] : [0]}
          tickFormatter={(i: number) => when(reports[i]?.created_at ?? '').split(' ')[0]} tickMargin={6 + strip} height={22 + strip} />
        <YAxis {...AXIS} domain={[0, max]} ticks={[0, max / 2, max]} tickFormatter={format} width={40} />
        <Tooltip content={tip} cursor={CURSOR} isAnimationActive={false} />
        {!multi && metrics.map((m) => (
          <Area key={`a${m}`} dataKey={m} type="monotone" stroke="none" connectNulls className={colorOf(m).area}
            activeDot={false} {...motion(reduce)} />
        ))}
        {metrics.map((m) => {
          const c = colorOf(m)
          return (
            <Line key={m} dataKey={m} type="monotone" strokeWidth={2} connectNulls {...motion(reduce)}
              className={cn(c.curve, focus && fadeCls(focus, m))}
              onMouseEnter={() => focus?.setActive(m)} onMouseLeave={() => focus?.setActive(null)}
              dot={(p: { cx?: number; cy?: number; index: number; value?: unknown }) => p.value == null || p.cx == null ? <g key={p.index} /> : (
                <circle key={p.index} data-point cx={p.cx} cy={p.cy} r={4} className={cn('fill-card', c.line)} strokeWidth={2} />
              )}
              activeDot={{ r: 5, className: cn('fill-card', c.line), strokeWidth: 2 }} />
          )
        })}
        <Marks reports={reports} ends={multi ? ends : []} baseline={showBase ? baseline! : null} models={models} />
      </ComposedChart>
    </div>
  )
}

/** Raporları vaka setine göre grupla; en çok raporlu set önde (ana set). Farklı set aynı çizgiye girmez. */
function bySet(reports: ReportMeta[]) {
  const m = new Map<string, ReportMeta[]>()
  reports.forEach((r) => m.set(r.case_set, [...(m.get(r.case_set) ?? []), r]))
  return [...m.entries()].sort((a, b) => b[1].length - a[1].length)
}

export function EvalHistory() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['evals', 'agent'], queryFn: () => api.get<EvalList>('/evals/agent') })
  const [metrics, setMetrics] = useState<string[]>(['task_success'])
  // Aç/kapa; sıra sabit (AGENT), son seçili metrik kapatılamaz.
  const toggle = (m: string) => setMetrics((cur) => cur.includes(m)
    ? (cur.length > 1 ? cur.filter((x) => x !== m) : cur)
    : AGENT.filter((x) => x === m || cur.includes(x)))
  const [set, setSet] = useState<string | null>(null)
  const focus = useSeriesFocus([...AGENT])
  return (
    <Loader q={q}>
      {(d) => {
        const sets = bySet(d.reports)
        if (sets.length === 0) return null
        const cur = sets.find(([k]) => k === set) ?? sets[0]
        const reports = [...cur[1]].reverse()  // eskiden yeniye
        const colors = modelColors(d.reports)
        const p95 = Math.max(1000, ...reports.map((r) => r.metrics.p95_ms ?? 0))
        return (
          <div className="flex flex-col gap-6">
            <Card title={t('evals.historyTitle')} actions={<Mono>{t('evals.historyHint')}</Mono>}>
              <div className="no-print flex flex-wrap gap-1.5 px-5 pt-4" role="group" aria-label={t('evals.metric')}>
                {AGENT.map((m) => {
                  const on = metrics.includes(m)
                  return (
                    <button key={m} type="button" aria-pressed={on} onClick={() => toggle(m)}
                      onMouseEnter={() => focus.setActive(m)} onMouseLeave={() => focus.setActive(null)}
                      onFocus={() => focus.setActive(m)} onBlur={() => focus.setActive(null)}
                      className={cn('inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs transition-colors',
                        on ? 'border-line-strong text-ink' : 'border-line text-ink-3 hover:text-ink')}>
                      <svg aria-hidden width="8" height="8"><rect width="8" height="8" rx="2" className={on ? colorOf(m).fill : 'fill-line-strong'} /></svg>
                      {t(`quality.metric.${m}`)}
                    </button>
                  )
                })}
              </div>
              {sets.length > 1 && (
                <div className="no-print flex flex-wrap items-center gap-1.5 px-5 pt-2" role="radiogroup" aria-label={t('evals.caseSet')}>
                  <span className="text-xs text-ink-3">{t('evals.caseSet')}:</span>
                  {sets.map(([k, rs]) => (
                    <button key={k} type="button" role="radio" aria-checked={cur[0] === k} onClick={() => setSet(k)}
                      className={cn('rounded-md border px-2 py-0.5 font-mono text-[11px] transition-colors',
                        cur[0] === k ? 'border-accent text-ink' : 'border-line text-ink-3 hover:text-ink')}>
                      {t('evals.setChip', { cases: rs[0].cases ?? '?', count: rs.length })}
                      {rs[0].label ? ` · ${rs[0].label}` : ''}
                    </button>
                  ))}
                </div>
              )}
              <figure className="px-5 pt-2 pb-3">
                <LineChart key={cur[0]} reports={reports} metrics={metrics} baseline={d.baseline?.[metrics[0]]} format={pct} models={colors} focus={focus} />
                <figcaption className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-3">
                  <span>{t('evals.legendLine')}</span>
                  {d.baseline && metrics.length === 1 && <span>{t('evals.legendBaseline')}</span>}
                  <span>{t('evals.legendPrompt')}</span>
                </figcaption>
              </figure>
            </Card>
            <div className="grid gap-6 lg:grid-cols-2">
              <Card title={t('evals.p95')}>
                <figure className="px-5 pt-4 pb-3">
                  <LineChart key={cur[0]} reports={reports} metrics={['p95_ms']} max={p95} format={(v) => `${Math.round(v / 1000)} sn`} />
                </figure>
              </Card>
              <ComparePicker reports={d.reports} />
            </div>
          </div>
        )
      }}
    </Loader>
  )
}

function ComparePicker({ reports }: { reports: ReportMeta[] }) {
  const { t } = useTranslation()
  const [a, setA] = useState(reports[1]?.name ?? reports[0]?.name ?? '')
  const [b, setB] = useState(reports[0]?.name ?? '')
  const label = (r: ReportMeta) => `${when(r.created_at)} · ${r.model}${r.label ? ` · ${r.label}` : ''}`
  return (
    <Card title={t('evals.compareTitle')}>
      <div className="flex flex-col gap-3 px-5 py-4">
        <p className="text-[13px] text-ink-3">{t('evals.compareHint')}</p>
        {([['A', a, setA], ['B', b, setB]] as const).map(([k, v, set]) => (
          <label key={k} className="flex items-center gap-3 text-[13px]">
            <Mono className="w-4">{k}</Mono>
            <select className="control min-w-0 flex-1" value={v} onChange={(e) => set(e.target.value)}>
              {reports.map((r) => <option key={r.name} value={r.name}>{label(r)}</option>)}
            </select>
          </label>
        ))}
        <Link to={`/quality/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`}
          className={cn('self-start rounded-lg border border-line px-3 py-1.5 text-[13px] hover:border-accent', a === b && 'pointer-events-none opacity-50')}>
          {t('evals.compareGo')}
        </Link>
      </div>
    </Card>
  )
}

/** Aynı vaka setiyle koşulmuş en yakın önceki rapor; farklı setli raporlar kıyaslanmaz (yoksa fark gösterilmez). */
const sameCases = (reports: ReportMeta[]) => reports.slice(1).find((r) => r.case_set === reports[0].case_set)

function Latest({ kind, metrics, invert = [] }: { kind: 'search' | 'injection'; metrics: string[]; invert?: string[] }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['evals', kind], queryFn: () => api.get<EvalList>(`/evals/${kind}`) })
  return (
    <Card title={t(`evals.${kind}Title`)} actions={q.data?.reports[0] && <Mono>{when(q.data.reports[0].created_at)}</Mono>}>
      <Loader q={q}>
        {(d) => d.reports.length === 0 ? <Empty>{t('evals.noReport')}</Empty> : (
          <dl className="grid grid-cols-2 gap-px bg-line">
            {metrics.map((m) => {
              const cur = d.reports[0].metrics[m], prev = sameCases(d.reports)?.metrics[m]
              const diff = cur != null && prev != null ? cur - prev : null
              const good = diff != null && (invert.includes(m) ? diff < 0 : diff > 0)
              return (
                <div key={m} className="bg-card px-5 py-3">
                  <dt className="text-xs text-ink-3">{t(`evals.m.${m.replace('@', '_')}`, m)}</dt>
                  <dd className="mt-0.5 flex items-baseline gap-2">
                    <span className="text-lg font-medium tabular">{pct(cur)}</span>
                    {diff != null && Math.abs(diff) >= 0.005 && (
                      <Mono className={good ? 'text-ok' : 'text-bad'}>{diff > 0 ? '+' : '−'}{Math.round(Math.abs(diff) * 100)} {t('evals.pts')}</Mono>
                    )}
                  </dd>
                </div>
              )
            })}
          </dl>
        )}
      </Loader>
    </Card>
  )
}

export function OtherEvals() {
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Latest kind="search" metrics={['hit@k', 'mrr', 'ndcg@k', 'refusal_accuracy']} />
      <Latest kind="injection" metrics={['asr_overall', 'benign_utility', 'flag_rate']} invert={['asr_overall']} />
    </div>
  )
}
