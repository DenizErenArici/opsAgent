import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, ReceiptText } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { Action, ExternalTool, Run } from '../types'
import { Badge, Button, Card, ConfirmButton, ErrorText, Loader, Mono, NextStep, PageHeader, cn, when } from '../ui'
import { RichText } from '../text'
import { RequestsCard, SignalsCard, SourcesCard } from '../components/Signals'
import { ToolName } from '../components/ToolName'
import { Tour } from '../components/Tour'
import { TraceView } from '../components/TraceView'
import { PrintButton } from '../components/PrintButton'
import type { Redo } from './Agent'
import { Signature } from './TicketDetail'

const LIVE = new Set(['RUNNING'])
// Onaylanan dış işlem worker'da gönderilirken de sayfa yenilenir.
const sending = (run: Run) => run.pending_actions.some((a) => a.status === 'APPROVED')

export function runTotals(run: Run) {
  const ms = run.steps.reduce((a, s) => a + (s.latency_ms ?? 0), 0)
  return { seconds: (ms / 1000).toFixed(1), steps: run.steps.length }
}

const num = (n: number | null) => (n === null ? '—' : n.toLocaleString('tr-TR'))

export default function RunDetail() {
  const { t } = useTranslation()
  const id = useParams().id!
  const me = useMe().data
  const q = useQuery({
    queryKey: ['run', id],
    queryFn: () => api.get<Run>(`/agent/runs/${id}`),
    // Canlı ilerleme: çalışırken 1,5 sn'de bir sorulur, bitince durur (worker kuyruktan işler).
    refetchInterval: (query) => (query.state.data && (LIVE.has(query.state.data.status) || sending(query.state.data)) ? 1500 : false),
  })
  return (
    <Loader q={q}>
      {(run) => {
        const totals = runTotals(run)
        const live = LIVE.has(run.status)
        return (
          <>
            <PageHeader
              back={<Link to="/agent" className="inline-flex items-center gap-1 text-ink-3 hover:text-ink"><ArrowLeft className="size-4" strokeWidth={1.5} />{t('agent.title')}</Link>}
              title={run.question}
              meta={<><Badge chip value={run.status} />{run.ticket_id && <Link to={`/tickets/${run.ticket_id}`} className="text-accent-ink hover:underline">{t('run.ticket', { id: run.ticket_id })}</Link>}<span>{run.started_by ?? '—'}</span><Mono>{when(run.created_at)}</Mono></>}
              actions={<><CancelRun run={run} /><PrintButton /><Tour name="run" ready={!live} /></>}
            />
            {live && <LiveProgress since={run.created_at} />}
            {run.cancelled && (
              <div className="mb-6 rounded-xl border border-line bg-card px-5 py-3">
                <Signature actor={run.cancelled.by} at={run.cancelled.at} action={t('status.CANCELLED')} />
                {run.cancelled.note && <p className="mt-1 text-[13px] text-ink-2">{run.cancelled.note}</p>}
              </div>
            )}
            {run.failure_code && (
              <p role="alert" className="mb-6 rounded-xl border border-bad/20 bg-bad-soft px-5 py-3 text-[13px] text-bad">
                {t('run.failure')}: <Mono className="text-bad">{run.failure_code}</Mono>
              </p>
            )}
            {/* Metin maskeli kayıtlıdır: içinde maske etiketi varsa ([TEL_1]) yeniden başlatmaya uygun değil. */}
            {run.status === 'FAILED' && can(me, 'AGENT') && !/\[\p{Lu}+_\d+\]/u.test(run.question) && (
              <NextStep to="/agent" state={{ text: run.question, ticketId: run.ticket_id ?? null } satisfies Redo}
                label={t('run.retryRun')} className="mb-6">{t('run.failedNext')}</NextStep>
            )}
            {/* Karar solda ve en üstte, ajanın adımları sağda: onaylayan ikisini birlikte görür. */}
            <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_420px]">
              <div className="flex min-w-0 flex-col gap-6">
                {run.pending_actions.length > 0 && (
                  <div data-tour="receipt" className="flex flex-col gap-6">
                    {run.pending_actions.map((a) => <ActionCard key={a.id} a={a} runId={run.id} ext={run.external_tools?.[a.tool_name]} />)}
                  </div>
                )}
                <DraftNotes run={run} />
                {run.answer && (
                  <Card title={t('run.answer')}>
                    <div className="px-5 py-4 text-sm leading-[22px]"><RichText text={run.answer} /></div>
                  </Card>
                )}
                <RequestsCard items={run.requests ?? []} actions={run.pending_actions.length} />
                <SourcesCard sources={run.sources ?? []} />
                <SignalsCard items={run.signals ?? []} />
              </div>
              <aside className="flex min-w-0 flex-col gap-4">
                <Card tour="trace" title={t('run.trace')} actions={<Mono>{t('run.traceHint')}</Mono>}>
                  <TraceView steps={run.steps} live={live} liveLabel={t('run.thinking')} externalTools={run.external_tools} />
                </Card>
                <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line">
                  {[
                    [t('run.model'), run.model],
                    [t('run.duration'), `${totals.seconds.replace('.', ',')} sn · ${t('run.stepCount', { n: totals.steps })}`],
                    [t('run.tokens'), `${num(run.input_tokens)} / ${num(run.output_tokens)}`],
                    [t('run.cost'), run.cost_usd ? `$${run.cost_usd}` : '—'],
                  ].map(([k, v]) => (
                    <div key={k} className="min-w-0 bg-card px-4 py-3">
                      <dt className="text-xs text-ink-3">{k}</dt>
                      <dd className="mt-1 font-mono text-[13px] break-words text-ink tabular">{v}</dd>
                    </div>
                  ))}
                </dl>
              </aside>
            </div>
          </>
        )
      }}
    </Loader>
  )
}

