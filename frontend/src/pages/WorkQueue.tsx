import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ListChecks } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api'
import { ChannelIcon } from '../components/Channel'
import { can, useMe } from '../session'
import type { WorkBoard, WorkItem } from '../types'
import { Badge, Button, Card, ConfirmButton, Empty, ErrorText, Loader, Mono, PageHeader, Segmented, age } from '../ui'

const FILTERS = ['all', 'mine', 'free'] as const
type Filter = (typeof FILTERS)[number]
const KEEP: Record<Filter, (i: WorkItem) => boolean> = { all: () => true, mine: (i) => !!i.claim?.mine, free: (i) => !i.claim }

/** Aşama 7: karar ya da ilgi bekleyen işler. Sıra sunucudan gelir (acil önce, sonra en çok bekleyen). */
export default function WorkQueue() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const staff = can(useMe().data, 'AGENT')
  const [params, setParams] = useSearchParams()
  const filter = FILTERS.find((f) => f === params.get('show')) ?? 'all'
  const q = useQuery({ queryKey: ['work'], queryFn: () => api.get<WorkBoard>('/queue'), refetchInterval: 15_000 })
  // Başkası araya girdiyse hata yazılır, liste yine yenilenir: kimin aldığı görünür.
  const act = useMutation({ mutationFn: (call: () => Promise<unknown>) => call(), onSettled: () => qc.invalidateQueries({ queryKey: ['work'] }) })

  const controls = (i: WorkItem) => {
    const url = `/queue/${i.kind}/${i.id}/claim`
    return (
      <div className="flex flex-wrap items-center justify-end gap-2">
        {!i.claim ? <Button size="sm" disabled={act.isPending} onClick={() => act.mutate(() => api.put(url, {}))}>{t('work.claim')}</Button>
          : i.claim.mine ? <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => act.mutate(() => api.del(url))}>{t('work.release')}</Button>
            : <ConfirmButton size="sm" variant="ghost" disabled={act.isPending} title={t('work.takeTitle')} description={t('work.takeText', { who: i.claim.by })} confirmLabel={t('work.take')}
                onConfirm={() => act.mutate(() => api.put(url, { take_over: true }))}>{t('work.take')}</ConfirmButton>}
        {i.kind === 'run' && (
          <ConfirmButton size="sm" variant="ghost" disabled={act.isPending} title={t('work.closeTitle')} description={t('work.closeText')} confirmLabel={t('work.close')}
            onConfirm={() => act.mutate(() => api.post(`/queue/run/${i.id}/close`, {}))}>{t('work.close')}</ConfirmButton>
        )}
      </div>
    )
  }

  return (
    <>
      <PageHeader title={t('work.title')} meta={t('work.hint')} />
      <div className="mb-4">
        <Segmented label={t('work.filter')} value={filter} onChange={(v) => setParams(v === 'all' ? {} : { show: v })}
          options={FILTERS.map((v) => ({ value: v, label: `${t(`work.${v}`)}${q.data ? ` (${q.data.items.filter(KEEP[v]).length})` : ''}` }))} />
      </div>
      <ErrorText error={act.error} />
      <Card>
        <Loader q={q}>{({ items, more }) => {
          const rows = items.filter(KEEP[filter])
          return rows.length === 0 ? <Empty icon={ListChecks} title={t('work.empty')}>{t(filter === 'all' ? 'work.emptyText' : 'work.emptyFilter')}</Empty> : (
            <div className="overflow-x-auto">
              <table className="table">
                <thead><tr><th className="w-full">{t('work.item')}</th><th>{t('tickets.priority')}</th><th>{t('work.waiting')}</th><th>{t('work.owner')}</th>{staff && <th><span className="sr-only">{t('work.actions')}</span></th>}</tr></thead>
                <tbody>
                  {rows.map((i) => (
                    <tr key={`${i.kind}-${i.id}`}>
                      <td className="max-w-0 min-w-60">
                        <Link to={i.kind === 'draft' ? `/tickets/${i.ticket_id}` : `/agent/runs/${i.run_id}`} className="flex min-w-0 items-center gap-1.5 font-medium text-ink hover:text-accent-ink">
                          <ChannelIcon channel={i.channel} /><span className="truncate">{i.title}</span>
                        </Link>
                        <span className="mt-0.5 block truncate text-xs text-ink-3">{t(`work.kind.${i.kind}`)}{i.ticket_id && i.kind !== 'action' ? ` · #${i.ticket_id}` : ''}{i.detail && ` · ${i.detail}`}</span>
                      </td>
                      <td>{i.priority ? <Badge value={i.priority} group="priority" /> : <span className="text-ink-3">—</span>}</td>
                      <td><Mono className="whitespace-nowrap">{age(i.created_at)}</Mono></td>
                      <td className="max-w-44 truncate text-[13px] text-ink-2">{i.claim ? (i.claim.mine ? t('work.you') : i.claim.by) : <span className="text-ink-3">—</span>}</td>
                      {staff && <td className="whitespace-nowrap">{controls(i)}</td>}
                    </tr>
                  ))}
                </tbody>
              </table>
              {more && <p className="border-t border-line px-5 py-3 text-[13px] text-ink-3">{t('work.more', { n: items.length })}</p>}
            </div>
          )
        }}</Loader>
      </Card>
    </>
  )
}
