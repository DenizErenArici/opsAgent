import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { Action, Run } from '../types'
import { Badge, Button, Card, ConfirmButton, ErrorText, Loader, Mono, PageHeader, cn, when } from '../ui'
import { RichText } from '../text'
import { RequestsCard, SignalsCard, SourcesCard } from '../components/Signals'
import { TraceView } from '../components/TraceView'
import { PrintButton } from '../components/PrintButton'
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
              meta={<><Badge value={run.status} /><Mono>{run.model}</Mono><span>{run.started_by ?? '—'}</span><Mono>{when(run.created_at)}</Mono></>}
              actions={<PrintButton />}
            />
            <dl className="mb-6 grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-4">
              {[
                [t('run.duration'), `${totals.seconds.replace('.', ',')} sn`],
                [t('run.steps'), String(totals.steps)],
                [t('run.tokens'), `${num(run.input_tokens)} / ${num(run.output_tokens)}`],
                [t('run.cost'), run.cost_usd ? `$${run.cost_usd}` : '—'],
              ].map(([k, v]) => (
                <div key={k} className="bg-card px-5 py-4">
                  <dt className="text-xs text-ink-3">{k}</dt>
                  <dd className="mt-1 text-xl leading-7 font-medium tabular">{v}</dd>
                </div>
              ))}
            </dl>
            {live && <LiveProgress since={run.created_at} />}
            {run.failure_code && (
              <p role="alert" className="mb-6 rounded-xl border border-bad/20 bg-bad-soft px-5 py-3 text-[13px] text-bad">
                {t('run.failure')}: <Mono className="text-bad">{run.failure_code}</Mono>
              </p>
            )}
            {/* Onay bekleyen işlem varsa fiş sağda sabit durur; iz solda okunurken karar hep görünür. */}
            <div className={cn('grid items-start gap-6', run.pending_actions.length > 0 && 'xl:grid-cols-[minmax(0,1fr)_420px]')}>
              <div className="flex min-w-0 flex-col gap-6">
                {run.answer && (
                  <Card title={t('run.answer')}>
                    <div className="px-5 py-4 text-sm leading-[22px]"><RichText text={run.answer} /></div>
                  </Card>
                )}
                <RequestsCard items={run.requests ?? []} actions={run.pending_actions.length} />
                <SignalsCard items={run.signals ?? []} />
                <Card title={t('run.trace')} actions={<Mono>{t('run.traceHint')}</Mono>}>
                  <TraceView steps={run.steps} live={live} liveLabel={t('run.thinking')} externalTools={run.external_tools} />
                </Card>
                <SourcesCard sources={run.sources ?? []} />
              </div>
              {run.pending_actions.length > 0 && (
                <aside className="flex flex-col gap-6 xl:sticky xl:top-8">
                  {run.pending_actions.map((a) => <ActionCard key={a.id} a={a} runId={run.id} />)}
                </aside>
              )}
            </div>
          </>
        )
      }}
    </Loader>
  )
}

// İşlem fişi: çalışacak işlemin kendisi (hedef, alan, önce → sonra) ve ajanın gerekçesi.
// Gerekçe görünür olmalı: insan sorgulamadan onaylamaya başlarsa kapı anlamını yitirir.
// Karar verilince fişe mühür basılır; altında imza satırı (kim, ne zaman; denetim kaydıyla aynı).
const STAMP: Record<string, string> = { APPROVED: 'text-ok', UNKNOWN: 'text-wait', EXECUTED: 'text-ok', REJECTED: 'text-bad', FAILED: 'text-bad' }

