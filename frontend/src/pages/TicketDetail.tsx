import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Bot, ChevronRight, PenLine, ShieldAlert } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { AuditEvent, Message, Review, Run, TicketDetail as Detail } from '../types'
import { Badge, Button, Card, ConfirmButton, ErrorText, Field, Loader, Mono, PageHeader, cn, when } from '../ui'
import { RichText } from '../text'
import { wordDiff } from '../diff'

export default function TicketDetail() {
  const { t } = useTranslation()
  const id = Number(useParams().id)
  const me = useMe().data
  const qc = useQueryClient()
  const navigate = useNavigate()
  const q = useQuery({ queryKey: ['ticket', id], queryFn: () => api.get<Detail>(`/tickets/${id}`) })
  const refresh = () => qc.invalidateQueries({ queryKey: ['ticket', id] })
  const update = useMutation({ mutationFn: (body: object) => api.patch(`/tickets/${id}`, body), onSuccess: refresh })
  const note = useMutation({ mutationFn: (body: string) => api.post(`/tickets/${id}/messages`, { kind: 'INTERNAL_NOTE', body }), onSuccess: refresh })
  const ask = useMutation({
    mutationFn: () => api.post<Run>('/agent/runs', { question: t('ticket.askPrompt', { id }), ticket_id: Number(id) }),
    onSuccess: (run) => navigate(`/agent/runs/${run.id}`),
  })
  return (
    <Loader q={q}>
      {(tk) => {
        const drafts = tk.messages.filter((m) => m.kind === 'DRAFT')
        return (
        <>
          <PageHeader
            back={<Link to="/tickets" className="inline-flex items-center gap-1 text-ink-3 hover:text-ink"><ArrowLeft className="size-4" strokeWidth={1.5} />{t('tickets.title')}</Link>}
            title={<><Mono className="mr-2 text-2xl text-ink-3">#{tk.id}</Mono>{tk.subject}</>}
            meta={<><Badge value={tk.status} /><Badge value={tk.priority} group="priority" /><span>{t(`category.${tk.category}`, tk.category)}</span><Mono>{when(tk.created_at)}</Mono></>}
          />
          {/* Onay bekleyen taslak sağ kolonun başına çıkar: yazışma solda, karar verilecek metin sağda. */}
          <div className={cn('grid items-start gap-6', drafts.length ? 'lg:grid-cols-[minmax(0,1fr)_minmax(0,460px)]' : 'lg:grid-cols-[minmax(0,1fr)_320px]')}>
            <div className="flex flex-col gap-4">
              {tk.messages.filter((m) => m.kind !== 'DRAFT').map((m) => <MessageItem key={m.id} ticketId={tk.id} m={m} onChange={refresh} />)}
              {can(me, 'AGENT') && (
                <Card>
                  <form className="flex flex-col gap-3 p-5" onSubmit={(e) => {
                    e.preventDefault()
                    const form = e.currentTarget
                    const body = (new FormData(form).get('body') as string).trim()
                    if (body) note.mutate(body, { onSuccess: () => form.reset() })
                  }}>
                    <Field label={t('ticket.note')} hint={t('ticket.noteHint')}>
                      <textarea name="body" rows={3} maxLength={4000} className="control" />
                    </Field>
                    <div><Button type="submit" disabled={note.isPending}>{t('ticket.addNote')}</Button></div>
                    <ErrorText error={note.error} />
                  </form>
                </Card>
              )}
            </div>
            <aside className={cn('flex flex-col gap-4', !drafts.length && 'lg:sticky lg:top-8')}>
              {drafts.map((m) => <MessageItem key={m.id} ticketId={tk.id} m={m} onChange={refresh} />)}
              {can(me, 'AGENT') && tk.status !== 'WITHDRAWN' && (
                <Card>
                  <div className="flex flex-col gap-3 p-5">
                    <div className="flex items-center gap-2 text-sm"><Bot className="size-4 text-ink-3" strokeWidth={1.5} />{t('ticket.agentTitle')}</div>
                    <p className="text-[13px] text-ink-3">{t('ticket.agentHint')}</p>
                    <Button variant="primary" onClick={() => ask.mutate()} disabled={ask.isPending}>{t('ticket.askAgent')}</Button>
                    <ErrorText error={ask.error} />
                  </div>
                </Card>
              )}
              <Card title={t('ticket.statusTitle')}>
                <form className="flex flex-col gap-3 p-5" onSubmit={(e) => {
                  e.preventDefault()
                  const f = new FormData(e.currentTarget)
                  update.mutate({ status: f.get('status'), priority: f.get('priority'), category: f.get('category') })
                }}>
                  <fieldset disabled={!can(me, 'AGENT')} className="flex flex-col gap-3">
                    <Field label={t('tickets.status')}>
                      <select name="status" defaultValue={tk.status} className="control">
                        {(tk.status === 'WITHDRAWN' ? ['WITHDRAWN'] : ['OPEN', 'IN_PROGRESS', 'WAITING', 'RESOLVED']).map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
                      </select>
                    </Field>
                    <Field label={t('tickets.priority')}>
                      <select name="priority" defaultValue={tk.priority} className="control">
                        {['HIGH', 'MEDIUM', 'LOW'].map((s) => <option key={s} value={s}>{t(`priority.${s}`)}</option>)}
                      </select>
                    </Field>
                    <Field label={t('ticket.category')}>
                      <select name="category" defaultValue={tk.category} className="control">
                        {['BILLING', 'PAYMENT', 'INTEGRATION', 'ACCOUNT', 'OTHER'].map((s) => <option key={s} value={s}>{t(`category.${s}`)}</option>)}
                      </select>
                    </Field>
                    {can(me, 'AGENT') && <div><Button type="submit" disabled={update.isPending}>{t('ticket.update')}</Button></div>}
                  </fieldset>
                  <ErrorText error={update.error} />
                </form>
              </Card>
              <Card title={t('ticket.customer')}>
                <dl className="grid grid-cols-[96px_1fr] gap-x-3 gap-y-2 p-5 text-[13px]">
                  <dt className="text-ink-3">{t('ticket.company')}</dt><dd>{tk.customer.company_name}</dd>
                  <dt className="text-ink-3">{t('ticket.contact')}</dt><dd>{tk.customer.contact_name}</dd>
                  <dt className="text-ink-3">{t('ticket.plan')}</dt><dd><Mono className="text-ink-2">{tk.customer.plan_code}</Mono></dd>
                </dl>
              </Card>
            </aside>
          </div>
        </>
        )
      }}
    </Loader>
  )
}

const KIND_STYLE: Record<Message['kind'], string> = {
  CUSTOMER: '',
  REPLY: '',
  INTERNAL_NOTE: 'bg-raised/70',
  DRAFT: 'border-wait/40 shadow-[inset_3px_0_0_var(--color-wait)]',
}

const REVIEW_DOT = { PASSED: 'bg-ok', OBJECTED: 'bg-bad', UNCHECKED: 'bg-ink-3' } as const

// Denetleyicinin kararı: nokta + metin; itirazda alıntı ve neden (onaylayan neye dikkat edeceğini görür).
function ReviewNote({ r }: { r: Review }) {
  const { t } = useTranslation()
  return (
    <div className="px-5 pt-2 text-[13px]">
      <p className="flex items-center gap-2 text-ink-2">
        <span aria-hidden className={cn('size-1.5 rounded-full', REVIEW_DOT[r.status])} />
        {t(`review.${r.status}`)}
        {r.model && <Mono>{r.model}</Mono>}
      </p>
      {r.issues.length > 0 && (
        <ul className="mt-1.5 flex flex-col gap-1 border-l-2 border-bad/40 pl-3">
          {r.issues.map((i, n) => (
            <li key={n}>
              <q className="text-ink">{i.quote}</q>
              <span className="text-ink-3"> · {t(`review.kind.${i.kind}`)}: {i.why}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function MessageItem({ ticketId, m, onChange }: { ticketId: number; m: Message; onChange: () => void }) {
  const { t } = useTranslation()
  const me = useMe().data
  const [editing, setEditing] = useState(false)
  const [showVersions, setShowVersions] = useState(false)
  const base = `/tickets/${ticketId}/drafts/${m.id}`
  const edit = useMutation({ mutationFn: (body: string) => api.post(`${base}/edit`, { body }), onSuccess: () => { setEditing(false); onChange() } })
  // Onaylayan gördüğü sürümü onaylar: bu arada değiştiyse sunucu 409 döner.
  const approve = useMutation({ mutationFn: () => api.post(`${base}/approve`, { shown_sha: m.body_sha }), onSuccess: onChange })
  const discard = useMutation({ mutationFn: (note: string) => api.post(`${base}/discard`, { note }), onSuccess: onChange })
  const versions = useQuery({ queryKey: ['versions', m.id], queryFn: () => api.get<AuditEvent[]>(`${base}/versions`), enabled: showVersions })
  const draftish = m.kind === 'DRAFT' || m.kind === 'REPLY'
  return (
    <article className={cn('rounded-xl border border-line bg-card', KIND_STYLE[m.kind])}>
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 pt-4 text-[13px]">
        <span className="font-medium text-ink">{m.author}</span>
        <Badge value={m.kind} group="kind" />
        <Mono>{when(m.created_at)}</Mono>
        {m.kind === 'CUSTOMER' && (
          <span className="ml-auto inline-flex items-center gap-1 text-xs text-ink-3" title={t('ticket.untrusted')}>
            <ShieldAlert className="size-3.5" strokeWidth={1.5} />{t('ticket.untrustedShort')}
          </span>
        )}
      </header>
      {m.kind === 'DRAFT' && m.review && <ReviewNote r={m.review} />}
      <div className="px-5 pt-2 pb-4 text-sm leading-[22px]">
        {editing ? (
          <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); edit.mutate(new FormData(e.currentTarget).get('body') as string) }}>
            <textarea name="body" rows={8} defaultValue={m.body} maxLength={4000} aria-label={t('ticket.editDraft')} className="control" />
            <div className="flex gap-2">
              <Button type="submit" variant="primary" disabled={edit.isPending}>{t('common.save')}</Button>
              <Button variant="ghost" onClick={() => setEditing(false)}>{t('common.cancel')}</Button>
            </div>
          </form>
        ) : m.kind === 'CUSTOMER' ? <p className="whitespace-pre-wrap">{m.body}</p> : <RichText text={m.body} />}
      </div>
      {draftish && !editing && (
        <footer className="flex flex-wrap items-center gap-2 border-t border-line px-5 py-3">
          {m.kind === 'DRAFT' && can(me, 'APPROVER') && (
            <Button variant="primary" size="sm" onClick={() => approve.mutate()} disabled={approve.isPending}>{t('ticket.approveDraft')}</Button>
          )}
          {m.kind === 'DRAFT' && can(me, 'AGENT') && (
            <Button size="sm" onClick={() => setEditing(true)}><PenLine strokeWidth={1.5} />{t('ticket.editDraft')}</Button>
          )}
          {m.kind === 'DRAFT' && can(me, 'AGENT') && (
            <ConfirmButton size="sm" variant="danger" tone="danger" title={t('ticket.discardTitle')} description={t('ticket.discardText')}
              noteLabel={t('common.note')} confirmLabel={t('ticket.discard')} disabled={discard.isPending}
              onConfirm={(note) => discard.mutate(note)}>{t('ticket.discard')}</ConfirmButton>
          )}
          {m.kind === 'DRAFT' && !can(me, 'APPROVER') && <span className="text-xs text-wait">{t('ticket.awaitingApproval')}</span>}
          <button type="button" aria-expanded={showVersions} onClick={() => setShowVersions((v) => !v)}
            className="group ml-auto inline-flex h-8 items-center gap-1 rounded-lg px-2 text-[13px] text-ink-3 hover:bg-raised hover:text-ink">
            <ChevronRight className="size-4 transition-transform duration-150 group-aria-expanded:rotate-90" strokeWidth={1.5} />{t('ticket.versions')}
          </button>
        </footer>
      )}
      <ErrorText error={edit.error ?? approve.error ?? discard.error} />
      {showVersions && (
        <div className="border-t border-line px-5 py-4">
          <Loader q={versions}>
            {(vs) => (
              <ol className="flex flex-col gap-4">
                {vs.map((v, i) => (
                  <li key={v.id}>
                    <div className="flex items-baseline gap-2">
                      <Mono className="text-ink-2">v{i + 1}</Mono>
                      <Signature actor={v.actor} at={v.at} action={t(`auditAction.${v.action}`, v.action)} />
                    </div>
                    {/* İlk sürüm düz metin; sonrakiler bir öncekine göre fark: eklenen vurgulu, silinen üstü çizili. */}
                    <p className="mt-1 text-[13px] leading-5 whitespace-pre-wrap text-ink-2">
                      {i === 0 ? body(v) : wordDiff(body(vs[i - 1]), body(v)).map((p, k) =>
                        p.op === 'add' ? <ins key={k} className="rounded-sm bg-wait-soft text-ink no-underline">{p.text}</ins>
                          : p.op === 'del' ? <del key={k} className="text-ink-3 decoration-ink-3/60">{p.text}</del>
                            : <span key={k}>{p.text}</span>)}
                    </p>
                  </li>
                ))}
              </ol>
            )}
          </Loader>
        </div>
      )}
    </article>
  )
}

const body = (v: AuditEvent) => String((v.after as { body?: string } | null)?.body ?? '')

// İmza satırı: kim, ne yaptı, ne zaman. Denetim kaydından gelir (app/services/audit.py).
export function Signature({ actor, at, action }: { actor: string | null; at: string | null; action: string }) {
  return (
    <p className="font-mono text-xs text-ink-3 tabular">
      <span className="text-ink-2">{action}</span> · {actor ?? '—'} · {when(at)}
    </p>
  )
}