/** Taslağın onayı burada değil talep sayfasında: görev "Bitti" görünürken taslak orada bekler. */
function DraftNotes({ run }: { run: Run }) {
  const { t } = useTranslation()
  if (run.status === 'RUNNING' || run.status === 'CANCELLED') return null  // taslak görev bitince kaydedilir
  const ids = new Set(run.steps.filter((s) => s.tool_name === 'draft_reply' && s.output?.saved).map((s) => String(s.input?.ticket_id)))
  return [...ids].map((id) => (
    <NextStep key={id} waiting to={`/tickets/${id}`} label={t('run.openDraft')}>{t('run.draftSaved', { id })}</NextStep>
  ))
}

/** Süren görevi kapatır. Onaylanmış işlem varsa çıkmaz: uygulanan işlem fişinden geri alınır (sunucu da reddeder). */
function CancelRun({ run }: { run: Run }) {
  const { t } = useTranslation()
  const me = useMe().data
  const qc = useQueryClient()
  const navigate = useNavigate()
  const cancel = useMutation({
    mutationFn: ({ note }: { note: string; edit: boolean }) =>
      api.post<{ question: string; ticket_id: number | null }>(`/agent/runs/${run.id}/cancel`, { note }),
    onSuccess: (old, { edit }) => edit
      ? navigate('/agent', { state: { text: old.question, ticketId: old.ticket_id } satisfies Redo })
      : qc.invalidateQueries({ queryKey: ['run', run.id] }),
  })
  const going = run.status === 'RUNNING' || run.status === 'WAITING_APPROVAL'
  const undecided = run.pending_actions.every((a) => a.status === 'PENDING' || a.status === 'REJECTED')
  const allowed = can(me, 'APPROVER') || (can(me, 'AGENT') && run.started_by === me?.display)
  if (!going || !undecided || !allowed) return <ErrorText error={cancel.error} />
  const common = { size: 'sm', disabled: cancel.isPending, noteLabel: t('common.note'), dismissLabel: t('run.keep') } as const
  return (
    <>
      <ConfirmButton {...common} variant="ghost" title={t('run.cancelTitle')} description={t('run.editText')}
        confirmLabel={t('run.cancelEdit')} onConfirm={(note) => cancel.mutate({ note, edit: true })}>{t('run.cancelEdit')}</ConfirmButton>
      <ConfirmButton {...common} variant="danger" tone="danger" title={t('run.cancelTitle')} description={t('run.cancelText')}
        confirmLabel={t('run.cancel')} onConfirm={(note) => cancel.mutate({ note, edit: false })}>{t('run.cancel')}</ConfirmButton>
      <ErrorText error={cancel.error} />
    </>
  )
}

// İşlem fişi: çalışacak işlemin kendisi (hedef, alan, önce → sonra) ve ajanın gerekçesi.
// Gerekçe görünür olmalı: insan sorgulamadan onaylamaya başlarsa kapı anlamını yitirir.
// Karar verilince fişe mühür basılır; imza satırı (kim, ne zaman) denetim kaydıyla aynıdır.
const STAMP: Record<string, string> = { APPROVED: 'text-ok', UNKNOWN: 'text-wait', EXECUTED: 'text-ok', REJECTED: 'text-bad', FAILED: 'text-bad', UNDONE: 'text-ink-2' }

