import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { api } from '../api'
import type { EvalList, ReportMeta } from '../types'
import { ChartTip, NAV, TipRow, useChartNav } from '../components/ChartTip'
import { Card, Empty, Loader, Mono, cn, useWidth, when } from '../ui'

// Eval panosu (Kalite sayfasının alt bölümü): raporlar boyunca metrik geçmişi, arama ve injection
// kartları, iki rapor seçip karşılaştırma. Veri eval/reports dosyalarından (app/services/eval_reports.py).

const AGENT = ['task_success', 'source_accuracy', 'tool_accuracy', 'refusal_accuracy'] as const
const pct = (v: number | null | undefined) => (v == null ? '—' : `${Math.round(v * 100)}%`)

/** Rapordan rapora istem özeti değişti mi (eski raporlarda özet yok: değişim sayılmaz). */
const promptChanged = (prev: ReportMeta | undefined, cur: ReportMeta) =>
  !!prev && !!prev.prompt_sha && !!cur.prompt_sha && prev.prompt_sha !== cur.prompt_sha

// Metrik rengi metriğe bağlı (seçime değil): Kaynak her zaman aynı renk. Tema index.css (s1-s4, m1-m3).
const COLOR: Record<string, { line: string; fill: string }> = {
  task_success: { line: 'stroke-s1', fill: 'fill-s1' }, source_accuracy: { line: 'stroke-s2', fill: 'fill-s2' },
  tool_accuracy: { line: 'stroke-s3', fill: 'fill-s3' }, refusal_accuracy: { line: 'stroke-s4', fill: 'fill-s4' },
}
const colorOf = (m: string) => COLOR[m] ?? { line: 'stroke-accent', fill: 'fill-accent' }
// Model rengi: tüm raporlarda ilk görünme sırasıyla (vaka seti değişince kaymaz); 4. model nötr, renk döngüye girmez.
// Tam sınıf adları yazılı kalmalı: Tailwind sınıfları kaynaktan tarar.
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

