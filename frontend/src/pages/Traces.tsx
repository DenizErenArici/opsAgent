import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api'
import { useMe } from '../session'
import { SignalChips } from '../components/Signals'
import { seconds, tokens, usd } from '../format'
import type { EvalList, EvalReport, RunSummary } from '../types'
import { Badge, Button, Card, Empty, ErrorText, Loader, Mono, PageHeader, Spinner, cn, when } from '../ui'

// İzler: ajanın her görevi (Canlı, bu şirket) ve eval koşularının vakaları (Eval, rapor dosyaları).
// Filtreler URL'de: bağlantı paylaşılınca aynı liste açılır.
const PAGE = 50
const STATUSES = ['DONE', 'FAILED', 'WAITING_APPROVAL', 'RUNNING', 'CANCELLED']
const FAILURES = ['MAX_STEPS', 'PROVIDER_UNAVAILABLE', 'TOOL_ERROR', 'POLICY_VIOLATION', 'EMPTY_ANSWER']

export default function Traces() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const kind = useMe().data?.tenant_kind
  const evals = kind !== undefined && kind !== 'SIGNUP'  // kayıtla gelen şirket eval izlerini görmez (sunucu 403)
  const tab = evals && params.get('tab') === 'eval' ? 'eval' : 'live'
  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }
  return (
    <>
      <PageHeader title={t('traces.title')} meta={t('traces.hint')} />
      {evals && <div role="tablist" aria-label={t('traces.title')} className="no-print mb-4 inline-flex rounded-lg border border-line bg-raised p-0.5">
        {(['live', 'eval'] as const).map((k) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k}
            onClick={() => setParams(k === 'eval' ? { tab: 'eval' } : {})}
            className={cn('rounded-md px-3 py-1.5 text-[13px] transition-colors', tab === k ? 'bg-card text-ink shadow-sm' : 'text-ink-3 hover:text-ink')}>
            {t(`traces.${k}`)}
          </button>
        ))}
      </div>}
      {tab === 'live' ? <Live params={params} set={set} /> : <Eval params={params} set={set} />}
    </>
  )
}

type Props = { params: URLSearchParams; set: (k: string, v: string) => void }

