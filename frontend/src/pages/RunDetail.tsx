import { Collapsible } from '@base-ui/react/collapsible'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, ChevronRight } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { Action, Review, Run, Step } from '../types'
import { Badge, Button, Card, ErrorText, Loader, Mono, PageHeader, cn, when } from '../ui'
import { RichText, stripMarkers } from '../text'
import { Signature } from './TicketDetail'

const LIVE = new Set(['RUNNING'])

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
    refetchInterval: (query) => (query.state.data && LIVE.has(query.state.data.status) ? 1500 : false),
  })
  return (
    <Loader q={q}>
      {(run) => {
        const totals = runTotals(run)
        const live = LIVE.has(run.status)
        // Şelale: adımlar sırayla çalışır, her biri öncekilerin bittiği yerden başlar.
        const starts = run.steps.map((_, i) => run.steps.slice(0, i).reduce((a, s) => a + (s.latency_ms ?? 0), 0))
        const totalMs = run.steps.reduce((a, s) => a + (s.latency_ms ?? 0), 0)
        return (
          <>
            <PageHeader
              back={<Link to="/agent" className="inline-flex items-center gap-1 text-ink-3 hover:text-ink"><ArrowLeft className="size-4" strokeWidth={1.5} />{t('agent.title')}</Link>}
              title={run.question}
              meta={<><Badge value={run.status} /><Mono>{run.model}</Mono><span>{run.started_by ?? '—'}</span><Mono>{when(run.created_at)}</Mono></>}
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
                <Card title={t('run.trace')} actions={<Mono>{t('run.traceHint')}</Mono>}>
                  <ol className="px-5 py-4">
                    {run.steps.map((s, i) => (
                      <StepItem key={s.step_no} s={s} last={i === run.steps.length - 1 && !live}
                        start={starts[i]} total={totalMs} />
                    ))}
                    {live && (
                      <li className="relative flex gap-3 pb-1">
                        <span className="mt-1.5 size-2.5 shrink-0 rounded-full border-2 border-accent bg-card" />
                        <span className="text-[13px] text-ink-3">{t('run.thinking')}</span>
                      </li>
                    )}
                  </ol>
                </Card>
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

const DOT: Record<Step['type'], string> = {
  TOOL_CALL: 'bg-ink-3', APPROVAL_REQUEST: 'bg-wait', FINAL: 'bg-ok', ERROR: 'bg-bad',
}
const BAR: Record<Step['type'], string> = {
  TOOL_CALL: 'fill-accent/70', APPROVAL_REQUEST: 'fill-wait', FINAL: 'fill-ok', ERROR: 'fill-bad',
}
const W = 1000

function args(input: Record<string, unknown> | null) {
  return Object.entries(input ?? {}).map(([k, v]) => `${k}=${typeof v === 'string' ? v.slice(0, 48) : JSON.stringify(v)}`).join(' ')
}

function StepItem({ s, last, start, total }: { s: Step; last: boolean; start: number; total: number }) {
  const { t } = useTranslation()
  const out = s.output ?? {}
  const rejected = 'rejected' in out
  const review = (out as { review?: Review }).review  // draft_reply adımı: denetleyicinin kararı
  const bad = rejected || s.type === 'ERROR'
  const title = s.type === 'FINAL' ? t('run.answer') : s.tool_name ?? t(`stepType.${s.type}`, s.type)
  const detail = s.type === 'FINAL' ? null
    : rejected ? `${t('run.rejected')}: ${String(out.reason ?? '')}`
      : s.type === 'ERROR' ? String(out.error ?? out.reason ?? t('common.error'))
        : args(s.input)
  return (
    <li className="relative flex gap-3 pb-5 last:pb-0">
      {!last && <span aria-hidden className="absolute top-4 bottom-0 left-[4.5px] w-px bg-line-strong" />}
      <span aria-hidden className={cn('mt-1.5 size-2.5 shrink-0 rounded-full ring-4 ring-card', bad ? DOT.ERROR : DOT[s.type])} />
      <Collapsible.Root className="min-w-0 flex-1">
        <Collapsible.Trigger className="group flex w-full items-start gap-3 rounded-md text-left">
          <span className="min-w-0 flex-1">
            <span className="flex items-center gap-2">
              <span className={cn('font-mono text-[13px]', bad ? 'text-bad' : 'text-ink')}>{title}</span>
              <ChevronRight className="size-3.5 text-ink-3 transition-transform duration-150 group-data-panel-open:rotate-90" strokeWidth={1.5} />
              {review && <Mono className={review.status === 'OBJECTED' ? 'text-bad' : undefined}>{t(`review.${review.status}`)}</Mono>}
            </span>
            {detail && <span className={cn('mt-0.5 block truncate text-[13px]', bad ? 'text-bad' : 'text-ink-3')}>{stripMarkers(detail)}</span>}
          </span>
          {s.input_tokens !== null && <Mono className="hidden shrink-0 pt-0.5 sm:inline">{num(s.input_tokens)} → {num(s.output_tokens)} tok</Mono>}
          <Mono className="w-14 shrink-0 pt-0.5 text-right">{s.latency_ms === null ? '—' : `${(s.latency_ms / 1000).toFixed(1).replace('.', ',')} sn`}</Mono>
        </Collapsible.Trigger>
        {total > 0 && s.latency_ms !== null && (
          // Süre çubuğu: görevin toplam süresi içinde bu adımın yeri. SVG özniteliği, satır içi stil değil (CSP).
          <svg aria-hidden className="mt-2 block h-1.5 w-full" viewBox={`0 0 ${W} 6`} preserveAspectRatio="none">
            <rect width={W} height={6} className="fill-raised" />
            <rect data-bar x={Math.round((start / total) * W)} width={Math.max(Math.round((s.latency_ms / total) * W), 3)} height={6}
              className={bad ? BAR.ERROR : BAR[s.type]} />
          </svg>
        )}
        <Collapsible.Panel className="mt-2">
          {/* Ayrıntı: güvenilmeyen veri işaretleri temizlenmiş JSON (metin olarak, HTML değil). */}
          <pre className="max-h-80 overflow-auto rounded-lg bg-raised p-3 font-mono text-xs leading-5 whitespace-pre-wrap break-words text-ink-2">
            {stripMarkers(JSON.stringify(s.type === 'FINAL' ? out.text : { input: s.input, output: s.output }, null, 2))}
          </pre>
          {s.model && <Mono className="mt-1 block">{s.model}{s.input_tokens !== null && ` · ${s.input_tokens}/${s.output_tokens} token`}</Mono>}
        </Collapsible.Panel>
      </Collapsible.Root>
    </li>
  )
}

// İşlem fişi: çalışacak işlemin kendisi (hedef, alan, önce → sonra) ve ajanın gerekçesi.
// Gerekçe görünür olmalı: insan sorgulamadan onaylamaya başlarsa kapı anlamını yitirir.
// Karar verilince fişe mühür basılır; altında imza satırı (kim, ne zaman; denetim kaydıyla aynı).
const STAMP: Record<string, string> = { APPROVED: 'text-ok', EXECUTED: 'text-ok', REJECTED: 'text-bad', FAILED: 'text-bad' }

function ActionCard({ a, runId }: { a: Action; runId: string }) {
  const { t } = useTranslation()
  const me = useMe().data
  const qc = useQueryClient()
  const done = () => qc.invalidateQueries({ queryKey: ['run', runId] })
  const approve = useMutation({ mutationFn: () => api.post(`/agent/pending-actions/${a.id}/approve`, {}), onSuccess: done })
  const reject = useMutation({ mutationFn: (note: string) => api.post(`/agent/pending-actions/${a.id}/reject`, { note }), onSuccess: done })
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
        <dd className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-[13px] text-ink-3 line-through decoration-ink-3/50">{a.old}</span>
          <ArrowRight className="size-4 text-ink-3" strokeWidth={1.5} />
          <span className="rounded-md bg-accent-soft px-2 py-0.5 font-mono text-[13px] font-medium text-accent-ink">{a.new}</span>
        </dd>
        <dt className="text-[13px] text-ink-3">{t('run.reason')}</dt><dd className="text-[13px] leading-5 text-ink-2">{a.reason}</dd>
        <dt className="text-[13px] text-ink-3">{t('run.tool')}</dt><dd><Mono>{a.tool_name}</Mono></dd>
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
      <div className="px-6 empty:hidden"><ErrorText error={approve.error ?? reject.error} /></div>
    </section>
    </div>
  )
}

// Adımlar worker'ın tek transaction'ında yazılır, görev bitmeden görünmez: dürüst gösterge = belirsiz çubuk + geçen süre.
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
