import { useMutation, useQuery } from '@tanstack/react-query'
import { GitCompare } from 'lucide-react'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'
import { api } from '../api'
import { can, useMe } from '../session'
import type { Run, RunSummary, Suggestion } from '../types'
import { Badge, Button, Card, Empty, ErrorText, Loader, Mono, PageHeader, cn, when } from '../ui'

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
    <Card className="mb-6">
      <form className="flex flex-col gap-3 p-4" onSubmit={(e) => {
        e.preventDefault()
        if (text.trim()) start.mutate(text.trim())
      }}>
        <textarea ref={box} autoFocus={!!redo} name="question" rows={2} maxLength={2000} aria-label={t('agent.new')} className="control"
          placeholder={ghost ?? t('agent.placeholder')} value={text} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Tab' && !e.shiftKey && offering) { e.preventDefault(); accept() }
          }} />
        {offering && (
          <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
            <Badge value={hint.priority} />
            <span className="mr-auto">{t(`agent.suggest.why.${hint.kind}`)}</span>
            {list.length > 1 && <Button size="sm" onClick={() => setAt(at + 1)}>{t('agent.suggest.next')}</Button>}
            <Button size="sm" onClick={accept}>{t('agent.suggest.use')} <kbd className="font-mono">Tab</kbd></Button>
          </div>
        )}
        <div className="flex items-center justify-between gap-3">
          <p className="text-xs text-ink-3">{t('agent.composerHint')}</p>
          <Button type="submit" variant="primary" disabled={start.isPending}>{t('agent.ask')}</Button>
        </div>
        <ErrorText error={start.error} />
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
  const seg = (on: boolean) => cn('h-8 rounded-md px-3 text-[13px] transition-colors duration-150', on ? 'bg-card text-ink shadow-[0_1px_2px_rgba(0,0,0,0.06)] ring-1 ring-line' : 'text-ink-3 hover:text-ink')
  return (
    <>
      <PageHeader title={t('agent.title')} />
      {can(me, 'AGENT') && <Composer />}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line p-3">
          <div role="group" aria-label={t('agent.filter')} className="inline-flex gap-0.5 rounded-lg bg-raised p-0.5">
            <button type="button" aria-pressed={!mine && !cancelled} className={seg(!mine && !cancelled)} onClick={() => setParams({})}>{t('agent.all')}</button>
            <button type="button" aria-pressed={mine} className={seg(mine)} onClick={() => setParams({ mine: '1' })}>{t('agent.mine')}</button>
            <button type="button" aria-pressed={cancelled} className={seg(cancelled)} onClick={() => setParams({ cancelled: '1' })}>{t('agent.cancelled')}</button>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-xs text-ink-3">{t('agent.picked', { n: picked.length })}</span>
            <Button size="sm" disabled={picked.length !== 2} title={t('agent.pickTwo')}
              onClick={() => navigate(`/agent/compare?a=${picked[0]}&b=${picked[1]}`)}><GitCompare strokeWidth={1.5} />{t('agent.compare')}</Button>
          </div>
        </div>
        <Loader q={runs}>
          {(rows) => rows.length === 0 ? <Empty /> : (
            <div className="overflow-x-auto">
              <table className="table">
                <thead>
                  <tr>
                    <th className="w-10"><span className="sr-only">{t('agent.pick')}</span></th>
                    <th>{t('agent.question')}</th><th className="w-36">{t('tickets.status')}</th>
                    <th className="w-48">{t('agent.starter')}</th><th>{t('agent.decisions')}</th><th className="w-40">{t('tickets.created')}</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id}>
                      <td><input type="checkbox" className="size-4 accent-accent" aria-label={r.question} checked={picked.includes(r.id)} onChange={() => toggle(r.id)} /></td>
                      <td className="max-w-md"><Link to={`/agent/runs/${r.id}`} className="block truncate hover:text-accent">{r.question}</Link></td>
                      <td><Badge value={r.status} /></td>
                      <td className="max-w-48 truncate text-[13px] text-ink-2">{r.started_by ?? '—'}</td>
                      <td>
                        {r.decisions.length === 0 ? <span className="text-ink-3">—</span> : r.decisions.map((d, i) => (
                          <div key={i} className="flex items-center gap-2"><Badge value={d.status} /><Mono>{d.decided_by ?? ''}</Mono></div>
                        ))}
                      </td>
                      <td><Mono>{when(r.created_at)}</Mono></td>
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
