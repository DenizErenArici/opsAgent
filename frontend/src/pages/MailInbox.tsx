import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Mail, MailPlus } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api'
import { DemoNote } from '../components/DemoNote'
import { Tour } from '../components/Tour'
import { can, useMe } from '../session'
import type { IncomingMail, Run } from '../types'
import { Badge, Button, Card, Empty, Field, Loader, Mono, PageHeader, Segmented, SidePanel, cn, when } from '../ui'
import { ActionCard } from './RunDetail'

const LIVE = ['RUNNING', 'APPROVED'] // ajan okuyor ya da mail gönderiliyor: liste kendisi yenilenir
const FILTERS = { all: null, waiting: ['PENDING', 'WAITING_APPROVAL'], forwarded: ['EXECUTED'], noRule: ['NO_RULE'] } as const
type Filter = keyof typeof FILTERS

// Her mail bir taleptir; burada sadece "kime gidecek" sorusuna bakılır. Listeyi herkes görür, kararı onaylayan verir.
export default function MailInbox() {
  const { t } = useTranslation()
  const owner = can(useMe().data, 'OWNER')
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const [trying, setTrying] = useState(false)
  const q = useQuery({
    queryKey: ['mails'], queryFn: () => api.get<IncomingMail[]>('/mails'),
    refetchInterval: (query) => (query.state.data?.some((m) => LIVE.includes(m.state)) ? 3000 : false),
  })
  const filter = (params.get('filter') ?? 'all') as Filter
  const pick = (next: { filter?: string; id?: number }) => {
    const p = new URLSearchParams(next.filter ? { filter: next.filter } : params)
    if (next.id) p.set('id', String(next.id))
    setParams(p, { replace: true })
  }
  const matches = (m: IncomingMail, f: Filter) => (FILTERS[f] as readonly string[] | null)?.includes(m.state) ?? true
  return (
    <DemoNote kind="mail">
      <PageHeader title={t('mail.inboxTitle')} meta={t('mail.inboxHint')} actions={<>
        {owner && <Button data-tour="try" onClick={() => setTrying(true)}><MailPlus strokeWidth={1.5} />{t('mail.try')}</Button>}
        <Tour name="inbox" ready={q.isSuccess} />
      </>} />
      <Loader q={q}>{(all) => {
        if (all.length === 0) return (
          <Card tour="list"><Empty icon={Mail} title={t('mail.inboxEmpty')}
            action={owner && <Link to="/mail/rules" className="text-sm font-medium text-accent-ink hover:underline">{t('mail.goRules')}</Link>}>{t('mail.inboxEmptyText')}</Empty></Card>
        )
        const rows = all.filter((m) => matches(m, filter))
        const mail = rows.find((m) => m.ticket_id === Number(params.get('id'))) ?? rows[0]
        return (
          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
            <div className="min-w-0">
              <div className="mb-3">
                <Segmented label={t('mail.filter')} value={filter} onChange={(f) => pick({ filter: f })}
                  options={(Object.keys(FILTERS) as Filter[]).map((f) => ({ value: f, label: t(`mail.filters.${f}`), count: all.filter((m) => matches(m, f)).length }))} />
              </div>
              <Card tour="list" className="overflow-hidden">
                {rows.length === 0 ? <Empty>{t('mail.filterEmpty')}</Empty> : (
                  <ul>
                    {rows.map((m) => (
                      <li key={m.ticket_id} className="border-b border-line last:border-b-0">
                        <button type="button" aria-current={m === mail} onClick={() => pick({ id: m.ticket_id })}
                          className={cn('flex w-full flex-col gap-1.5 px-4 py-3 text-left transition-colors duration-150', m === mail ? 'bg-accent-soft shadow-[inset_3px_0_0_var(--color-accent)]' : 'hover:bg-raised/60')}>
                          <span className="flex w-full items-baseline justify-between gap-3"><Mono className="truncate">{m.sender}</Mono><Mono className="shrink-0">{when(m.created_at)}</Mono></span>
                          <span className="flex w-full items-center justify-between gap-3">
                            <span className="truncate text-sm font-medium text-ink">{m.subject}</span>
                            <Badge chip value={m.state} group="mailState" />
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </div>
            {mail && <Detail key={mail.ticket_id} mail={mail} onDone={() => void qc.invalidateQueries({ queryKey: ['mails'] })} />}
          </div>
        )
      }}</Loader>
      {trying && <TryMail onClose={() => setTrying(false)} onSent={(id) => { setTrying(false); setParams({ id: String(id) }, { replace: true }); void qc.invalidateQueries({ queryKey: ['mails'] }) }} />}
    </DemoNote>
  )
}

function Detail({ mail, onDone }: { mail: IncomingMail; onDone: () => void }) {
  const { t } = useTranslation()
  const run = useQuery({
    // state anahtarda: liste yeni bir durum getirince fiş de yeniden okunur.
    queryKey: ['run', mail.run_id, mail.state], queryFn: () => api.get<Run>(`/agent/runs/${mail.run_id}`), enabled: !!mail.run_id,
  })
  const action = run.data?.pending_actions.findLast((a) => a.tool_name === 'forward_mail')
  const ticket = <Link to={`/tickets/${mail.ticket_id}`} className="font-medium text-accent-ink hover:underline">{t('mail.openTicket')}</Link>
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Card>
        <div className="px-5 py-4">
          <p className="text-xs text-ink-3">{t('ticket.untrustedShort')}</p>
          <h2 className="mt-1 text-base font-semibold break-words">{mail.subject}</h2>
          <p className="mt-0.5 text-[13px] text-ink-3">{mail.sender_name} · <Mono>{mail.sender}</Mono></p>
          <blockquote className="mt-4 max-h-96 overflow-y-auto border-l-2 border-line-strong pl-4 text-sm leading-[22px] break-words whitespace-pre-wrap">{mail.body}</blockquote>
        </div>
      </Card>
      {action ? <ActionCard a={action} runId={run.data!.id} title={t('mail.receipt')} onDone={onDone} /> : (
        <Card>
          <div className="flex flex-col items-start gap-2 px-5 py-4">
            <Badge chip value={mail.state} group="mailState" />
            <p className="text-[13px] leading-5 text-ink-2">{t(`mail.stateText.${mail.state}`, t('mail.stateText.other'))}</p>
            {mail.state === 'NO_RULE' && run.data?.answer && <p className="text-[13px] leading-5 text-ink-3">{t('mail.agentSays')}: {run.data.answer}</p>}
          </div>
        </Card>
      )}
      <p className="flex flex-wrap gap-4 text-[13px]">
        {ticket}
        {mail.run_id && <Link to={`/agent/runs/${mail.run_id}`} className="font-medium text-accent-ink hover:underline">{t('mail.openRun')}</Link>}
      </p>
    </div>
  )
}

// Gerçek gelen posta bağlanana kadar: yazılan mail gelmiş gibi talep açar ve ajanı başlatır. Dışarı mail atmaz.
function TryMail({ onClose, onSent }: { onClose: () => void; onSent: (ticketId: number) => void }) {
  const { t } = useTranslation()
  const send = useMutation({
    mutationFn: (f: FormData) => api.post<{ ticket_id: number }>('/mail-rules/try', Object.fromEntries(f)),
    onSuccess: (d) => onSent(d.ticket_id),
  })
  return (
    <SidePanel title={t('mail.try')} hint={t('mail.tryHint')} submitLabel={t('mail.trySend')} busy={send.isPending} error={send.error}
      onSubmit={(e) => send.mutate(new FormData(e.currentTarget))} onClose={onClose}>
      <Field label={t('mail.sender')}><input name="sender" type="email" required maxLength={200} placeholder="ayse@example.com" className="control font-mono text-[13px]" /></Field>
      <Field label={t('mail.senderName')}><input name="sender_name" maxLength={100} className="control" /></Field>
      <Field label={t('mail.subject')}><input name="subject" maxLength={200} className="control" /></Field>
      <Field label={t('mail.body')}><textarea name="body" required maxLength={20000} rows={8} className="control" /></Field>
    </SidePanel>
  )
}
