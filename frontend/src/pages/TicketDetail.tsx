import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Bot, Check, ChevronRight, FilePenLine, Lock, PenLine, Trash2, TriangleAlert } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router'
import { ApiError, api } from '../api'
import { ChannelLabel } from '../components/Channel'
import { can, useMe } from '../session'
import type { AuditEvent, Message, Review, Run, RunSummary, TicketDetail as Detail } from '../types'
import { Badge, Button, Card, ErrorText, Field, Loader, Mono, MoreMenu, NextStep, PageHeader, Tag, cn, when } from '../ui'
import { RichText } from '../text'
import { wordDiff } from '../diff'

export default function TicketDetail() {
  const { t } = useTranslation()
  const id = Number(useParams().id)
  const me = useMe().data
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [approved, setApproved] = useState(false)  // burada: onaylanan taslak öteki kolona geçer, kartı yenilenir
  const q = useQuery({ queryKey: ['ticket', id], queryFn: () => api.get<Detail>(`/tickets/${id}`) })
  const refresh = () => qc.invalidateQueries({ queryKey: ['ticket', id] })
  const update = useMutation({ mutationFn: (body: object) => api.patch(`/tickets/${id}`, body), onSettled: refresh })  // çakışmada da: güncel değer görünsün
  const note = useMutation({ mutationFn: (body: string) => api.post(`/tickets/${id}/messages`, { kind: 'INTERNAL_NOTE', body }), onSuccess: refresh })
  const ask = useMutation({
    mutationFn: () => api.post<Run>('/agent/runs', { question: t('ticket.askPrompt', { id }), ticket_id: Number(id) }),
    onSuccess: (run) => navigate(`/agent/runs/${run.id}`),
  })
  return (
    <Loader q={q}>
      {(tk) => {
        const drafts = tk.messages.filter((m) => m.kind === 'DRAFT')
        const asks = can(me, 'AGENT') && tk.status !== 'WITHDRAWN'
        return (
        <>
          <PageHeader
            back={<Link to="/tickets" className="inline-flex items-center gap-1 text-ink-3 hover:text-ink"><ArrowLeft className="size-4" strokeWidth={1.5} />{t('tickets.title')}</Link>}
            title={<><span className="mr-2 font-mono font-medium text-ink-3">#{tk.id}</span>{tk.subject}</>}
            actions={<><ChannelLabel channel={tk.channel} /><Badge chip value={tk.status} /><Badge chip value={tk.priority} group="priority" /><Tag>{t(`category.${tk.category}`, tk.category)}</Tag><Mono className="ml-1">{when(tk.created_at)}</Mono></>}
          />
          {approved && <NextStep to="/overview" label={t('common.queue')} className="mb-6">{t('ticket.approvedNext')}</NextStep>}
          {/* Onay bekleyen taslak sağ kolonun başına çıkar: yazışma solda, karar verilecek metin sağda. */}
          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_400px]">
            <section className="flex min-w-0 flex-col gap-3">
              <h2 className="mb-1 text-base font-semibold">{t('ticket.messages')}</h2>
              {tk.messages.filter((m) => m.kind !== 'DRAFT').map((m) => <MessageItem key={m.id} ticketId={tk.id} m={m} onChange={refresh} />)}
              {can(me, 'AGENT') && (
                <Card>
                  <form className="flex flex-col gap-3 p-5" onSubmit={(e) => {
                    e.preventDefault()
                    const form = e.currentTarget
                    const body = (new FormData(form).get('body') as string).trim()
                    if (body) note.mutate(body, { onSuccess: () => form.reset() })
                  }}>
                    <Field label={t('ticket.note')}>
                      <textarea name="body" rows={3} maxLength={4000} className="control" />
                    </Field>
                    <div className="flex items-center justify-between gap-3">
                      <span className="text-xs text-ink-3">{t('ticket.noteHint')}</span>
                      <Button type="submit" disabled={note.isPending}>{t('ticket.addNote')}</Button>
                    </div>
                    <ErrorText error={note.error} />
                  </form>
                </Card>
              )}
            </section>
            <aside className="flex min-w-0 flex-col gap-4">
              {drafts.map((m) => <MessageItem key={m.id} ticketId={tk.id} m={m} onChange={refresh} onApproved={() => setApproved(true)} />)}
              {asks && !drafts.length && (
                <Card>
                  <div className="flex flex-col items-start gap-3 p-5">
                    <div className="flex items-center gap-2 text-sm font-semibold"><Bot className="size-4 text-ink-3" strokeWidth={1.5} />{t('ticket.agentTitle')}</div>
                    <p className="text-[13px] leading-5 text-ink-3">{t('ticket.agentHint')}</p>
                    <Button variant="primary" onClick={() => ask.mutate()} disabled={ask.isPending}>{t('ticket.askAgent')}</Button>
                    <ErrorText error={ask.error} />
                  </div>
                </Card>
              )}
              <Card title={t('ticket.customer')}>
                <dl className="grid grid-cols-[96px_1fr] gap-x-3 gap-y-2.5 px-5 py-4 text-[13px]">
                  <dt className="text-ink-3">{t('ticket.company')}</dt><dd className="font-medium">{tk.customer.company_name}</dd>
                  <dt className="text-ink-3">{t('ticket.contact')}</dt><dd>{tk.customer.contact_name}</dd>
                  <dt className="text-ink-3">{t('ticket.plan')}</dt><dd><Mono className="text-ink-2">{tk.customer.plan_code ?? '—'}</Mono></dd>
                </dl>
              </Card>
              <Card title={t('ticket.statusTitle')}>
                {/* key: talep başka yerden değişirse kutular güncel değerle yeniden kurulur; "seen" ekranda görünendir. */}
                <form key={`${tk.status} ${tk.priority} ${tk.category}`} className="flex flex-col gap-3 p-5" onSubmit={(e) => {
                  e.preventDefault()
                  const f = new FormData(e.currentTarget)
                  const seen = { status: tk.status, priority: tk.priority, category: tk.category }
                  const changed = Object.entries(seen).filter(([k, v]) => f.get(k) !== v).map(([k]) => [k, f.get(k)])
                  if (changed.length) update.mutate({ ...Object.fromEntries(changed), seen })
                }}>
                  <fieldset disabled={!can(me, 'AGENT')} className="flex flex-col gap-3">
                    <Field label={t('tickets.status')}>
                      <select name="status" defaultValue={tk.status} className="control">
                        {(tk.status === 'WITHDRAWN' ? ['WITHDRAWN'] : ['OPEN', 'IN_PROGRESS', 'WAITING', 'RESOLVED']).map((s) => <option key={s} value={s}>{t(`status.${s}`)}</option>)}
                      </select>
                    </Field>
                    <Field label={t('tickets.priority')} hint={tk.priority_reason ? t('ticket.priorityBy', { why: t(`severity.${tk.priority_reason}`, tk.priority_reason) }) : undefined}>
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
              <TicketRuns id={id} action={asks && drafts.length > 0 && (
                <Button size="sm" variant="ghost" onClick={() => ask.mutate()} disabled={ask.isPending}>{t('ticket.askAgain')}</Button>
              )} />
              {drafts.length > 0 && <ErrorText error={ask.error} />}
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
  INTERNAL_NOTE: 'bg-raised',
  DRAFT: 'shadow-[inset_0_2px_0_var(--color-wait),0_1px_2px_rgba(0,0,0,0.04)]',
}

const REVIEW = {
  PASSED: { icon: Check, cls: 'bg-ok-soft text-ok' },
  OBJECTED: { icon: TriangleAlert, cls: 'bg-bad-soft text-bad' },
  UNCHECKED: { icon: TriangleAlert, cls: 'bg-raised text-ink-2' },
} as const

// Denetleyicinin kararı: etiket; itirazda alıntı ve neden (onaylayan neye dikkat edeceğini görür).
function ReviewChip({ r }: { r: Review }) {
  const { t } = useTranslation()
  const { icon: Icon, cls } = REVIEW[r.status]
  return <span title={r.model ?? undefined} className={cn('ml-auto inline-flex h-6 items-center gap-1.5 rounded-md px-2 text-xs font-medium', cls)}><Icon className="size-3.5" strokeWidth={1.75} />{t(`review.${r.status}`)}</span>
}

function ReviewIssues({ r }: { r: Review }) {
  const { t } = useTranslation()
  if (r.issues.length === 0) return null
  return (
    <ul className="mx-5 mt-3 flex flex-col gap-1 rounded-lg bg-bad-soft px-3 py-2 text-[13px]">
      {r.issues.map((i, n) => (
        <li key={n}>
          <q className="text-ink">{i.quote}</q>
          <span className="text-ink-2"> · {t(`review.kind.${i.kind}`)}: {i.why}</span>
        </li>
      ))}
    </ul>
  )
}

/** Bu talebe bağlı son ajan görevleri. Çalışan görev bitince talep de yenilenir (taslak sayfaya kendisi gelir). */
function TicketRuns({ id, action }: { id: number; action?: ReactNode }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const runs = useQuery({
    queryKey: ['runs', 'ticket', id], queryFn: () => api.get<RunSummary[]>(`/agent/runs?ticket_id=${id}&limit=5`),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === 'RUNNING') ? 3000 : false),
  }).data
  const busy = !!runs?.some((r) => r.status === 'RUNNING')
  useEffect(() => {
    if (busy) return () => { void qc.invalidateQueries({ queryKey: ['ticket', id] }) }
  }, [busy, id, qc])
  if (!runs?.length && !action) return null
  return (
    <Card title={t('ticket.runs')} actions={action}>
      <ul>
        {runs?.map((r) => (
          <li key={r.id} className="border-b border-line last:border-b-0">
            <Link to={`/agent/runs/${r.id}`} className="flex flex-col gap-1 px-5 py-3 transition-colors duration-150 hover:bg-raised/60">
              <span className="truncate text-[13px] text-ink">{r.question}</span>
              <span className="flex items-center justify-between gap-3"><Badge value={r.status} /><Mono>{when(r.created_at)}</Mono></span>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}

function MessageItem({ ticketId, m, onChange, onApproved }: { ticketId: number; m: Message; onChange: () => void; onApproved?: () => void }) {
  const { t } = useTranslation()
  const me = useMe().data
  const [editing, setEditing] = useState<string | null>(null)  // düzenlemeye başlanan sürümün özeti
  const [showVersions, setShowVersions] = useState(false)
  const base = `/tickets/${ticketId}/drafts/${m.id}`
  const edit = useMutation({ mutationFn: (body: string) => api.post(`${base}/edit`, { body, shown_sha: editing }), onSuccess: () => { setEditing(null); onChange() } })
  // Onaylayan gördüğü sürümü onaylar: bu arada değiştiyse sunucu 409 döner.
  const approve = useMutation({ mutationFn: (second: boolean) => api.post(`${base}/approve`, { shown_sha: m.body_sha, ...(second && { second }) }), onSuccess: onApproved, onSettled: onChange })  // ret de yeniler: araya giren cevap ya da sürüm görünsün
  const discard = useMutation({ mutationFn: (note: string) => api.post(`${base}/discard`, { note }), onSuccess: onChange })
  const versions = useQuery({ queryKey: ['versions', m.id], queryFn: () => api.get<AuditEvent[]>(`${base}/versions`), enabled: showVersions })
  const replied = approve.error instanceof ApiError && approve.error.code === 'ALREADY_REPLIED'  // ikinci tıklama bilerek onaydır
  const draftish = m.kind === 'DRAFT' || m.kind === 'REPLY'
  return (
    <article className={cn('rounded-xl border border-line bg-card', KIND_STYLE[m.kind])}>
      <header className="flex flex-wrap items-center gap-x-2 gap-y-1 px-5 pt-4 text-[13px]">
        {m.kind === 'DRAFT' ? (
          <>
            <FilePenLine className="size-4 text-wait" strokeWidth={1.5} />
            <h2 className="text-sm font-semibold">{t('kind.DRAFT')}</h2>
            <span className="text-ink-3">{m.author}</span>
            {m.review && <ReviewChip r={m.review} />}
          </>
        ) : (
          <>
            <span className="text-sm font-semibold text-ink">{m.author}</span>
            {m.kind === 'CUSTOMER' && <Tag><span title={t('ticket.untrusted')}>{t('ticket.untrustedShort')}</span></Tag>}
            {m.kind === 'REPLY' && <span className="inline-flex h-6 items-center gap-1.5 rounded-md bg-ok-soft px-2 text-xs font-medium text-ok"><Check className="size-3.5" strokeWidth={1.75} />{t('ticket.approvedReply')}</span>}
            {m.kind === 'INTERNAL_NOTE' && <Tag className="bg-card"><Lock className="size-3" strokeWidth={1.75} />{t('ticket.noteHint')}</Tag>}
            <Mono className="ml-auto">{when(m.created_at)}</Mono>
          </>
        )}
      </header>
      {m.kind === 'DRAFT' && m.review && <ReviewIssues r={m.review} />}
      <div className="px-5 pt-3 pb-4 text-sm leading-[22px]">
        {editing ? (
          <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); edit.mutate(new FormData(e.currentTarget).get('body') as string) }}>
            <textarea name="body" rows={8} defaultValue={m.body} maxLength={4000} aria-label={t('ticket.editDraft')} className="control" />
            <div className="flex gap-2">
              <Button type="submit" variant="primary" disabled={edit.isPending}>{t('common.save')}</Button>
              <Button variant="ghost" onClick={() => setEditing(null)}>{t('common.cancel')}</Button>
            </div>
          </form>
        ) : m.kind === 'CUSTOMER' ? <p className="whitespace-pre-wrap">{m.body}</p> : <RichText text={m.body} />}
      </div>
      {draftish && !editing && (
        <footer className="flex flex-wrap items-center gap-2 border-t border-line px-5 py-3">
          {m.kind === 'DRAFT' && can(me, 'APPROVER') && (
            <Button variant="primary" size="sm" onClick={() => approve.mutate(replied)} disabled={approve.isPending}>{t(replied ? 'ticket.approveSecond' : 'ticket.approveDraft')}</Button>
          )}
          {m.kind === 'DRAFT' && can(me, 'AGENT') && (
            <Button size="sm" onClick={() => setEditing(m.body_sha)}><PenLine strokeWidth={1.5} />{t('ticket.editDraft')}</Button>
          )}
          {m.kind === 'DRAFT' && !can(me, 'APPROVER') && <span className="text-xs text-wait">{t('ticket.awaitingApproval')}</span>}
          <button type="button" aria-expanded={showVersions} onClick={() => setShowVersions((v) => !v)}
            className="group ml-auto inline-flex h-8 items-center gap-1 rounded-lg px-2 text-[13px] text-ink-3 hover:bg-raised hover:text-ink">
            <ChevronRight className="size-4 transition-transform duration-150 group-aria-expanded:rotate-90" strokeWidth={1.5} />{t('ticket.versions')}
          </button>
          {m.kind === 'DRAFT' && can(me, 'AGENT') && (
            <MoreMenu size="sm" label={t('common.more')} items={[{
              label: t('ticket.discard'), icon: Trash2, disabled: discard.isPending,
              confirm: { title: t('ticket.discardTitle'), description: t('ticket.discardText'), noteLabel: t('common.note'), confirmLabel: t('ticket.discard'), tone: 'danger', onConfirm: (note) => discard.mutate(note) },
            }]} />
          )}
        </footer>
      )}
      <div className="px-5 pb-4 empty:hidden"><ErrorText error={edit.error ?? approve.error ?? discard.error} /></div>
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
