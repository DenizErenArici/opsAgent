import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, Search } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { api } from '../api'
import { ChannelLabel } from '../components/Channel'
import { BulkBar, SelectAll, SelectRow, useBulk, useSelection } from '../components/Selection'
import { can, useMe } from '../session'
import type { TicketListItem } from '../types'
import { Badge, Button, Card, ConfirmButton, Empty, Loader, Mono, PageHeader, when } from '../ui'

const PAGE = 50
// Toplu değiştirilebilen alanlar: [istek alanı, başlık, değerlerin çeviri grubu, değerler]
const CHANGES = [
  ['status', 'tickets.status', 'status', ['OPEN', 'IN_PROGRESS', 'WAITING', 'RESOLVED']],
  ['priority', 'tickets.priority', 'priority', ['HIGH', 'MEDIUM', 'LOW']],
  ['category', 'ticket.category', 'category', ['BILLING', 'PAYMENT', 'INTEGRATION', 'ACCOUNT', 'OTHER']],
] as const

export default function Tickets() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  // Filtreler adres çubuğunda: sayfa yenilense ya da bağlantı paylaşılsa da aynı liste.
  const [params, setParams] = useSearchParams()
  const offset = Number(params.get('offset') ?? 0)
  const qs = new URLSearchParams({ limit: String(PAGE) })
  for (const k of ['status', 'priority', 'q', 'offset']) if (params.get(k)) qs.set(k, params.get(k)!)
  const q = useQuery({
    queryKey: ['tickets', qs.toString()],
    queryFn: () => api.get<TicketListItem[]>(`/tickets?${qs}`),
    placeholderData: keepPreviousData,
  })
  const set = (k: string, v: string) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v)
    else next.delete(k)
    if (k !== 'offset') next.delete('offset')
    setParams(next)
  }
  const count = q.data?.length ?? 0
  const edit = can(useMe().data, 'AGENT')
  const qc = useQueryClient()
  // Müşterinin geri çektiği talep değiştirilemez (sunucu da reddeder): seçilemez.
  const sel = useSelection(edit ? (q.data ?? []).filter((r) => r.status !== 'WITHDRAWN').map((r) => r.id) : [])
  const bulk = useBulk(sel, () => qc.invalidateQueries({ queryKey: ['tickets'] }))
  const [change, setChange] = useState('')
  const [field, value] = change.split(':')
  const group = CHANGES.find(([f]) => f === field)
  const filtered = ['status', 'priority', 'q', 'offset'].some((k) => params.get(k))
  return (
    <>
      <PageHeader title={t('tickets.title')} meta={t('tickets.hint')} />
      <form className="mb-4 flex flex-wrap items-center gap-2"
        onSubmit={(e) => { e.preventDefault(); set('q', new FormData(e.currentTarget).get('q') as string) }}>
        <div className="relative min-w-64 flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" strokeWidth={1.5} />
          <input name="q" type="search" aria-label={t('tickets.q')} placeholder={t('tickets.q')} defaultValue={params.get('q') ?? ''} maxLength={200} className="control w-full pl-9" />
        </div>
        <select className="control" aria-label={t('tickets.status')} value={params.get('status') ?? ''} onChange={(e) => set('status', e.target.value)}>
          <option value="">{t('tickets.allStatuses')}</option>
          {['OPEN', 'IN_PROGRESS', 'WAITING', 'RESOLVED', 'WITHDRAWN'].map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
        </select>
        <select className="control" aria-label={t('tickets.priority')} value={params.get('priority') ?? ''} onChange={(e) => set('priority', e.target.value)}>
          <option value="">{t('tickets.allPriorities')}</option>
          {['HIGH', 'MEDIUM', 'LOW'].map((s) => <option key={s} value={s}>{t(`priority.${s}`)}</option>)}
        </select>
        <Button type="submit">{t('common.search')}</Button>
      </form>
      <Card>
        <BulkBar sel={sel} bulk={bulk}>
          <select className="control h-8 py-0 text-[13px]" aria-label={t('bulk.change')} value={change} onChange={(e) => setChange(e.target.value)}>
            <option value="">{t('bulk.change')}</option>
            {CHANGES.map(([f, label, ns, values]) => (
              <optgroup key={f} label={t(label)}>{values.map((v) => <option key={v} value={`${f}:${v}`}>{t(label)}: {t(`${ns}.${v}`)}</option>)}</optgroup>
            ))}
          </select>
          <ConfirmButton size="sm" variant="primary" disabled={!group} title={t('bulk.ticketsTitle', { n: sel.picked.length })} confirmLabel={t('bulk.apply')}
            description={<>{group && t('bulk.ticketsText', { field: t(group[1]), value: t(`${group[2]}.${value}`) })}{value === 'RESOLVED' && ` ${t('bulk.resolvedWarn')}`}</>}
            onConfirm={() => bulk.start((id) => api.patch(`/tickets/${id}`, { [field]: value, seen: { [field]: q.data?.find((r) => r.id === id)?.[field as 'status'] } }))}>{t('bulk.apply')}</ConfirmButton>
        </BulkBar>
        <Loader q={q}>
          {(rows) => rows.length === 0 ? (filtered
            ? <Empty icon={Search} title={t('tickets.noMatch')} action={<Button onClick={() => setParams({})}>{t('tickets.clear')}</Button>}>{t('tickets.noMatchText')}</Empty>
            : <Empty title={t('tickets.empty')}>{t('tickets.emptyText')}</Empty>) : (
            <div className="overflow-x-auto">
              <table className="table">
                <thead>
                  <tr>
                    {edit && <th className="w-10 !pr-0"><SelectAll sel={sel} /></th>}
                    <th className="w-20">#</th><th className="w-full">{t('tickets.subject')}</th><th>{t('tickets.company')}</th>
                    <th className="w-40">{t('tickets.status')}</th><th className="w-28">{t('tickets.priority')}</th><th className="w-40 !text-right">{t('tickets.created')}</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id} className="cursor-pointer" onClick={() => navigate(`/tickets/${r.id}`)}>
                      {edit && <td className="!pr-0" onClick={(e) => e.stopPropagation()}>{r.status !== 'WITHDRAWN' && <SelectRow sel={sel} id={r.id} label={r.subject} />}</td>}
                      <td><Mono>{r.id}</Mono></td>
                      <td className="max-w-0 min-w-36">
                        <Link to={`/tickets/${r.id}`} className="block truncate font-medium text-ink hover:text-accent-ink" onClick={(e) => e.stopPropagation()}>{r.subject}</Link>
                        <ChannelLabel channel={r.channel} />
                      </td>
                      <td className="max-w-44 truncate text-ink-2">{r.company_name}</td>
                      <td><Badge value={r.status} /></td>
                      <td><Badge value={r.priority} group="priority" /></td>
                      <td className="text-right"><Mono className="whitespace-nowrap">{when(r.created_at)}</Mono></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Loader>
        <footer className="flex h-12 items-center justify-between border-t border-line px-4">
          <Mono>{count ? `${offset + 1}–${offset + count}` : '0'}</Mono>
          <div className="flex gap-1">
            <Button variant="ghost" size="sm" aria-label={t('common.prev')} disabled={offset === 0} onClick={() => set('offset', String(Math.max(0, offset - PAGE)))}>
              <ChevronLeft strokeWidth={1.5} />{t('common.prev')}
            </Button>
            <Button variant="ghost" size="sm" aria-label={t('common.next')} disabled={count < PAGE} onClick={() => set('offset', String(offset + PAGE))}>
              {t('common.next')}<ChevronRight strokeWidth={1.5} />
            </Button>
          </div>
        </footer>
      </Card>
    </>
  )
}
