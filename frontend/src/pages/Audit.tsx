import { Collapsible } from '@base-ui/react/collapsible'
import { useInfiniteQuery } from '@tanstack/react-query'
import { ChevronRight } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router'
import { api } from '../api'
import type { AuditEvent } from '../types'
import { Button, Card, Empty, ErrorText, Mono, PageHeader, Spinner, when } from '../ui'

const PAGE = 50
const TYPES = ['ticket', 'message', 'action', 'article', 'user', 'api_key', 'customer']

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
  const rows = q.data?.pages.flat() ?? []
  return (
    <>
      <PageHeader title={t('audit.title')} meta={t('audit.hint')} />
      <Card>
        <div className="border-b border-line p-3">
          <select className="control" aria-label={t('audit.type')} value={type} onChange={(e) => setParams(e.target.value ? { type: e.target.value } : {})}>
            <option value="">{t('audit.allTypes')}</option>
            {TYPES.map((x) => <option key={x} value={x}>{t(`auditType.${x}`, x)}</option>)}
          </select>
        </div>
        <div className="px-5"><ErrorText error={q.error} /></div>
        {q.isPending ? <div className="py-12 text-center"><Spinner label={t('common.loading')} /></div>
          : rows.length === 0 ? <Empty /> : (
            <ol>
              {rows.map((e) => (
                <li key={e.id} className="border-b border-line px-5 py-3 last:border-b-0">
                  <Collapsible.Root>
                    <Collapsible.Trigger className="group flex w-full flex-wrap items-center gap-x-4 gap-y-1 text-left">
                      <Mono className="w-36 shrink-0">{when(e.at)}</Mono>
                      <span className="min-w-40 text-[13px] text-ink">{e.actor}</span>
                      <span className="text-[13px] text-ink-2">{t(`auditAction.${e.action}`, e.action)}</span>
                      <Mono>{t(`auditType.${e.target_type}`, e.target_type)} #{e.target_id}</Mono>
                      <ChevronRight className="ml-auto size-4 text-ink-3 transition-transform duration-150 group-data-panel-open:rotate-90" strokeWidth={1.5} />
                    </Collapsible.Trigger>
                    <Collapsible.Panel className="mt-3 grid gap-3 md:grid-cols-2">
                      {(['before', 'after'] as const).map((k) => (
                        <div key={k}>
                          <p className="mb-1 text-xs text-ink-3">{t(`audit.${k}`)}</p>
                          <pre className="max-h-72 overflow-auto rounded-lg bg-raised p-3 font-mono text-xs leading-5 whitespace-pre-wrap break-words text-ink-2">{e[k] ? JSON.stringify(e[k], null, 2) : '—'}</pre>
                        </div>
                      ))}
                    </Collapsible.Panel>
                  </Collapsible.Root>
                </li>
              ))}
            </ol>
          )}
        {q.hasNextPage && (
          <div className="border-t border-line p-3 text-center">
            <Button size="sm" variant="ghost" onClick={() => void q.fetchNextPage()} disabled={q.isFetchingNextPage}>{t('common.older')}</Button>
          </div>
        )}
      </Card>
    </>
  )
}
