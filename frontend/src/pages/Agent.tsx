import { useMutation, useQuery } from '@tanstack/react-query'
import { Bot, GitCompare } from 'lucide-react'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { Run, RunSummary, Suggestion } from '../types'
import { Badge, Button, Card, Empty, ErrorText, Loader, Mono, PageHeader, Segmented, cn, when } from '../ui'

/** Vazgeçilen görevin metni (RunDetail "Vazgeç ve düzenle"): kutu onunla dolu açılır. */
export interface Redo { text: string; ticketId: number | null }

/** Görev kutusu: boşken placeholder şirketin açık işinden bir öneri gösterir; Tab ya da düğme yazıya çevirir. */
function Composer() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const redo = useLocation().state as Redo | null
  const [text, setText] = useState(redo?.text ?? '')
  const [at, setAt] = useState(0)
  const box = useRef<HTMLTextAreaElement>(null)
  const list = useQuery({ queryKey: ['suggestions'], queryFn: () => api.get<Suggestion[]>('/agent/suggestions') }).data ?? []
  const hint = list[at % list.length]  // liste boşsa undefined
  const ghost = hint && t(`agent.suggest.${hint.kind}`, { id: hint.ticket_id })
  const start = useMutation({
    // Öneri değiştirilmeden gönderildiyse ya da düzeltilen görev hâlâ aynı talebi anıyorsa görev o talebe
    // bağlanır: yazma araçları başka talebe öneri açamaz.
    mutationFn: (question: string) => {
      const ticket = question === ghost ? hint!.ticket_id
        : redo?.ticketId && new RegExp(`#${redo.ticketId}\\b`).test(question) ? redo.ticketId : null
      return api.post<Run>('/agent/runs', { question, ...(ticket && { ticket_id: ticket }) })
    },
    onSuccess: (run) => navigate(`/agent/runs/${run.id}`),
  })
  const accept = () => { setText(ghost!); box.current?.focus() }
  const offering = !!ghost && text === ''
  return (
    <Card className="mb-8 transition-[border-color,box-shadow] duration-150 focus-within:border-accent focus-within:shadow-[0_0_0_3px_var(--color-accent-soft)]">
      <form onSubmit={(e) => {
        e.preventDefault()
        if (text.trim()) start.mutate(text.trim())
      }}>
          <textarea ref={box} autoFocus={!!redo} name="question" rows={3} maxLength={2000} aria-label={t('agent.new')}
            className="block w-full resize-y rounded-t-xl bg-transparent px-5 pt-4 pb-3 text-[15px] leading-6 text-ink placeholder:text-ink-3 focus-visible:outline-none"
            placeholder={ghost ?? t('agent.placeholder')} value={text} onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Tab' && !e.shiftKey && offering) { e.preventDefault(); accept() }
            }} />
        {offering && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 pb-3 text-[13px] text-ink-3">
            <Badge value={hint.priority} group="priority" />
            <span className="mr-auto">{t(`agent.suggest.why.${hint.kind}`)}</span>
            <Button size="sm" variant="ghost" onClick={accept}><kbd className="rounded border border-line-strong bg-raised px-1.5 font-mono text-[11px]">Tab</kbd> {t('agent.suggest.use')}</Button>
            {list.length > 1 && <Button size="sm" variant="ghost" onClick={() => setAt(at + 1)}>{t('agent.suggest.next')}</Button>}
          </div>
        )}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-3">
          <p className="min-w-0 flex-1 basis-64 text-xs text-ink-3">{t('agent.composerHint')}</p>
          <Button type="submit" variant="primary" disabled={start.isPending}>{t('agent.ask')}</Button>
        </div>
        <div className="px-5 pb-4 empty:hidden"><ErrorText error={start.error} /></div>
      </form>
    </Card>
  )
}

export default function Agent() {
  const { t } = useTranslation()
  const me = useMe().data
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const mine = params.get('mine') === '1'
  const cancelled = params.get('cancelled') === '1'
  const [picked, setPicked] = useState<string[]>([])
  const runs = useQuery({
    queryKey: ['runs', mine, cancelled],
    queryFn: () => api.get<RunSummary[]>(`/agent/runs?limit=50${mine ? '&mine=true' : ''}${cancelled ? '&status=CANCELLED' : ''}`),
    // Listede çalışan görev varsa birkaç saniyede bir yenilenir (canlı durum).
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === 'RUNNING') ? 3000 : false),
  })
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-2)))
  const filter = mine ? 'mine' : cancelled ? 'cancelled' : 'all'
  return (
    <>
      <PageHeader title={t('agent.title')} meta={t('agent.hint')} />
      {can(me, 'AGENT') && <Composer />}
      <div className="mb-4 flex min-h-9 flex-wrap items-center justify-between gap-3">
        <Segmented label={t('agent.filter')} value={filter} onChange={(v) => setParams(v === 'all' ? {} : { [v]: '1' })}
          options={(['all', 'mine', 'cancelled'] as const).map((v) => ({ value: v, label: t(`agent.${v}`) }))} />
        {picked.length > 0 && (
          <div className="flex items-center gap-3 rounded-lg border border-line bg-card py-0.5 pr-0.5 pl-3 text-[13px] text-ink-2">
            {t('agent.picked', { n: picked.length })}
            <Button size="sm" variant="primary" disabled={picked.length !== 2} title={t('agent.pickTwo')}
              onClick={() => navigate(`/agent/compare?a=${picked[0]}&b=${picked[1]}`)}><GitCompare strokeWidth={1.5} />{t('agent.compare')}</Button>
          </div>
        )}
      </div>
      <Card>
        <Loader q={runs}>
          {(rows) => rows.length === 0 ? <Empty icon={Bot} title={t('agent.empty')}>{t(filter === 'all' ? 'agent.emptyText' : 'agent.emptyFilter')}</Empty> : (
            <div className="overflow-x-auto">
              <table className="table">
                <thead>
                  <tr>
                    <th className="w-10"><span className="sr-only">{t('agent.pick')}</span></th>
                    <th>{t('agent.question')}</th><th className="w-36">{t('tickets.status')}</th>
                    <th className="w-48">{t('agent.starter')}</th><th>{t('agent.decisions')}</th><th className="w-40 !text-right">{t('tickets.created')}</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id} className={cn(picked.includes(r.id) && '!bg-accent-soft')}>
                      <td><input type="checkbox" aria-label={r.question} checked={picked.includes(r.id)} onChange={() => toggle(r.id)} /></td>
                      <td className="max-w-md"><Link to={`/agent/runs/${r.id}`} className="block truncate font-medium hover:text-accent-ink">{r.question}</Link></td>
                      <td><Badge chip value={r.status} /></td>
                      <td className="max-w-48 truncate text-[13px] text-ink-2">{r.started_by ?? '—'}</td>
                      <td>
                        {r.decisions.length === 0 ? <span className="text-ink-3">—</span> : r.decisions.map((d, i) => (
                          <div key={i} className="flex items-center gap-2"><Badge value={d.status} /><Mono>{d.decided_by ?? ''}</Mono></div>
                        ))}
                      </td>
                      <td className="text-right"><Mono className="whitespace-nowrap">{when(r.created_at)}</Mono></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Loader>
      </Card>
    </>
  )
}
