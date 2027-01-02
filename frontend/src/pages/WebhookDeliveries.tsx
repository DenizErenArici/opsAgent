import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Send } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api'
import { DemoNote } from '../components/DemoNote'
import { BulkBar, SelectAll, SelectRow, useBulk, useSelection } from '../components/Selection'
import type { WebhookDelivery, WebhookEndpoint } from '../types'
import { Badge, Button, Card, ConfirmButton, Empty, ErrorText, Loader, Mono, PageHeader, Segmented, cn, when } from '../ui'

const MAX_ATTEMPTS = 6 // app/services/webhooks.py: 1 dk, 5 dk, 30 dk, 2 sa, 6 sa arayla
const FILTERS = ['all', 'PENDING', 'FAILED'] as const

// Her gönderimin sonucu. Liste adres başına (API öyle); adres ve süzgeç URL'de.
export default function WebhookDeliveries() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const eps = useQuery({ queryKey: ['webhooks'], queryFn: () => api.get<WebhookEndpoint[]>('/webhooks') })
  const filter = FILTERS.find((f) => f === params.get('status')) ?? 'all'
  const set = (k: string, v: string) => { const p = new URLSearchParams(params); p.set(k, v); setParams(p, { replace: true }) }
  return (
    <DemoNote kind="webhook">
      <PageHeader title={t('webhooks.deliveries')} meta={t('webhooks.deliveriesHint')} />
      <Loader q={eps}>{(list) => {
        if (list.length === 0) return <Card><Empty icon={Send} title={t('webhooks.empty')} action={<Link to="/settings/webhooks" className="text-sm font-medium text-accent-ink hover:underline">{t('webhooks.goEndpoints')}</Link>}>{t('webhooks.emptyText')}</Empty></Card>
        const ep = list.find((e) => e.id === Number(params.get('endpoint'))) ?? list[0]
        return (
          <>
            <div className="mb-4 flex flex-wrap items-center gap-3">
              <select className="control max-w-full min-w-0 font-mono text-[13px]" aria-label={t('webhooks.url')} value={ep.id} onChange={(e) => set('endpoint', e.target.value)}>
                {list.map((e) => <option key={e.id} value={e.id}>{e.url}</option>)}
              </select>
              <Segmented label={t('tickets.status')} value={filter} onChange={(v) => set('status', v)}
                options={FILTERS.map((f) => ({ value: f, label: f === 'all' ? t('common.all') : t(`status.${f}`) }))} />
            </div>
            <Rows key={ep.id} endpointId={ep.id} filter={filter} />
          </>
        )
      }}</Loader>
    </DemoNote>
  )
}

function Rows({ endpointId, filter }: { endpointId: number; filter: (typeof FILTERS)[number] }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({
    queryKey: ['deliveries', endpointId],
    queryFn: () => api.get<WebhookDelivery[]>(`/webhooks/${endpointId}/deliveries?limit=50`),
    // Bekleyen teslimat varsa worker'ın sonucunu görmek için yeniden sor.
    refetchInterval: (query) => (query.state.data?.some((d) => d.status === 'PENDING') ? 3000 : false),
  })
  const resend = useMutation({
    mutationFn: (id: string) => api.post(`/webhooks/deliveries/${id}/resend`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['deliveries', endpointId] }),
  })
  const sel = useSelection((q.data ?? []).filter((d) => d.status === 'FAILED' && filter !== 'PENDING').map((d) => d.id))
  const bulk = useBulk(sel, () => qc.invalidateQueries({ queryKey: ['deliveries', endpointId] }))
  return (
    <Card>
      <div className="px-5 empty:hidden"><ErrorText error={resend.error} /></div>
      <BulkBar sel={sel} bulk={bulk}>
        <ConfirmButton size="sm" variant="primary" title={t('bulk.resendTitle', { n: sel.picked.length })} description={t('bulk.resendText')} confirmLabel={t('webhooks.resend')}
          onConfirm={() => bulk.start((id) => api.post(`/webhooks/deliveries/${id}/resend`, {}))}>{t('webhooks.resend')}</ConfirmButton>
      </BulkBar>
      <Loader q={q}>{(all) => {
        const rows = all.filter((d) => filter === 'all' || d.status === filter)
        if (rows.length === 0) return <Empty icon={Send} title={t('webhooks.noDeliveries')}>{t('webhooks.noDeliveriesText')}</Empty>
        return (
          <div className="overflow-x-auto">
            <table className="table">
              <thead><tr><th className="w-10 !pr-0"><SelectAll sel={sel} /></th><th>{t('webhooks.event')}</th><th>{t('tickets.status')}</th><th>{t('webhooks.attempt')}</th><th>{t('webhooks.detail')}</th><th>{t('webhooks.time')}</th><th><span className="sr-only">{t('webhooks.resend')}</span></th></tr></thead>
              <tbody>
                {rows.map((d) => (
                  <tr key={d.id}>
                    <td className="!pr-0">{d.status === 'FAILED' && <SelectRow sel={sel} id={d.id} label={`${t(`event.${d.event}`)} ${when(d.created_at)}`} />}</td>
                    <td><span className="block whitespace-nowrap text-ink">{t(`event.${d.event}`)}</span><Mono>{d.event}</Mono></td>
                    <td><Badge chip value={d.status} /></td>
                    <td><Attempts d={d} /></td>
                    <td className="max-w-72 text-[13px] break-words text-ink-2">
                      {d.last_error ?? (d.last_status_code ? `HTTP ${d.last_status_code}` : '—')}
                      {d.next_attempt_at && <span className="block text-xs text-ink-3">{t('webhooks.nextAttempt', { at: when(d.next_attempt_at) })}</span>}
                    </td>
                    <td><Mono className="whitespace-nowrap">{when(d.created_at)}</Mono></td>
                    <td className="text-right">{d.status === 'FAILED' && <Button size="sm" disabled={resend.isPending} onClick={() => resend.mutate(d.id)}>{t('webhooks.resend')}</Button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      }}</Loader>
    </Card>
  )
}

/** Altı deneme hakkı: dolu nokta yapılan deneme, sonuncusunun rengi sonucu söyler. */
function Attempts({ d }: { d: WebhookDelivery }) {
  const { t } = useTranslation()
  return (
    <span className="inline-flex items-center gap-1" role="img" aria-label={t('webhooks.attempts', { n: d.attempts })}>
      {Array.from({ length: MAX_ATTEMPTS }, (_, i) => (
        <span key={i} className={cn('size-2 rounded-full', i >= d.attempts ? 'border border-line-strong' : d.status === 'DELIVERED' && i === d.attempts - 1 ? 'bg-ok' : 'bg-bad/70')} />
      ))}
    </span>
  )
}
