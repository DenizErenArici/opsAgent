import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import type { CostDay, EvalCase, EvalRun, Overview, Quality as Data } from '../types'
import { Card, Empty, Loader, Mono, PageHeader, cn, useWidth, when } from '../ui'
import { ChartTip, NAV, TipRow, useChartNav } from '../components/ChartTip'
import { Legend, RunsChart } from './Overview'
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
      <PageHeader title={t('quality.title')} meta={q.data?.eval && <EvalMeta e={q.data.eval} />} actions={<PrintButton />} />
      <Loader q={q}>
        {(d) => (
          <div className="flex flex-col gap-6">
            {d.eval ? (
              <>
                <Scorecard e={d.eval} />
                <Cases cases={d.eval.cases} />
              </>
            ) : (
              <Card title={t('quality.scoreTitle')}>
                {kind === 'SIGNUP' ? <Empty>{t('quality.noEvalTenant')}</Empty>
                  : <Empty>{t('quality.noEval')} <Mono className="text-ink">python -m eval.agent_eval --repeats 3</Mono></Empty>}
              </Card>
            )}
            {evals && <EvalHistory />}
            {evals && <OtherEvals />}
            <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
              <Cost days={d.cost_by_day} />
              <Models days={d.cost_by_day} />
            </div>
            {ov.data && (
              <Card title={t('quality.runsTitle')} actions={<Legend />}><RunsChart days={ov.data.runs_by_day} /></Card>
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

// Karne: yatay "bullet" çubuklar. Koyu çubuk bu koşu, ince işaret önceki koşu. Hedef çizgisi yok:
// kayıtlı bir hedef değerimiz yok, uydurmuyoruz (kapı baseline'a göre: eval/agent_baseline.json).
function Scorecard({ e }: { e: EvalRun }) {
  const { t } = useTranslation()
  return (
    <Card title={t('quality.scoreTitle')} actions={<Mono>{t('quality.scoreSub')}</Mono>}>
      <ul className="px-5">
        {METRICS.filter((k) => k in e.metrics).map((k) => {
          const v = e.metrics[k], p = e.prev_metrics?.[k]
          const dv = p === undefined ? null : v - p
          return (
            <li key={k} className="grid grid-cols-[minmax(0,200px)_72px_minmax(0,1fr)_140px] items-center gap-5 border-b border-line py-4 last:border-b-0">
              <span>
                <span className="block text-sm">{t(`quality.metric.${k}`)}</span>
                <span className="block text-xs text-ink-3">{t(`quality.metricHint.${k}`)}</span>
              </span>
              <span className="text-right font-mono text-[26px] leading-none tabular">{f2(v)}</span>
              <svg viewBox="0 0 100 24" preserveAspectRatio="none" className="h-6 w-full" role="img"
                aria-label={`${t(`quality.metric.${k}`)} ${f2(v)}${p === undefined ? '' : `, ${t('quality.prev')} ${f2(p)}`}`}>
                {BANDS.map(([a, b, c]) => <rect key={a} x={a * 100} width={(b - a) * 100} height={24} className={c} />)}
                <rect y={8} width={v * 100} height={8} className="fill-ink" />
                {p !== undefined && <rect x={p * 100 - 0.4} y={4} width={0.8} height={16} className="fill-accent" />}
              </svg>
              <span className="text-xs text-ink-3">
                {dv === null ? t('quality.noPrev') : (
                  <>
                    {t('quality.prev')} <Mono className="text-ink">{f2(p!)}</Mono><br />
                    <Mono className={cn(dv > 0.005 ? 'text-ok' : dv < -0.005 ? 'text-bad' : 'text-ink')}>
                      {dv > 0 ? '+' : dv < 0 ? '−' : '±'}{f2(Math.abs(dv))}
                    </Mono>{' '}
                    {t(dv > 0.005 ? 'quality.better' : dv < -0.005 ? 'quality.worse' : 'quality.same')}
                  </>
                )}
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
              <dd className={cn('mt-1 font-mono text-lg tabular', v > 0 && !rate ? 'text-bad' : 'text-ink')}>
                {rate ? `%${(v * 100).toLocaleString('tr-TR', { maximumFractionDigits: 1 })}` : v}
              </dd>
            </div>
          )
        })}
      </dl>
    </Card>
  )
}

const result = (c: EvalCase) => {
  const n = c.passes.filter(Boolean).length
  return n === c.passes.length ? 'pass' : n === 0 ? 'fail' : 'flaky'
}

function Cases({ cases }: { cases: EvalCase[] }) {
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
        {[['all', t('quality.all'), cases] as const, ...types.map((x) => [x, x, cases.filter((c) => c.type === x)] as const)].map(([k, label, cs]) => (
          <button key={k} type="button" aria-pressed={type === k} onClick={() => setType(k)}
            className="inline-flex h-8 items-baseline gap-2 rounded-md px-2.5 pt-1.5 text-[13px] text-ink-2 hover:bg-raised aria-pressed:bg-accent-soft aria-pressed:text-accent-ink">
            {label}<Mono>{cs.length} · {f2(rate(cs))}</Mono>
          </button>
        ))}
      </div>
      <table className="table">
        <thead>
          <tr>
            <th>ID</th><th>{t('quality.col.case')}</th><th>{t('quality.col.type')}</th><th>{t('quality.col.reps')}</th>
            <th className="text-right">{t('quality.col.passed')}</th><th>{t('quality.col.result')}</th><th>{t('quality.col.failedChecks')}</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((c) => {
            const r = result(c), n = c.passes.filter(Boolean).length
            return (
              <tr key={c.id}>
                <td><Mono>{c.id}</Mono></td>
                <td className="max-w-md">{c.task}</td>
                <td className="text-ink-2">{c.type}</td>
                <td>
                  <span className="inline-flex gap-[3px]" role="img" aria-label={`${n}/${c.passes.length}`}>
                    {c.passes.map((ok, i) => (
                      <span key={i} className={cn('size-2.5 rounded-[2px]', ok ? 'bg-ink' : 'border-[1.5px] border-bad bg-card')} />
                    ))}
                  </span>
                </td>
                <td className="text-right"><Mono>{n}/{c.passes.length}</Mono></td>
                <td className={cn('text-[13px]', r === 'fail' ? 'text-bad' : r === 'flaky' ? 'text-wait' : 'text-ink-3')}>{t(`quality.res.${r}`)}</td>
                <td><Mono>{c.failed.join(', ')}</Mono></td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <p className="border-t border-line px-5 py-2.5 text-xs text-ink-3">
        {t('quality.casesSum', { n: shown.length, pass: count('pass'), flaky: count('flaky'), fail: count('fail') })}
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

// Günlük token (iki çizgi) + maliyet (alttaki sütunlar). Gerçek genişlikte çizilir; üstüne gelince / odakta
// dikey çizgi + o günün token, maliyet ve model kırılımı kutusu.
function Cost({ days }: { days: CostDay[] }) {
  const { t } = useTranslation()
  const [box, measured] = useWidth()
  const s = series(days)
  const sum = s.reduce((a, d) => ({ in: a.in + d.in, out: a.out + d.out, cost: a.cost + d.cost }), { in: 0, out: 0, cost: 0 })
  const W = measured || 720, PL = 44, PR = 56, PT = 12, LH = 120, GAP = 20, BH = 36, H = PT + LH + GAP + BH + 20
  const n = s.length, X = (i: number) => PL + (i * (W - PL - PR)) / (n - 1)
  const top = Math.max(1, ...s.map((d) => d.in)), Y = (v: number) => PT + LH - (v / top) * LH
  const cmax = Math.max(...s.map((d) => d.cost)), by = PT + LH + GAP
  const path = (k: 'in' | 'out') => s.map((d, i) => `${i ? 'L' : 'M'}${X(i).toFixed(1)},${Y(d[k]).toFixed(1)}`).join('')
  const bw = Math.max(3, (W - PL - PR) / (n - 1) - 4)
  const nav = useChartNav({
    count: n, start: () => n - 1,
    at: (fx) => Math.min(n - 1, Math.max(0, Math.round(((fx * W - PL) / (W - PL - PR)) * (n - 1)))),
  })
  const sel = nav.i === null ? null : s[nav.i]
  const models = sel ? days.filter((d) => d.day === sel.day) : []
  const num = (v: number) => v.toLocaleString('tr-TR')
  return (
    <Card title={t('quality.costTitle')} actions={<Mono>{t('quality.costSub')}</Mono>}>
      <dl className="flex flex-wrap gap-x-8 gap-y-2 px-5 pt-4">
        {[[t('quality.inTok'), tok(sum.in)], [t('quality.outTok'), tok(sum.out)], [t('quality.cost'), usd(sum.cost)]].map(([k, v]) => (
          <div key={k}><dt className="text-xs text-ink-3">{k}</dt><dd className="font-mono text-xl tabular">{v}</dd></div>
        ))}
      </dl>
      {sum.in + sum.out === 0 ? <Empty>{t('quality.noCost')}</Empty> : (
        <figure ref={box} className="px-5 pt-2 pb-3">
          <div className="relative">
            <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className={cn('block max-w-full', NAV)} role="img"
              aria-label={t('quality.costLabel')} {...nav.bind}>
              {[0, 0.5, 1].map((f) => (
                <g key={f}>
                  <line x1={PL} x2={W - PR} y1={Y(top * f)} y2={Y(top * f)} className={f ? 'stroke-line' : 'stroke-line-strong'} />
                  <text x={PL - 8} y={Y(top * f) + 4} textAnchor="end" className="fill-ink-3 font-mono text-[11px]">{f ? tok(top * f) : '0'}</text>
                </g>
              ))}
              {nav.i !== null && (
                <line x1={X(nav.i)} x2={X(nav.i)} y1={PT} y2={by + BH} className="stroke-ink-3" strokeWidth={1} strokeDasharray="3 3" />
              )}
              <path d={path('in')} fill="none" className="stroke-ink" strokeWidth={1.75} strokeLinejoin="round" />
              <path d={path('out')} fill="none" className="stroke-ink-3" strokeWidth={1.75} strokeLinejoin="round" />
              <text x={W - PR + 8} y={Y(s[n - 1].in) + 4} className="fill-ink text-[11px]">{t('quality.inTok').split(' ')[0].toLowerCase()}</text>
              <text x={W - PR + 8} y={Y(s[n - 1].out) + 4} className="fill-ink-3 text-[11px]">{t('quality.outTok').split(' ')[0].toLowerCase()}</text>
              {s.map((d, i) => (
                <g key={d.day}>
                  {cmax > 0 && d.cost > 0 && (
                    <rect x={X(i) - bw / 2} y={by + BH - (d.cost / cmax) * BH} width={bw} height={(d.cost / cmax) * BH} rx={1}
                      className={nav.i === i ? 'fill-accent' : 'fill-accent/40'} />
                  )}
                  {(i % 7 === 2 || i === n - 1) && (
                    <text x={X(i)} y={H - 4} textAnchor="middle" className="fill-ink-3 font-mono text-[11px]">{SHORT.format(new Date(`${d.day}T00:00`))}</text>
                  )}
                </g>
              ))}
              {sel && nav.i !== null && (
                <g className="pointer-events-none">
                  <circle cx={X(nav.i)} cy={Y(sel.in)} r={3.5} className="fill-card stroke-ink" strokeWidth={2} />
                  <circle cx={X(nav.i)} cy={Y(sel.out)} r={3.5} className="fill-card stroke-ink-3" strokeWidth={2} />
                </g>
              )}
              <line x1={PL} x2={W - PR} y1={by + BH} y2={by + BH} className="stroke-line-strong" />
              <text x={PL - 8} y={by + BH / 2 + 4} textAnchor="end" className="fill-ink-3 font-mono text-[11px]">$</text>
            </svg>
            {sel && nav.i !== null && (
              <ChartTip x={X(nav.i) / W} y={PT / H} title={LONG_DAY.format(new Date(`${sel.day}T00:00`))}>
                <TipRow swatch="fill-ink" label={t('quality.inTok')} value={num(sel.in)} />
                <TipRow swatch="fill-ink-3" label={t('quality.outTok')} value={num(sel.out)} />
                <TipRow swatch="fill-accent" label={t('quality.cost')} value={usd(sel.cost)} />
                {models.map((m) => (
                  <TipRow key={m.model} label={<Mono>{m.model}</Mono>} value={usd(Number(m.cost_usd))} strong={m === models[0]} />
                ))}
              </ChartTip>
            )}
          </div>
        </figure>
      )}
    </Card>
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
