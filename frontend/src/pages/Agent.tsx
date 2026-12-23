import { useMutation, useQuery } from '@tanstack/react-query'
import { GitCompare } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { Run, RunSummary } from '../types'
import { Badge, Button, Card, Empty, ErrorText, Loader, Mono, PageHeader, cn, when } from '../ui'

export default function Agent() {
  const { t } = useTranslation()
  const me = useMe().data
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const mine = params.get('mine') === '1'
  const [picked, setPicked] = useState<string[]>([])
  const runs = useQuery({
    queryKey: ['runs', mine],
    queryFn: () => api.get<RunSummary[]>(`/agent/runs?limit=50${mine ? '&mine=true' : ''}`),
    // Listede çalışan görev varsa birkaç saniyede bir yenilenir (canlı durum).
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === 'RUNNING') ? 3000 : false),
  })
  const start = useMutation({
    mutationFn: (question: string) => api.post<Run>('/agent/runs', { question }),
    onSuccess: (run) => navigate(`/agent/runs/${run.id}`),
  })
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-2)))
  const seg = (on: boolean) => cn('h-8 rounded-md px-3 text-[13px] transition-colors duration-150', on ? 'bg-card text-ink shadow-[0_1px_2px_rgba(0,0,0,0.06)] ring-1 ring-line' : 'text-ink-3 hover:text-ink')
  return (
    <>
      <PageHeader title={t('agent.title')} />
      {can(me, 'AGENT') && (
        <Card className="mb-6">
          <form className="flex flex-col gap-3 p-4" onSubmit={(e) => {
            e.preventDefault()
            const q = (new FormData(e.currentTarget).get('question') as string).trim()
            if (q) start.mutate(q)
          }}>
            <textarea name="question" rows={2} maxLength={2000} aria-label={t('agent.new')} placeholder={t('agent.placeholder')} className="control" />
            <div className="flex items-center justify-between gap-3">
              <p className="text-xs text-ink-3">{t('agent.composerHint')}</p>
              <Button type="submit" variant="primary" disabled={start.isPending}>{t('agent.ask')}</Button>
            </div>
            <ErrorText error={start.error} />
          </form>
        </Card>
      )}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line p-3">
          <div role="group" aria-label={t('agent.filter')} className="inline-flex gap-0.5 rounded-lg bg-raised p-0.5">
            <button type="button" aria-pressed={!mine} className={seg(!mine)} onClick={() => setParams({})}>{t('agent.all')}</button>
            <button type="button" aria-pressed={mine} className={seg(mine)} onClick={() => setParams({ mine: '1' })}>{t('agent.mine')}</button>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-xs text-ink-3">{t('agent.picked', { n: picked.length })}</span>
            <Button size="sm" disabled={picked.length !== 2} title={t('agent.pickTwo')}
              onClick={() => navigate(`/agent/compare?a=${picked[0]}&b=${picked[1]}`)}><GitCompare strokeWidth={1.5} />{t('agent.compare')}</Button>
          </div>
        </div>
        <Loader q={runs}>
          {(rows) => rows.length === 0 ? <Empty /> : (
            <div className="overflow-x-auto">
              <table className="table">
                <thead>
                  <tr>
                    <th className="w-10"><span className="sr-only">{t('agent.pick')}</span></th>
                    <th>{t('agent.question')}</th><th className="w-36">{t('tickets.status')}</th>
                    <th className="w-48">{t('agent.starter')}</th><th>{t('agent.decisions')}</th><th className="w-40">{t('tickets.created')}</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id}>
                      <td><input type="checkbox" className="size-4 accent-accent" aria-label={r.question} checked={picked.includes(r.id)} onChange={() => toggle(r.id)} /></td>
                      <td className="max-w-md"><Link to={`/agent/runs/${r.id}`} className="block truncate hover:text-accent">{r.question}</Link></td>
                      <td><Badge value={r.status} /></td>
                      <td className="max-w-48 truncate text-[13px] text-ink-2">{r.started_by ?? '—'}</td>
                      <td>
                        {r.decisions.length === 0 ? <span className="text-ink-3">—</span> : r.decisions.map((d, i) => (
                          <div key={i} className="flex items-center gap-2"><Badge value={d.status} /><Mono>{d.decided_by ?? ''}</Mono></div>
                        ))}
                      </td>
                      <td><Mono>{when(r.created_at)}</Mono></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Loader>
      </Card>
    </>
  )
}