function Live({ params, set }: Props) {
  const { t } = useTranslation()
  const filters = ['status', 'model', 'failure_code', 'flagged'].flatMap((k) => (params.get(k) ? [[k, params.get(k)!]] : []))
  const query = new URLSearchParams([['limit', String(PAGE)], ...filters]).toString()
  const q = useInfiniteQuery({
    queryKey: ['traces', query],
    initialPageParam: '',
    queryFn: ({ pageParam }) => api.get<RunSummary[]>(`/agent/runs?${query}${pageParam ? `&before=${encodeURIComponent(pageParam)}` : ''}`),
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1].created_at : undefined),
  })
  const rows = q.data?.pages.flat() ?? []
  const models = [...new Set([...rows.map((r) => r.model), params.get('model') ?? ''].filter(Boolean))]
  return (
    <Card>
      <div className="no-print flex flex-wrap items-center gap-2 border-b border-line p-3">
        <select className="control" aria-label={t('tickets.status')} value={params.get('status') ?? ''} onChange={(e) => set('status', e.target.value)}>
          <option value="">{t('traces.allStatuses')}</option>
          {STATUSES.map((s) => <option key={s} value={s}>{t(`status.${s}`, s)}</option>)}
        </select>
        <select className="control" aria-label={t('traces.model')} value={params.get('model') ?? ''} onChange={(e) => set('model', e.target.value)}>
          <option value="">{t('traces.allModels')}</option>
          {models.map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
        <select className="control" aria-label={t('traces.failure')} value={params.get('failure_code') ?? ''} onChange={(e) => set('failure_code', e.target.value)}>
          <option value="">{t('traces.allFailures')}</option>
          {FAILURES.map((f) => <option key={f} value={f}>{f}</option>)}
        </select>
        <label className="ml-1 inline-flex items-center gap-2 text-[13px] text-ink-2">
          <input type="checkbox" className="size-4 accent-accent" checked={params.get('flagged') === 'true'}
            onChange={(e) => set('flagged', e.target.checked ? 'true' : '')} />
          {t('traces.flaggedOnly')}
        </label>
      </div>
      <div className="px-5"><ErrorText error={q.error} /></div>
      {q.isPending ? <div className="py-12 text-center"><Spinner label={t('common.loading')} /></div>
        : rows.length === 0 ? <Empty /> : (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>{t('agent.question')}</th><th className="w-36">{t('tickets.status')}</th><th>{t('traces.model')}</th>
                  <th className="text-right">{t('run.duration')}</th><th className="text-right">{t('run.steps')}</th>
                  <th className="text-right">{t('run.tokens')}</th><th className="text-right">{t('run.cost')}</th>
                  <th>{t('signals.title')}</th><th className="w-40">{t('tickets.created')}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td className="max-w-sm"><Link to={`/agent/runs/${r.id}`} className="block truncate hover:text-accent">{r.question}</Link></td>
                    <td><Badge value={r.status} /></td>
                    <td><Mono>{r.model}</Mono></td>
                    <td className="text-right tabular"><Mono>{seconds(r.latency_ms)}</Mono></td>
                    <td className="text-right tabular"><Mono>{r.steps ?? 0}</Mono></td>
                    <td className="text-right tabular"><Mono>{tokens(r.input_tokens, r.output_tokens)}</Mono></td>
                    <td className="text-right tabular"><Mono>{usd(r.cost_usd)}</Mono></td>
                    <td className="max-w-xs"><SignalChips items={r.signals ?? []} empty={false} /></td>
                    <td><Mono>{when(r.created_at)}</Mono></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      {q.hasNextPage && (
        <div className="no-print border-t border-line p-3 text-center">
          <Button variant="ghost" onClick={() => q.fetchNextPage()} disabled={q.isFetchingNextPage}>{t('traces.more')}</Button>
        </div>
      )}
    </Card>
  )
}

function Eval({ params, set }: Props) {
  const { t } = useTranslation()
  const list = useQuery({ queryKey: ['evals', 'agent'], queryFn: () => api.get<EvalList>('/evals/agent') })
  const name = params.get('report') ?? list.data?.reports[0]?.name ?? ''
  const rep = useQuery({ queryKey: ['eval-report', name], enabled: !!name,
    queryFn: () => api.get<EvalReport>(`/evals/reports/${encodeURIComponent(name)}`) })
  return (
    <Card>
      <Loader q={list}>
        {(l) => l.reports.length === 0 ? <Empty>{t('quality.noEval')}</Empty> : (
          <>
            <div className="no-print flex flex-wrap items-center gap-2 border-b border-line p-3">
              <select className="control" aria-label={t('traces.report')} value={name} onChange={(e) => set('report', e.target.value)}>
                {l.reports.map((r) => (
                  <option key={r.name} value={r.name}>{when(r.created_at)} · {r.model}{r.label ? ` · ${r.label}` : ''}</option>
                ))}
              </select>
              {rep.data && !rep.data.meta.has_trace && <Mono>{t('traces.noTrace')}</Mono>}
            </div>
            <Loader q={rep}>
              {(r) => (
                <div className="overflow-x-auto">
                  <table className="table">
                    <thead>
                      <tr>
                        <th className="w-24">{t('traces.case')}</th><th>{t('agent.question')}</th><th className="w-16 text-right">{t('traces.repeat')}</th>
                        <th className="w-24">{t('traces.result')}</th><th>{t('traces.failedChecks')}</th>
                        <th className="text-right">{t('run.duration')}</th><th className="text-right">{t('run.tokens')}</th><th className="text-right">{t('run.cost')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {r.rows.map((row) => {
                        const passed = !row.error && (row.failed ?? []).length === 0
                        return (
                          <tr key={`${row.id}-${row.repeat}`}>
                            <td><Link to={`/quality/traces/${encodeURIComponent(r.meta.name)}/${encodeURIComponent(row.id)}/${row.repeat ?? 0}`} className="font-mono text-[13px] hover:text-accent">{row.id}</Link></td>
                            <td className="max-w-sm truncate text-[13px] text-ink-2">{row.task}</td>
                            <td className="text-right"><Mono>{(row.repeat ?? 0) + 1}</Mono></td>
                            <td><span className={cn('text-[13px]', passed ? 'text-ok' : 'text-bad')}>{t(passed ? 'traces.passed' : 'traces.failed')}</span></td>
                            <td>{(row.failed ?? []).map((f) => <Mono key={f} className="mr-2 text-bad">{f}</Mono>)}</td>
                            <td className="text-right tabular"><Mono>{seconds(row.latency_ms)}</Mono></td>
                            <td className="text-right tabular"><Mono>{tokens(row.input_tokens, row.output_tokens)}</Mono></td>
                            <td className="text-right tabular"><Mono>{usd(row.cost_usd)}</Mono></td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Loader>
          </>
        )}
      </Loader>
    </Card>
  )
}
