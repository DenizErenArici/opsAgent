import { useQuery } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api'
import { PrintButton } from '../components/PrintButton'
import type { EvalCompare as Data } from '../types'
import { Card, Empty, Loader, Mono, PageHeader, when } from '../ui'

// İki eval raporu: metrik farkları ve vaka vaka değişim. Vaka "geçti" = tekrarlarının çoğunda geçti
// (eşitlik kaldı sayılır; app/services/eval_reports.py::_passes). Vaka bağlantısı B raporundaki ize gider.
const ORDER = ['task_success', 'source_accuracy', 'tool_accuracy', 'refusal_accuracy', 'p95_ms', 'cost_per_run']
const fmt = (k: string, v: number | null) =>
  v == null ? '—' : k === 'p95_ms' ? `${(v / 1000).toFixed(1).replace('.', ',')} sn` : k === 'cost_per_run' ? `$${v.toFixed(4)}` : `${Math.round(v * 100)}%`

export default function EvalCompare() {
  const { t } = useTranslation()
  const [params] = useSearchParams()
  const a = params.get('a') ?? '', b = params.get('b') ?? ''
  const q = useQuery({ queryKey: ['eval-compare', a, b], enabled: !!a && !!b,
    queryFn: () => api.get<Data>(`/evals/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`) })
  return (
    <>
      <PageHeader title={t('evals.compareTitle')}
        back={<Link to="/quality" className="inline-flex items-center gap-1 text-ink-3 hover:text-ink"><ArrowLeft className="size-4" strokeWidth={1.5} />{t('quality.title')}</Link>}
        actions={<PrintButton />} />
      <Loader q={q}>
        {(d) => {
          const worse = d.cases.filter((c) => c.a === true && c.b === false)
          const better = d.cases.filter((c) => c.a === false && c.b === true)
          const changed = d.cases.filter((c) => c.a === null || c.b === null)
          const list = (title: string, items: Data['cases']) => (
            <Card title={title} actions={<Mono>{items.length}</Mono>}>
              <section aria-label={title}>
                {items.length === 0 ? <Empty>{t('evals.noneChanged')}</Empty> : (
                  <ul className="divide-y divide-line">
                    {items.map((c) => (
                      <li key={c.id} className="flex items-center gap-3 px-5 py-2.5 text-[13px]">
                        {c.b === null ? <Mono className="w-24">{c.id}</Mono> : (
                          <Link to={`/quality/traces/${encodeURIComponent(d.b.name)}/${encodeURIComponent(c.id)}/0`} className="w-24 font-mono hover:text-accent">{c.id}</Link>
                        )}
                        <span className="min-w-0 flex-1 truncate text-ink-2">{c.task}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </Card>
          )
          return (
            <div className="flex flex-col gap-6">
              {d.a.case_set !== d.b.case_set && (
                <p role="note" className="rounded-lg border border-line bg-raised px-4 py-3 text-[13px] text-ink-2">{t('evals.differentCases')}</p>
              )}
              <Card>
                <table className="table">
                  <thead>
                    <tr>
                      <th>{t('evals.metric')}</th>
                      <th className="text-right">A · {when(d.a.created_at)} · {d.a.model}{d.a.label && ` · ${d.a.label}`}</th>
                      <th className="text-right">B · {when(d.b.created_at)} · {d.b.model}{d.b.label && ` · ${d.b.label}`}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ORDER.filter((k) => k in d.metrics).map((k) => (
                      <tr key={k}>
                        <td className="text-[13px]">{t(`quality.metric.${k}`, t(`evals.m.${k}`, k))}</td>
                        <td className="text-right tabular"><Mono>{fmt(k, d.metrics[k][0])}</Mono></td>
                        <td className="text-right tabular"><Mono>{fmt(k, d.metrics[k][1])}</Mono></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {d.a.prompt_sha && d.b.prompt_sha && d.a.prompt_sha !== d.b.prompt_sha && (
                  <p className="border-t border-line px-5 py-3 text-[13px] text-ink-3">{t('evals.promptDiffers', { a: d.a.prompt_sha, b: d.b.prompt_sha })}</p>
                )}
              </Card>
              <div className="grid gap-6 lg:grid-cols-2">
                {list(t('evals.worse'), worse)}
                {list(t('evals.better'), better)}
              </div>
              {changed.length > 0 && list(t('evals.addedRemoved'), changed)}
            </div>
          )
        }}
      </Loader>
    </>
  )
}
