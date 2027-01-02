import { Collapsible } from '@base-ui/react/collapsible'
import { useInfiniteQuery } from '@tanstack/react-query'
import { ChevronRight, ScrollText } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'
import { api } from '../api'
import { Tour } from '../components/Tour'
import type { AuditEvent } from '../types'
import { Button, Card, Empty, ErrorText, Mono, PageHeader, Skeleton, when } from '../ui'

const PAGE = 50
const TYPES = ['ticket', 'message', 'action', 'article', 'user', 'api_key', 'customer', 'invite', 'run', 'import', 'crawl_source', 'mail_rule', 'webhook', 'widget', 'mcp_server']
const DAY = new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'long', year: 'numeric' })

// Sadece şirket sahibi (sunucu 403 verir; menü de gizler). Sayfalama before_id ile (cursor).
export default function Audit() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const type = params.get('type') ?? ''
  const q = useInfiniteQuery({
    queryKey: ['audit', type],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api.get<AuditEvent[]>(`/audit?limit=${PAGE}${type ? `&target_type=${type}` : ''}${pageParam ? `&before_id=${pageParam}` : ''}`),
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1].id : undefined),
  })
  const days = byDay(q.data?.pages.flat() ?? [])
  const dayName = (d: Date) => {
    const ago = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86_400_000)
    return ago === 0 ? t('audit.today') : ago === 1 ? t('audit.yesterday') : DAY.format(d)
  }
  return (
    <>
      <PageHeader title={t('audit.title')} meta={t('audit.hint')} actions={<>
        <select className="control" aria-label={t('audit.type')} value={type} onChange={(e) => setParams(e.target.value ? { type: e.target.value } : {})}>
          <option value="">{t('audit.allTypes')}</option>
          {TYPES.map((x) => <option key={x} value={x}>{t(`auditType.${x}`, x)}</option>)}
        </select>
        <Tour name="audit" ready={q.isSuccess} />
      </>} />
      <Card>
        <div className="px-5 empty:hidden"><ErrorText error={q.error} /></div>
        {q.isPending ? <Skeleton /> : days.length === 0 ? <Empty icon={ScrollText} title={t('audit.empty')}>{t('audit.emptyText')}</Empty> : days.map(({ date, rows }) => (
          <section key={rows[0].id} className="border-b border-line last:border-b-0">
            <h2 className="border-b border-line bg-raised/50 px-5 py-2.5 text-[13px] font-semibold">{dayName(date)}</h2>
            <ol className="ml-5 border-l border-line">
              {rows.map((e) => (
                <li key={e.id} className="mr-5 border-b border-line last:border-b-0">
                  <Collapsible.Root>
                    <Collapsible.Trigger className="group grid w-full grid-cols-[3.5rem_minmax(0,1fr)_1rem] items-center gap-x-4 gap-y-0.5 py-3.5 pl-5 text-left text-[13px] md:grid-cols-[3.5rem_minmax(0,4fr)_minmax(0,5fr)_minmax(0,3fr)_1rem]">
                      <Mono>{when(e.at).slice(-5)}</Mono>
                      <span className="truncate text-ink">{e.actor}</span>
                      <span className="col-start-2 text-ink-2 md:col-start-auto">{t(`auditAction.${e.action}`, e.action)}</span>
                      <Mono className="col-start-2 truncate md:col-start-auto">{t(`auditType.${e.target_type}`, e.target_type)} #{e.target_id}</Mono>
                      <ChevronRight className="col-start-3 row-start-1 size-4 text-ink-3 transition-transform duration-150 group-data-panel-open:rotate-90 md:col-start-auto md:row-start-auto" strokeWidth={1.5} />
                    </Collapsible.Trigger>
                    <Collapsible.Panel className="grid gap-3 pb-4 pl-5 md:grid-cols-2">
                      {(['before', 'after'] as const).map((k) => (
                        <div key={k} className="rounded-lg border border-line bg-raised/50 p-3">
                          <p className="mb-1.5 text-xs font-medium text-ink-3">{t(`audit.${k}`)}</p>
                          <pre className="max-h-72 overflow-auto font-mono text-xs leading-5 whitespace-pre-wrap break-words text-ink-2">{e[k] ? JSON.stringify(e[k], null, 2) : '—'}</pre>
                        </div>
                      ))}
                    </Collapsible.Panel>
                  </Collapsible.Root>
                </li>
              ))}
            </ol>
          </section>
        ))}
      </Card>
      {q.hasNextPage && <div className="mt-4 text-center"><Button onClick={() => void q.fetchNextPage()} disabled={q.isFetchingNextPage}>{t('common.older')}</Button></div>}
    </>
  )
}

/** Liste yeniden eskiye gelir: aynı günün ardışık kayıtları bir başlık altında. */
function byDay(events: AuditEvent[]) {
  const days: { date: Date; rows: AuditEvent[] }[] = []
  for (const e of events) {
    const date = new Date(e.at), last = days.at(-1)
    if (last?.date.toDateString() === date.toDateString()) last.rows.push(e)
    else days.push({ date, rows: [e] })
  }
  return days
}
