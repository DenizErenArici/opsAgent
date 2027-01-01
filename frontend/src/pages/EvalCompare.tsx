import { useQuery } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api'
import { PrintButton } from '../components/PrintButton'
import type { EvalCompare as Data, EvalList, ReportMeta } from '../types'
import { Badge, Card, Empty, Loader, Mono, PageHeader, cn, when } from '../ui'

// İki eval raporu: metrik farkları ve vaka vaka değişim. Vaka "geçti" = tekrarlarının çoğunda geçti
// (eşitlik kaldı sayılır; app/services/eval_reports.py::_passes). Vaka bağlantısı B raporundaki ize gider.
const LOWER_BETTER = ['p95_ms', 'cost_per_run']
const ORDER = ['task_success', 'tool_accuracy', 'source_accuracy', 'refusal_accuracy', ...LOWER_BETTER]
const fmt = (k: string, v: number | null) =>
  v == null ? '—' : k === 'p95_ms' ? `${(v / 1000).toFixed(1).replace('.', ',')} sn` : k === 'cost_per_run' ? `$${v.toFixed(4)}` : `${Math.round(v * 100)}%`

export default function EvalCompare() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const list = useQuery({ queryKey: ['evals', 'agent'], queryFn: () => api.get<EvalList>('/evals/agent') })
  const reports = list.data?.reports ?? []
  // Adreste rapor yoksa son iki rapor: A eski, B yeni.
  const pick = { a: params.get('a') ?? reports[1]?.name ?? reports[0]?.name ?? '', b: params.get('b') ?? reports[0]?.name ?? '' }
  const q = useQuery({ queryKey: ['eval-compare', pick.a, pick.b], enabled: !!pick.a && !!pick.b,
    queryFn: () => api.get<Data>(`/evals/compare?a=${encodeURIComponent(pick.a)}&b=${encodeURIComponent(pick.b)}`) })
  const label = (r: ReportMeta) => `${when(r.created_at)} · ${r.model}${r.label ? ` · ${r.label}` : ''}`
  return (
    <>
      <PageHeader title={t('evals.compareTitle')} meta={t('evals.compareHint')}
        back={<Link to="/quality" className="inline-flex items-center gap-1 text-ink-3 hover:text-ink"><ArrowLeft className="size-4" strokeWidth={1.5} />{t('quality.title')}</Link>}
        actions={<PrintButton />} />
      {reports.length > 0 && (
        <div className="mb-6 grid gap-4 md:grid-cols-2">
          {(['a', 'b'] as const).map((k) => (
            <Card key={k}>
              <label className="flex flex-col gap-2 p-5 text-[13px] font-medium text-ink">{t(`evals.report.${k}`)}
                <select className="control w-full font-mono text-[13px] font-normal" value={pick[k]} onChange={(e) => setParams({ ...pick, [k]: e.target.value }, { replace: true })}>
                  {reports.map((r) => <option key={r.name} value={r.name}>{label(r)}</option>)}
                </select>
              </label>
            </Card>
          ))}
        </div>
      )}
      {list.data && reports.length === 0 && !pick.a ? <Card><Empty>{t('evals.noReport')}</Empty></Card> : (
        <Loader q={q}>{(d) => <Result d={d} />}</Loader>
      )}
    </>
  )
}

function Result({ d }: { d: Data }) {
  const { t } = useTranslation()
  const worse = d.cases.filter((c) => c.a === true && c.b === false)
  const better = d.cases.filter((c) => c.a === false && c.b === true)
  const changed = d.cases.filter((c) => c.a === null || c.b === null)
  return (
    <div className="flex flex-col gap-6">
      {d.a.case_set !== d.b.case_set && (
        <p role="note" className="rounded-lg border border-wait/40 bg-wait-soft px-4 py-3 text-[13px] text-ink">{t('evals.differentCases')}</p>
      )}
      <dl className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {ORDER.filter((k) => k in d.metrics).map((k) => {
          const [a, b] = d.metrics[k]
          const diff = a == null || b == null ? null : b - a
          const small = LOWER_BETTER.includes(k)
          // Yüzde metriğinde yarım puandan küçük fark yuvarlanınca 0 görünür: renk de verilmez.
          const same = diff === null || Math.abs(diff) < (small ? 1e-9 : 0.005)
          const sign = diff === null || same ? '' : diff > 0 ? '+' : '−'
          return (
            <Card key={k}>
              <div className="p-5">
                <dt className="text-sm font-medium text-ink">{t(`quality.metric.${k}`, t(`evals.m.${k}`, k))}</dt>
                <dd className="mt-3 flex items-baseline justify-between gap-3">
                  <span className={cn('text-[28px] leading-none font-semibold tracking-[-0.02em] tabular', same ? 'text-ink-3' : diff! > 0 !== small ? 'text-ok' : 'text-bad')}>
                    {diff === null ? '—' : small ? `${sign}${fmt(k, Math.abs(diff))}` : `${sign}${Math.round(Math.abs(diff) * 100)} ${t('evals.pts')}`}
                  </span>
                  <Mono className="whitespace-nowrap">{fmt(k, a)} → {fmt(k, b)}</Mono>
                </dd>
              </div>
            </Card>
          )
        })}
      </dl>
      {d.a.prompt_sha && d.b.prompt_sha && d.a.prompt_sha !== d.b.prompt_sha && (
        <p className="text-[13px] text-ink-3">{t('evals.promptDiffers', { a: d.a.prompt_sha, b: d.b.prompt_sha })}</p>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <Cases title={t('evals.worse')} d={d} items={worse} />
        <Cases title={t('evals.better')} d={d} items={better} />
      </div>
      {changed.length > 0 && <Cases title={t('evals.addedRemoved')} d={d} items={changed} />}
    </div>
  )
}

function Cases({ title, d, items }: { title: string; d: Data; items: Data['cases'] }) {
  const { t } = useTranslation()
  const mark = (v: boolean | null) => (v === null ? <Mono>—</Mono> : <Badge value={v ? 'PASS' : 'FAIL'} group="traces" />)
  return (
    <Card title={title} actions={<Mono>{t('evals.caseCount', { n: items.length })}</Mono>}>
      <section aria-label={title}>
        {items.length === 0 ? <p className="px-5 py-6 text-[13px] text-ink-3">{t('evals.noneChanged')}</p> : (
          <ul className="divide-y divide-line">
            {items.map((c) => (
              <li key={c.id} className="flex items-center justify-between gap-4 px-5 py-3">
                <span className="min-w-0">
                  <span className="block truncate text-sm text-ink">{c.task}</span>
                  {c.b === null ? <Mono>{c.id}</Mono> : (
                    <Link to={`/quality/traces/${encodeURIComponent(d.b.name)}/${encodeURIComponent(c.id)}/0`} className="font-mono text-xs text-accent-ink hover:underline">{c.id}</Link>
                  )}
                </span>
                <span className="flex shrink-0 items-center gap-2 text-ink-3">{mark(c.a)} → {mark(c.b)}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </Card>
  )
}
