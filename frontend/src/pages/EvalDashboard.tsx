import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { api } from '../api'
import type { EvalList, ReportMeta } from '../types'
import { Card, Empty, Loader, Mono, cn, when } from '../ui'

// Eval panosu (Kalite sayfasının alt bölümü): raporlar boyunca metrik geçmişi, arama ve injection
// kartları, iki rapor seçip karşılaştırma. Veri eval/reports dosyalarından (app/services/eval_reports.py).

const AGENT = ['task_success', 'source_accuracy', 'tool_accuracy', 'refusal_accuracy'] as const
const pct = (v: number | null | undefined) => (v == null ? '—' : `${Math.round(v * 100)}%`)

/** Rapordan rapora istem özeti değişti mi (eski raporlarda özet yok: değişim sayılmaz). */
const promptChanged = (prev: ReportMeta | undefined, cur: ReportMeta) =>
  !!prev && !!prev.prompt_sha && !!cur.prompt_sha && prev.prompt_sha !== cur.prompt_sha

/** Kutunun gerçek genişliği: grafik o genişlikte çizilir, viewBox büyütüp küçültmez (yazılar hep 11px). */
function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(0)
  useEffect(() => {
    const el = ref.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  return [ref, w] as const
}

function LineChart({ reports, metric, baseline, max = 1, format }: {
  reports: ReportMeta[]; metric: string; baseline?: number | null; max?: number; format: (v: number) => string
}) {
  const [box, measured] = useWidth()
  const W = measured || 640, H = 200, L = 40, B = 22, T = 10
  const plotH = H - B - T
  const n = reports.length
  const x = (i: number) => L + (n === 1 ? (W - L) / 2 : (i / (n - 1)) * (W - L - 12))
  const y = (v: number) => T + plotH - (Math.min(v, max) / max) * plotH
  const pts = reports.map((r, i) => ({ r, i, v: r.metrics[metric] })).filter((p) => p.v != null) as { r: ReportMeta; i: number; v: number }[]
  return (
    <div ref={box}>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img">
        {[0, 0.5, 1].map((f) => (
          <g key={f}>
            <line x1={L} x2={W} y1={y(f * max)} y2={y(f * max)} className="stroke-line" strokeWidth={1} />
            <text x={L - 8} y={y(f * max) + 4} textAnchor="end" className="fill-ink-3 font-mono text-[11px]">{format(f * max)}</text>
          </g>
        ))}
        {reports.map((r, i) => promptChanged(reports[i - 1], r) && (
          <line key={`p${r.name}`} data-prompt-change x1={x(i)} x2={x(i)} y1={T} y2={T + plotH}
            className="stroke-ink-3" strokeDasharray="3 4" strokeWidth={1}><title>{r.prompt_sha}</title></line>
        ))}
        {baseline != null && (
          <line data-baseline x1={L} x2={W} y1={y(baseline)} y2={y(baseline)} className="stroke-ok" strokeDasharray="6 4" strokeWidth={1} />
        )}
        <polyline fill="none" className="stroke-accent" strokeWidth={2} points={pts.map((p) => `${x(p.i)},${y(p.v)}`).join(' ')} />
        {pts.map((p) => (
          <circle key={p.r.name} data-point cx={x(p.i)} cy={y(p.v)} r={3.5} className="fill-card stroke-accent" strokeWidth={2}>
            <title>{`${when(p.r.created_at)} · ${p.r.model}${p.r.label ? ` · ${p.r.label}` : ''} · ${format(p.v)}`}</title>
          </circle>
        ))}
        {reports.length > 0 && [0, n - 1].filter((i, k, a) => a.indexOf(i) === k).map((i) => (
          <text key={i} x={x(i)} y={H - 6} textAnchor={i === 0 && n > 1 ? 'start' : 'end'} className="fill-ink-3 font-mono text-[11px]">
            {when(reports[i].created_at).split(' ')[0]}
          </text>
        ))}
      </svg>
    </div>
  )
}

export function EvalHistory() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['evals', 'agent'], queryFn: () => api.get<EvalList>('/evals/agent') })
  const [metric, setMetric] = useState<string>('task_success')
  return (
    <Loader q={q}>
      {(d) => {
        const reports = [...d.reports].reverse()  // eskiden yeniye
        if (reports.length === 0) return null
        const p95 = Math.max(1000, ...reports.map((r) => r.metrics.p95_ms ?? 0))
        return (
          <div className="flex flex-col gap-6">
            <Card title={t('evals.historyTitle')} actions={<Mono>{t('evals.historyHint')}</Mono>}>
              <div className="no-print flex flex-wrap gap-1.5 px-5 pt-4" role="radiogroup" aria-label={t('evals.metric')}>
                {AGENT.map((m) => (
                  <button key={m} type="button" role="radio" aria-checked={metric === m} onClick={() => setMetric(m)}
                    className={cn('rounded-md border px-2.5 py-1 text-xs transition-colors',
                      metric === m ? 'border-accent text-ink' : 'border-line text-ink-3 hover:text-ink')}>
                    {t(`quality.metric.${m}`)}
                  </button>
                ))}
              </div>
              <figure className="px-5 pt-2 pb-3">
                <LineChart reports={reports} metric={metric} baseline={d.baseline?.[metric]} format={pct} />
                <figcaption className="mt-1 flex flex-wrap gap-4 text-xs text-ink-3">
                  <span>{t('evals.legendLine', { metric: t(`quality.metric.${metric}`) })}</span>
                  {d.baseline && <span className="text-ok">{t('evals.legendBaseline')}</span>}
                  <span>{t('evals.legendPrompt')}</span>
                </figcaption>
              </figure>
            </Card>
            <div className="grid gap-6 lg:grid-cols-2">
              <Card title={t('evals.p95')}>
                <figure className="px-5 pt-4 pb-3">
                  <LineChart reports={reports} metric="p95_ms" max={p95} format={(v) => `${Math.round(v / 1000)} sn`} />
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