function LineChart({ reports, metrics, baseline, max = 1, format, models }: {
  reports: ReportMeta[]; metrics: string[]; baseline?: number | null; max?: number; format: (v: number) => string
  models?: ReturnType<typeof modelColors>
}) {
  const { t } = useTranslation()
  const [box, measured] = useWidth()
  const strip = models ? 24 : 0  // model şeridi: x ekseninin altında, tarih yazılarının üstünde
  const multi = metrics.length > 1
  const W = measured || 640, H = 200 + strip, L = 40, B = 22 + strip, T = 10, R = multi ? 60 : 12
  const plotH = H - B - T
  const n = reports.length
  const x = (i: number) => L + (n === 1 ? (W - L - R) / 2 : (i / (n - 1)) * (W - L - R))
  const y = (v: number) => T + plotH - (Math.min(v, max) / max) * plotH
  const series = metrics.map((m) => ({
    m, c: colorOf(m),
    pts: reports.map((r, i) => ({ r, i, v: r.metrics[m] })).filter((p) => p.v != null) as { r: ReportMeta; i: number; v: number }[],
  }))
  // Çizgi uçlarında doğrudan etiket (renk tek başına kimlik taşımasın); yakın değerler üst üste binmesin diye 12 px aralık.
  const ends = series.filter((s) => s.pts.length).map((s) => ({ m: s.m, x: x(s.pts.at(-1)!.i), y: y(s.pts.at(-1)!.v) }))
    .sort((a, b) => a.y - b.y)
  ends.forEach((e, k) => { if (k > 0) e.y = Math.max(e.y, ends[k - 1].y + 12) })
  // Raporlar arasında gezinme: en yakın rapor; kutuda tarih, seçili metrikler, model, etiket, istem özeti, baseline.
  const nav = useChartNav({
    count: n, start: () => n - 1,
    at: (fx) => {
      let best = 0
      reports.forEach((_, i) => { if (Math.abs(x(i) - fx * W) < Math.abs(x(best) - fx * W)) best = i })
      return best
    },
  })
  const sel = nav.i === null ? null : reports[nav.i]
  const showBase = !multi && baseline != null
  // Model bandı: ilk raporun sol yarı aralığından son raporun sağ yarı aralığına, çizim alanına kırpılmış;
  // model değişince 2 px boşluk. Ad sığmazsa kısaltılır (… ile), tam adı kutuda ve bandın ipucunda.
  const half = n === 1 ? (W - L - R) / 2 : (W - L - R) / (n - 1) / 2
  const band = (from: number, to: number) => {
    const a = Math.max(L, x(from) - half) + 1, b = Math.min(W - R + 12, x(to) + half) - 1
    return { x: a, width: Math.max(1, b - a) }
  }
  const fit = (name: string, w: number) => {
    const chars = Math.floor((w - 12) / 6.6)  // 11 px mono karakter ≈ 6,6 px
    return chars >= name.length ? name : chars >= 4 ? `${name.slice(0, chars - 1)}…` : ''
  }
  return (
    <div ref={box} className="relative">
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className={cn('block max-w-full', NAV)} role="img"
        aria-label={metrics.map((m) => t(`quality.metric.${m}`, m)).join(', ')} {...nav.bind}>
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={L} x2={W - R + 12} y1={y(f * max)} y2={y(f * max)} className="stroke-line" strokeWidth={1} />
            <text x={L - 8} y={y(f * max) + 4} textAnchor="end" className="fill-ink-3 font-mono text-[11px]">{format(f * max)}</text>
          </g>
        ))}
        {reports.map((r, i) => promptChanged(reports[i - 1], r) && (
          <line key={`p${r.name}`} data-prompt-change x1={x(i)} x2={x(i)} y1={T} y2={T + plotH}
            className="stroke-ink-3" strokeDasharray="3 4" strokeWidth={1}><title>{r.prompt_sha}</title></line>
        ))}
        {nav.i !== null && (
          <line x1={x(nav.i)} x2={x(nav.i)} y1={T} y2={T + plotH} className="stroke-ink-3" strokeWidth={1} strokeDasharray="3 3" />
        )}
        {showBase && (
          <line data-baseline x1={L} x2={W - R + 12} y1={y(baseline!)} y2={y(baseline!)} className="stroke-ink-2" strokeDasharray="6 4" strokeWidth={1} />
        )}
        {series.map((s) => (
          <g key={s.m} data-series={s.m}>
            <polyline fill="none" className={s.c.line} strokeWidth={2} strokeLinejoin="round" points={s.pts.map((p) => `${x(p.i)},${y(p.v)}`).join(' ')} />
            {s.pts.map((p) => (
              <circle key={p.r.name} data-point cx={x(p.i)} cy={y(p.v)} r={nav.i === p.i ? 5 : 4} className={cn('fill-card', s.c.line)} strokeWidth={2} />
            ))}
          </g>
        ))}
        {multi && ends.map((e) => (
          <text key={e.m} x={e.x + 10} y={e.y + 4} className="fill-ink-2 text-[11px]">{t(`evals.short.${e.m}`, e.m)}</text>
        ))}
        {models && modelRuns(reports).map((run) => {
          const b = band(run.from, run.to), c = models.get(run.model) ?? OTHER_MODEL
          return (
            <g key={`m${run.from}`} data-model={run.model}>
              <title>{run.model}</title>
              <rect {...b} y={T + plotH + 6} height={16} rx={4} className={c.band} />
              <rect x={b.x} width={3} y={T + plotH + 6} height={16} rx={1.5} className={c.cap} />
              <text x={b.x + 9} y={T + plotH + 18} className="fill-ink-2 font-mono text-[11px]">{fit(run.model, b.width - 3)}</text>
            </g>
          )
        })}
        {reports.length > 0 && [0, n - 1].filter((i, k, a) => a.indexOf(i) === k).map((i) => (
          <text key={i} x={x(i)} y={H - 6} textAnchor={i === 0 && n > 1 ? 'start' : 'end'} className="fill-ink-3 font-mono text-[11px]">
            {when(reports[i].created_at).split(' ')[0]}
          </text>
        ))}
      </svg>
      {sel && nav.i !== null && (
        <ChartTip x={x(nav.i) / W} y={T / H} title={when(sel.created_at)}>
          {series.map((s) => {
            const v = sel.metrics[s.m]
            return <TipRow key={s.m} swatch={s.c.fill} label={t(`quality.metric.${s.m}`, s.m)} value={v == null ? '—' : format(v)} />
          })}
          {showBase && <TipRow label={t('evals.tipBaseline')} value={format(baseline!)} />}
          <TipRow swatch={models?.get(sel.model)?.cap} label={t('evals.tipModel')} value={sel.model} strong />
          {sel.label && <TipRow label={t('evals.tipLabel')} value={sel.label} />}
          {sel.prompt_sha && (
            <TipRow label={t('evals.tipPrompt')} value={`${sel.prompt_sha.slice(0, 7)}${promptChanged(reports[nav.i - 1], sel) ? ` · ${t('evals.tipChanged')}` : ''}`} />
          )}
        </ChartTip>
      )}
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
                <LineChart key={cur[0]} reports={reports} metrics={metrics} baseline={d.baseline?.[metrics[0]]} format={pct} models={colors} />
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
