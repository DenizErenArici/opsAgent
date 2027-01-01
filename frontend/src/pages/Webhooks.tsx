import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { KeyRound, Plus, Trash2, Webhook } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { DemoNote } from '../components/DemoNote'
import { api } from '../api'
import { Tour } from '../components/Tour'
import type { WebhookEndpoint, WebhookEvent } from '../types'
import { Button, Card, Empty, ErrorText, Field, Flow, Loader, Mono, MoreMenu, NextStep, PageHeader, SecretBox, SidePanel, Switch, Tag } from '../ui'

const EVENTS: WebhookEvent[] = ['action.executed', 'reply.approved']

// Sadece sahip (sunucu da 403 verir). Sır sadece oluşturma ve yenilemede döner: sayfa yenilenince kaybolur.
export default function Webhooks() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['webhooks'], queryFn: () => api.get<WebhookEndpoint[]>('/webhooks') })
  const [adding, setAdding] = useState(false)
  const [secret, setSecret] = useState<string | null>(null)
  const refresh = () => qc.invalidateQueries({ queryKey: ['webhooks'] })
  const act = useMutation({
    mutationFn: async ({ ep, op }: { ep: WebhookEndpoint; op: 'toggle' | 'test' | 'rotate' | 'delete' }) => {
      if (op === 'toggle') return api.patch(`/webhooks/${ep.id}`, { active: !ep.active })
      if (op === 'test') return api.post(`/webhooks/${ep.id}/test`, {})
      if (op === 'rotate') return setSecret((await api.post<{ secret: string }>(`/webhooks/${ep.id}/rotate`, {})).secret)
      return api.del(`/webhooks/${ep.id}`)
    },
    onSuccess: (_, { ep }) => { void refresh(); void qc.invalidateQueries({ queryKey: ['deliveries', ep.id] }) },
  })
  const deliveries = (ep: WebhookEndpoint) => `/settings/webhooks/deliveries?endpoint=${ep.id}`

  return (
    <DemoNote kind="webhook">
      <PageHeader title={t('webhooks.title')} meta={t('webhooks.hint')} actions={<>
        <Button data-tour="new" variant="primary" onClick={() => setAdding(true)}><Plus strokeWidth={1.5} />{t('webhooks.new')}</Button>
        <Tour name="webhooks" ready={list.isSuccess} />
      </>} />
      <Flow steps={(['event', 'sign', 'receive'] as const).map((k) => ({ title: t(`webhooks.flow.${k}`), text: t(`webhooks.flow.${k}Text`) }))} />
      {secret && <SecretBox className="mb-6" title={t('webhooks.secretTitle')} hint={t('webhooks.secretOnce')} value={secret} />}
      {act.isSuccess && act.variables.op === 'test' && <NextStep className="mb-6" to={deliveries(act.variables.ep)} label={t('webhooks.show')}>{t('webhooks.testSent')}</NextStep>}
      <Card tour="list">
        <div className="px-5 empty:hidden"><ErrorText error={act.error} /></div>
        <Loader q={list}>{(eps) => eps.length === 0 ? <Empty icon={Webhook} title={t('webhooks.empty')}>{t('webhooks.emptyText')}</Empty> : (
          <ul>
            {eps.map((ep) => (
              <li key={ep.id} className="flex flex-wrap items-center gap-x-4 gap-y-3 border-b border-line px-5 py-4 last:border-b-0">
                <div className="min-w-0 flex-1 basis-72">
                  <Mono className="block truncate text-[13px] text-ink">{ep.url}</Mono>
                  <div className="mt-2 flex flex-wrap gap-1.5">{ep.events.map((e) => <Tag key={e}>{t(`event.${e}`)}</Tag>)}</div>
                </div>
                <Switch label={t(ep.active ? 'webhooks.active' : 'webhooks.inactive')} checked={ep.active} disabled={act.isPending} onChange={() => act.mutate({ ep, op: 'toggle' })} />
                <div className="flex items-center gap-1">
                  <Button size="sm" disabled={act.isPending} onClick={() => act.mutate({ ep, op: 'test' })}>{t('webhooks.test')}</Button>
                  <Link to={deliveries(ep)} className="inline-flex h-8 items-center rounded-lg px-3 text-[13px] font-medium text-accent-ink hover:bg-raised">{t('webhooks.show')}</Link>
                  <MoreMenu size="sm" label={t('common.more')} items={[
                    { label: t('webhooks.rotate'), icon: KeyRound, confirm: { title: t('webhooks.rotateTitle'), description: t('webhooks.rotateConfirm'), confirmLabel: t('common.renew'), onConfirm: () => act.mutate({ ep, op: 'rotate' }) } },
                    { label: t('webhooks.delete'), icon: Trash2, confirm: { title: t('webhooks.deleteTitle'), description: t('webhooks.confirmDelete'), confirmLabel: t('common.delete'), tone: 'danger', onConfirm: () => act.mutate({ ep, op: 'delete' }) } },
                  ]} />
                </div>
              </li>
            ))}
          </ul>
        )}</Loader>
      </Card>
      {adding && <AddPanel onClose={() => setAdding(false)} onAdded={(s) => { setSecret(s); setAdding(false); void refresh() }} />}
    </DemoNote>
  )
}

function AddPanel({ onClose, onAdded }: { onClose: () => void; onAdded: (secret: string) => void }) {
  const { t } = useTranslation()
  const [events, setEvents] = useState<WebhookEvent[]>(EVENTS)
  const create = useMutation({
    mutationFn: (url: string) => api.post<WebhookEndpoint & { secret: string }>('/webhooks', { url, events }),
    onSuccess: (ep) => onAdded(ep.secret),
  })
  return (
    <SidePanel title={t('webhooks.new')} hint={t('webhooks.newHint')} submitLabel={t('webhooks.add')} busy={create.isPending || events.length === 0} error={create.error}
      onSubmit={(e) => create.mutate(new FormData(e.currentTarget).get('url') as string)} onClose={onClose}>
      <Field label={t('webhooks.url')}>
        <input name="url" type="url" required maxLength={500} placeholder="https://" className="control font-mono text-[13px]" />
      </Field>
      <fieldset className="flex flex-col gap-3">
        <legend className="mb-2 text-[13px] font-medium text-ink">{t('webhooks.events')}</legend>
        {EVENTS.map((ev) => (
          <label key={ev} className="flex items-start gap-2.5 text-[13px] text-ink">
            <input type="checkbox" className="mt-0.5" checked={events.includes(ev)}
              onChange={() => setEvents((cur) => (cur.includes(ev) ? cur.filter((x) => x !== ev) : [...cur, ev]))} />
            <span>{t(`event.${ev}`)}<Mono className="block">{ev}</Mono></span>
          </label>
        ))}
      </fieldset>
    </SidePanel>
  )
}