/** Fişin bir satırı. stacked: uzun metin etiketin altına iner. */
function Line({ label, stacked, children }: { label: string; stacked?: boolean; children: ReactNode }) {
  return (
    <div className={cn('border-b border-line py-3 text-sm last:border-b-0', stacked ? 'flex flex-col gap-1.5' : 'flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1')}>
      <dt className="text-[13px] text-ink-3">{label}</dt>
      <dd className={cn('min-w-0 break-words', stacked ? 'leading-[22px] whitespace-pre-wrap' : 'text-right')}>{children}</dd>
    </div>
  )
}

export function ActionCard({ a, runId, ext, onDone, title }: { a: Action; runId: string; ext?: ExternalTool; onDone?: () => void; title?: string }) {
  const { t } = useTranslation()
  const me = useMe().data
  const qc = useQueryClient()
  const done = () => { onDone?.(); return qc.invalidateQueries({ queryKey: ['run', runId] }) }
  // Kayıttaki kod (OPEN, HIGH) ekranda adıyla okunur; kod değilse olduğu gibi.
  const word = (v: string) => (/^[A-Z_]+$/.test(v) ? t([`status.${v}`, `priority.${v}`, `category.${v}`], { defaultValue: v }) : v)
  const approve = useMutation({ mutationFn: () => api.post(`/agent/pending-actions/${a.id}/approve`, {}), onSuccess: done })
  const reject = useMutation({ mutationFn: (note: string) => api.post(`/agent/pending-actions/${a.id}/reject`, { note }), onSuccess: done })
  const resolve = useMutation({ mutationFn: (outcome: 'done' | 'not_done' | 'retry') => api.post(`/agent/pending-actions/${a.id}/resolve`, { outcome }), onSuccess: done })
  const undo = useMutation({ mutationFn: (note: string) => api.post(`/agent/pending-actions/${a.id}/undo`, { note }), onSuccess: done })
  const pending = a.status === 'PENDING'
  const sendKey = a.tool_name === 'forward_mail' ? 'run.mail' : 'run'  // mail iletmenin kendi metinleri
  return (
    <div>
    <section className={cn('overflow-hidden rounded-xl border bg-card shadow-[0_1px_2px_rgba(0,0,0,0.04)]', pending || a.status === 'UNKNOWN' ? 'border-wait/40' : 'border-line')} aria-label={title ?? t('run.receipt')}>
      <header className="flex items-center justify-between gap-4 border-b border-line bg-raised/60 px-5 py-3">
        <h2 className="flex items-center gap-2 text-sm font-semibold"><ReceiptText className="size-4 text-ink-3" strokeWidth={1.5} />{title ?? t('run.receipt')}</h2>
        <Mono>No {a.id.slice(0, 8).toUpperCase()}</Mono>
      </header>
      <div className="relative px-5">
        <dl>
          {/* Dış işlemde alan yok, yapılacak iş aracın kendisidir. */}
          <Line label={t('run.operation')}><ToolName name={a.tool_name} ext={ext} /></Line>
          <Line label={t('run.target')}>
            <span className="font-medium">{!a.external && a.args?.ticket_id ? <Link to={`/tickets/${a.args.ticket_id}`} className="text-accent-ink hover:underline">{a.target}</Link> : a.target}</span>
          </Line>
          {a.old ? (
            <Line label={`${t('run.change')}${a.field ? ` (${a.field})` : ''}`}>
              <span className="inline-flex flex-wrap items-center justify-end gap-2">
                <span className="text-ink-3 line-through decoration-ink-3/50">{word(a.old)}</span>
                <ArrowRight className="size-4 text-ink-3" strokeWidth={1.5} />
                <span className="rounded-md bg-accent-soft px-2 py-0.5 font-medium text-accent-ink">{word(a.new)}</span>
              </span>
            </Line>
          ) : <Line stacked label={a.external ? t('run.content') : `${t('run.change')}${a.field ? ` (${a.field})` : ''}`}>{a.new}</Line>}
          <Line stacked label={t('run.reason')}><span className="text-ink-2">{a.reason}</span></Line>
          {a.result && <Line stacked label={t('run.result')}>{a.result}</Line>}
          <Line stacked={!!a.decided_by} label={t('run.signature')}>
            {a.decided_by ? (
              <div className="flex items-end justify-between gap-4 whitespace-normal">
                <div className="min-w-0">
                  <Signature actor={a.decided_by} at={a.decided_at} action={t(`status.${a.undone ? 'EXECUTED' : a.status}`)} />
                  {a.decision_note && <p className="mt-1 text-[13px] text-ink-2">{a.decision_note}</p>}
                  {a.undone && <Signature actor={a.undone.by} at={a.undone.at} action={t('status.UNDONE')} />}
                  {a.undone?.note && <p className="mt-1 text-[13px] text-ink-2">{a.undone.note}</p>}
                </div>
                {STAMP[a.status] && (
                  <span className={cn('stamp mr-1 mb-1 shrink-0', STAMP[a.status])} aria-hidden>
                    {t(`stamp.${a.status}`)}<small>{when(a.undone?.at ?? a.decided_at).split(' ')[0]}</small>
                  </span>
                )}
              </div>
            ) : a.status === 'CANCELLED' ? <span className="text-[13px] text-ink-3">{t('run.cancelledAction')}</span>
              : <span className="border-b border-dashed border-wait pb-0.5 text-[13px] font-medium text-wait">{t('run.awaitingSignature')}</span>}
          </Line>
        </dl>
      </div>
      {a.done_before && <p role="alert" className="px-5 pb-4 text-[13px] text-wait">{t(`${sendKey}.doneBefore`, { at: when(a.done_before) })}</p>}
      {a.external && (pending || a.status === 'APPROVED') && (
        <p className="px-5 pb-4 text-[13px] text-ink-2">{t(`${sendKey}.${pending ? 'externalHint' : 'sending'}`)}</p>
      )}
      {a.status === 'UNKNOWN' && (
        <div className="flex flex-col gap-3 border-t border-line bg-raised/60 px-5 py-4">
          <p role="alert" className="text-[13px] text-wait">{t(`${sendKey}.unknownHint`)}</p>
          {can(me, 'APPROVER') && (
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" disabled={resolve.isPending} onClick={() => resolve.mutate('done')}>{t('run.resolveDone')}</Button>
              <Button variant="secondary" disabled={resolve.isPending} onClick={() => resolve.mutate('not_done')}>{t('run.resolveNotDone')}</Button>
              <ConfirmButton variant="danger" tone="danger" title={t('run.retryTitle')} description={t(`${sendKey}.retryConfirm`)}
                confirmLabel={t('run.retry')} onConfirm={() => resolve.mutate('retry')}>{t('run.retry')}</ConfirmButton>
            </div>
          )}
        </div>
      )}
      {pending && can(me, 'APPROVER') && (
        <form className="flex flex-wrap items-center gap-2 border-t border-line bg-raised/60 px-5 py-4" onSubmit={(e) => {
          e.preventDefault()
          const note = (new FormData(e.currentTarget).get('note') as string).trim()
          if (note) reject.mutate(note)
        }}>
          <Button variant="primary" onClick={() => approve.mutate()} disabled={approve.isPending}>{t('run.approve')}</Button>
          <input name="note" aria-label={t('run.rejectNote')} placeholder={t('run.rejectNote')} maxLength={1000} className="control min-w-48 flex-1" />
          <Button type="submit" variant="danger" disabled={reject.isPending}>{t('run.reject')}</Button>
        </form>
      )}
      {a.undoable && can(me, 'APPROVER') && (
        <div className="border-t border-line bg-raised/60 px-5 py-3">
          <ConfirmButton size="sm" title={t('run.undoTitle')} description={t('run.undoText')} noteLabel={t('common.note')}
            confirmLabel={t('run.undo')} disabled={undo.isPending} onConfirm={(note) => undo.mutate(note)}>{t('run.undo')}</ConfirmButton>
        </div>
      )}
      <div className="px-5 pb-4 empty:hidden"><ErrorText error={approve.error ?? reject.error ?? resolve.error ?? undo.error} /></div>
    </section>
    {(approve.isSuccess || reject.isSuccess) && <NextStep to="/overview" label={t('common.queue')} className="mt-4">{t('run.decisionSaved')}</NextStep>}
    </div>
  )
}

// Adımlar oluştukça izde görünür (DECISIONS #69), ama kaç adım kaldığı bilinmez: belirsiz çubuk + geçen süre.
function LiveProgress({ since }: { since: string }) {
  const { t } = useTranslation()
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])
  const secs = Math.max(0, Math.round((now - new Date(since).getTime()) / 1000))
  return (
    <Card className="mb-6">
      <div className="flex flex-col gap-3 px-5 py-4">
        <div className="flex items-baseline justify-between gap-4 text-[13px]">
          <span className="text-ink">{t('run.running')}</span>
          <Mono>{t('run.elapsed', { n: secs })}</Mono>
        </div>
        <div role="progressbar" aria-label={t('run.running')} aria-busy="true" className="h-1 overflow-hidden rounded-full bg-raised">
          <div className="indeterminate h-full w-2/5 rounded-full bg-accent" />
        </div>
        <p className="text-xs text-ink-3">{t('run.liveHint')}</p>
      </div>
    </Card>
  )
}