function ActionCard({ a, runId }: { a: Action; runId: string }) {
  const { t } = useTranslation()
  const me = useMe().data
  const qc = useQueryClient()
  const done = () => qc.invalidateQueries({ queryKey: ['run', runId] })
  const approve = useMutation({ mutationFn: () => api.post(`/agent/pending-actions/${a.id}/approve`, {}), onSuccess: done })
  const reject = useMutation({ mutationFn: (note: string) => api.post(`/agent/pending-actions/${a.id}/reject`, { note }), onSuccess: done })
  const resolve = useMutation({ mutationFn: (outcome: 'done' | 'not_done' | 'retry') => api.post(`/agent/pending-actions/${a.id}/resolve`, { outcome }), onSuccess: done })
  const pending = a.status === 'PENDING'
  return (
    <div className="receipt-wrap mx-auto w-full max-w-2xl">
    <section className="receipt" aria-label={t('run.receipt')}>
      <header className="flex items-baseline justify-between gap-4 px-6 pt-5 pb-4">
        <h2 className="font-mono text-sm text-ink">{t('run.receipt')}</h2>
        <Mono>No {a.id.slice(0, 8).toUpperCase()}</Mono>
      </header>
      <div className="receipt-rule mx-6" />
      <dl className="grid grid-cols-[96px_1fr] gap-x-4 gap-y-3 px-6 py-4 text-sm">
        <dt className="text-[13px] text-ink-3">{t('run.target')}</dt><dd className="font-medium">{a.target}</dd>
        <dt className="text-[13px] text-ink-3">{t('run.field')}</dt><dd>{a.field}</dd>
        <dt className="text-[13px] text-ink-3">{t('run.change')}</dt>
        {a.old ? (
          <dd className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-[13px] text-ink-3 line-through decoration-ink-3/50">{a.old}</span>
            <ArrowRight className="size-4 text-ink-3" strokeWidth={1.5} />
            <span className="rounded-md bg-accent-soft px-2 py-0.5 font-mono text-[13px] font-medium text-accent-ink">{a.new}</span>
          </dd>
        ) : (
          <dd className="min-w-0 break-words whitespace-pre-wrap">{a.new}</dd>
        )}
        <dt className="text-[13px] text-ink-3">{t('run.reason')}</dt><dd className="text-[13px] leading-5 text-ink-2">{a.reason}</dd>
        <dt className="text-[13px] text-ink-3">{t('run.tool')}</dt><dd><Mono>{a.tool_name}</Mono></dd>
        {a.result && <><dt className="text-[13px] text-ink-3">{t('run.result')}</dt><dd className="min-w-0 text-[13px] leading-5 break-words whitespace-pre-wrap">{a.result}</dd></>}
      </dl>
      <div className="receipt-rule mx-6" />
      <div className="relative flex min-h-24 items-end justify-between gap-4 px-6 pt-4 pb-4">
        {a.decided_by ? (
          <div className="min-w-0">
            <Signature actor={a.decided_by} at={a.decided_at} action={t(`status.${a.status}`)} />
            {a.decision_note && <p className="mt-1 text-[13px] text-ink-2">{a.decision_note}</p>}
          </div>
        ) : (
          <p className="font-mono text-xs text-wait">{t('run.awaitingSignature')}</p>
        )}
        {STAMP[a.status] && (
          <span className={cn('stamp shrink-0', STAMP[a.status])} aria-hidden>
            {t(`stamp.${a.status}`)}<small>{when(a.decided_at).split(' ')[0]}</small>
          </span>
        )}
      </div>
      {a.done_before && <p role="alert" className="px-6 pb-4 text-[13px] text-wait">{t('run.doneBefore', { at: when(a.done_before) })}</p>}
      {a.external && (pending || a.status === 'APPROVED') && (
        <p className="px-6 pb-4 text-[13px] text-ink-2">{t(pending ? 'run.externalHint' : 'run.sending')}</p>
      )}
      {a.status === 'UNKNOWN' && (
        <div className="flex flex-col gap-3 px-6 pb-6">
          <p role="alert" className="text-[13px] text-wait">{t('run.unknownHint')}</p>
          {can(me, 'APPROVER') && (
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" disabled={resolve.isPending} onClick={() => resolve.mutate('done')}>{t('run.resolveDone')}</Button>
              <Button variant="secondary" disabled={resolve.isPending} onClick={() => resolve.mutate('not_done')}>{t('run.resolveNotDone')}</Button>
              <ConfirmButton variant="danger" tone="danger" title={t('run.retryTitle')} description={t('run.retryConfirm')}
                confirmLabel={t('run.retry')} onConfirm={() => resolve.mutate('retry')}>{t('run.retry')}</ConfirmButton>
            </div>
          )}
        </div>
      )}
      {pending && can(me, 'APPROVER') && (
        <form className="flex flex-wrap items-center gap-2 px-6 pb-6" onSubmit={(e) => {
          e.preventDefault()
          const note = (new FormData(e.currentTarget).get('note') as string).trim()
          if (note) reject.mutate(note)
        }}>
          <Button variant="primary" onClick={() => approve.mutate()} disabled={approve.isPending}>{t('run.approve')}</Button>
          <input name="note" aria-label={t('run.rejectNote')} placeholder={t('run.rejectNote')} maxLength={1000} className="control min-w-48 flex-1" />
          <Button type="submit" variant="danger" disabled={reject.isPending}>{t('run.reject')}</Button>
        </form>
      )}
      <div className="px-6 empty:hidden"><ErrorText error={approve.error ?? reject.error ?? resolve.error} /></div>
    </section>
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
