import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { DemoNote } from '../components/DemoNote'
import { api } from '../api'
import type { WebhookDelivery, WebhookEndpoint, WebhookEvent } from '../types'
import { Badge, Button, Card, ConfirmButton, Empty, ErrorText, Field, Loader, Mono, PageHeader, when } from '../ui'

const EVENTS: WebhookEvent[] = ['action.executed', 'reply.approved']

// Sadece sahip (sunucu da 403 verir). Sır sadece oluşturma ve yenilemede döner: sayfa yenilenince kaybolur.
export default function Webhooks() {
  return <DemoNote kind="webhook"><WebhooksPage /></DemoNote>
}

function WebhooksPage() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['webhooks'], queryFn: () => api.get<WebhookEndpoint[]>('/webhooks') })
  const [url, setUrl] = useState('')
  const [events, setEvents] = useState<WebhookEvent[]>(EVENTS)
  const [secret, setSecret] = useState<string | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const refresh = () => qc.invalidateQueries({ queryKey: ['webhooks'] })

  const create = useMutation({
    mutationFn: () => api.post<WebhookEndpoint & { secret: string }>('/webhooks', { url, events }),
    onSuccess: (ep) => { setSecret(ep.secret); setUrl(''); setOpen(ep.id); void refresh() },
  })
  const act = useMutation({
    mutationFn: async ({ ep, op }: { ep: WebhookEndpoint; op: 'toggle' | 'test' | 'rotate' | 'delete' }) => {
      if (op === 'toggle') return api.patch(`/webhooks/${ep.id}`, { active: !ep.active })
      if (op === 'test') return api.post(`/webhooks/${ep.id}/test`, {})
      if (op === 'rotate') return setSecret((await api.post<{ secret: string }>(`/webhooks/${ep.id}/rotate`, {})).secret)
      return api.del(`/webhooks/${ep.id}`)
    },
    onSuccess: (_, { ep }) => { void refresh(); void qc.invalidateQueries({ queryKey: ['deliveries', ep.id] }) },
  })
  const submit = (e: FormEvent) => { e.preventDefault(); create.mutate() }
  const toggle = (ev: WebhookEvent) => setEvents((cur) => (cur.includes(ev) ? cur.filter((x) => x !== ev) : [...cur, ev]))

  return (
    <>
      <PageHeader title={t('webhooks.title')} meta={t('webhooks.hint')} />
      <div className="grid gap-6">
        <Card title={t('webhooks.new')}>
          <form onSubmit={submit} className="flex flex-col gap-4 p-5">
            <Field label={t('webhooks.url')}>
              <input type="url" required maxLength={500} placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} className="control font-mono text-[13px]" />
            </Field>
            <fieldset className="flex flex-wrap gap-4">
              <legend className="mb-1.5 text-[13px] text-ink-2">{t('webhooks.events')}</legend>
              {EVENTS.map((ev) => (
                <label key={ev} className="inline-flex items-center gap-2 text-[13px] text-ink">
                  <input type="checkbox" checked={events.includes(ev)} onChange={() => toggle(ev)} />{t(`event.${ev}`)}
                </label>
              ))}
            </fieldset>
            <div><Button type="submit" variant="primary" disabled={create.isPending || events.length === 0}>{t('webhooks.add')}</Button></div>
            <ErrorText error={create.error} />
          </form>
          {secret && (
            <div className="border-t border-line bg-raised px-5 py-4">
              <p className="text-[13px] text-ink">{t('webhooks.secretTitle')}</p>
              <p className="mt-1 text-xs text-ink-3">{t('webhooks.secretOnce')}</p>
              <code className="mt-2 block rounded-lg border border-line bg-card px-3 py-2 font-mono text-[13px] break-all text-ink select-all">{secret}</code>
            </div>
          )}
        </Card>

        <Card title={t('webhooks.endpoints')}>
          <ErrorText error={act.error} />
          <Loader q={list}>{(eps) => eps.length === 0 ? <Empty /> : (
            <ul>
              {eps.map((ep) => (
                <li key={ep.id} className="border-b border-line last:border-b-0">
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3">
                    <Mono className="min-w-0 flex-1 truncate text-ink">{ep.url}</Mono>
                    <span className="text-[13px] text-ink-3">{ep.events.map((e) => t(`event.${e}`)).join(', ')}</span>
                    <span className="inline-flex items-center gap-1.5 text-[13px] text-ink-2">
                      <span aria-hidden className={`size-1.5 rounded-full ${ep.active ? 'bg-ok' : 'bg-ink-3'}`} />
                      {t(ep.active ? 'webhooks.active' : 'webhooks.inactive')}
                    </span>
                    <div className="flex flex-wrap gap-1">
                      <Button size="sm" variant="ghost" onClick={() => setOpen(open === ep.id ? null : ep.id)}>{t('webhooks.show')}</Button>
                      <Button size="sm" variant="ghost" onClick={() => act.mutate({ ep, op: 'test' })}>{t('webhooks.test')}</Button>
                      <Button size="sm" variant="ghost" onClick={() => act.mutate({ ep, op: 'toggle' })}>{t(ep.active ? 'webhooks.disable' : 'webhooks.enable')}</Button>
                      <ConfirmButton size="sm" variant="ghost" title={t('webhooks.rotateTitle')} description={t('webhooks.rotateConfirm')}
                        confirmLabel={t('common.renew')} onConfirm={() => act.mutate({ ep, op: 'rotate' })}>{t('webhooks.rotate')}</ConfirmButton>
                      <ConfirmButton size="sm" variant="danger" tone="danger" title={t('webhooks.deleteTitle')} description={t('webhooks.confirmDelete')}
                        confirmLabel={t('common.delete')} onConfirm={() => act.mutate({ ep, op: 'delete' })}>{t('webhooks.delete')}</ConfirmButton>
                    </div>
                  </div>
                  {(open === ep.id || eps.length === 1) && <Deliveries endpointId={ep.id} />}
                </li>
              ))}
            </ul>
          )}</Loader>
        </Card>
      </div>
    </>
  )
}

function Deliveries({ endpointId }: { endpointId: number }) {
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
  return (
    <div className="border-t border-line bg-raised/50 px-5 py-3">
      <p className="mb-2 text-xs text-ink-3">{t('webhooks.deliveries')}</p>
      <ErrorText error={resend.error} />
      <Loader q={q}>{(rows) => rows.length === 0 ? <Empty /> : (
        <table className="w-full text-[13px]">
          <tbody>
            {rows.map((d) => (
              <tr key={d.id} className="border-b border-line last:border-b-0">
                <td className="py-2 pr-4"><Mono>{when(d.created_at)}</Mono></td>
                <td className="py-2 pr-4 text-ink-2">{t(`event.${d.event}`)}</td>
                <td className="py-2 pr-4"><Badge value={d.status} /></td>
                <td className="py-2 pr-4"><Mono>{t('webhooks.attempts', { n: d.attempts })}</Mono></td>
                <td className="py-2 pr-4 text-ink-3">
                  {d.last_error}
                  {d.next_attempt_at && <span className="ml-2">{t('webhooks.nextAttempt', { at: when(d.next_attempt_at) })}</span>}
                </td>
                <td className="py-2 text-right">
                  {d.status === 'FAILED' && (
                    <Button size="sm" variant="secondary" disabled={resend.isPending} onClick={() => resend.mutate(d.id)}>{t('webhooks.resend')}</Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}</Loader>
    </div>
  )
}
