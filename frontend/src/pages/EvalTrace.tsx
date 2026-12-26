import { useQuery } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router'
import { api } from '../api'
import { PrintButton } from '../components/PrintButton'
import { TraceView } from '../components/TraceView'
import { seconds, tokens, usd } from '../format'
import { RichText } from '../text'
import type { CaseTrace } from '../types'
import { Card, Empty, Loader, Mono, PageHeader, cn, when } from '../ui'

// Eval vakasının izi: rapor dosyasındaki adımlar (DB eval'de geri alınır; tek kayıt rapor).
// Beklentiler güncel vaka dosyasından: vaka sonradan değiştiyse eski koşuya uymayabilir.
export default function EvalTrace() {
  const { t } = useTranslation()
  const { report = '', case: id = '', repeat = '0' } = useParams()
  const q = useQuery({ queryKey: ['eval-trace', report, id, repeat],
    queryFn: () => api.get<CaseTrace>(`/evals/reports/${encodeURIComponent(report)}/cases/${encodeURIComponent(id)}/${repeat}`) })
  return (
    <Loader q={q}>
      {(d) => {
        const failed = d.row.failed ?? []
        const passed = !d.row.error && failed.length === 0
        return (
          <>
            <PageHeader title={d.row.task ?? id}
              back={<Link to={`/traces?tab=eval&report=${encodeURIComponent(report)}`} className="inline-flex items-center gap-1 text-ink-3 hover:text-ink"><ArrowLeft className="size-4" strokeWidth={1.5} />{t('traces.title')}</Link>}
              meta={<><Mono>{id} · {t('traces.repeat')} {Number(repeat) + 1}</Mono><Mono>{d.meta.model}</Mono><Mono>{when(d.meta.created_at)}</Mono>
                <span className={cn(passed ? 'text-ok' : 'text-bad')}>{t(passed ? 'traces.passed' : 'traces.failed')}</span></>}
              actions={<PrintButton />} />
            <dl className="mb-6 grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-4">
              {[[t('run.duration'), seconds(d.row.latency_ms)], [t('run.steps'), String(d.row.steps ?? '—')],
                [t('run.tokens'), tokens(d.row.input_tokens, d.row.output_tokens)], [t('run.cost'), usd(d.row.cost_usd)]].map(([k, v]) => (
                <div key={k} className="bg-card px-5 py-4">
                  <dt className="text-xs text-ink-3">{k}</dt>
                  <dd className="mt-1 text-xl leading-7 font-medium tabular">{v}</dd>
                </div>
              ))}
            </dl>
            <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
              <div className="flex min-w-0 flex-col gap-6">
                {d.answer && <Card title={t('run.answer')}><div className="px-5 py-4 text-sm leading-[22px]"><RichText text={d.answer} /></div></Card>}
                <Card title={t('run.trace')}>
                  {d.trace ? <TraceView steps={d.trace} /> : <Empty>{t('traces.noTrace')}</Empty>}
                </Card>
              </div>
              <aside className="flex flex-col gap-6">
                <Card title={t('evals.failedChecks')}>
                  <div className="px-5 py-4">
                    {failed.length === 0 ? <span className="text-[13px] text-ok">{t('evals.allPassed')}</span>
                      : <ul className="flex flex-col gap-1">{failed.map((f) => <li key={f}><Mono className="text-bad">{f}</Mono></li>)}</ul>}
                  </div>
                </Card>
                <Card title={t('evals.expected')} actions={<Mono>{t('evals.expectedHint')}</Mono>}>
                  <pre className="max-h-96 overflow-auto px-5 py-4 font-mono text-xs leading-5 whitespace-pre-wrap break-words text-ink-2">
                    {d.checks ? JSON.stringify(d.checks, null, 2) : '—'}
                  </pre>
                </Card>
                {d.retrieved.length > 0 && (
                  <Card title={t('sources.title')}>
                    <ul className="divide-y divide-line">{d.retrieved.map((r) => <li key={r} className="px-5 py-2 font-mono text-[13px]">{r}</li>)}</ul>
                  </Card>
                )}
              </aside>
            </div>
          </>
        )
      }}
    </Loader>
  )
}
