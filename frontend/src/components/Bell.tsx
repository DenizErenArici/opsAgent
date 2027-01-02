import { Popover } from '@base-ui/react/popover'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell as BellIcon, Bot, CircleHelp, FileText, Flame, Globe, ShieldCheck, TriangleAlert, Webhook } from 'lucide-react'
import { useState, type ComponentType } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { api } from '../api'
import type { Notification, NotificationFeed } from '../types'
import { cn, when } from '../ui'
import { toolTitle } from './ToolName'

const LOOK: Record<Notification['kind'], [ComponentType<{ className?: string; strokeWidth?: number }>, string]> = {
  HIGH: [Flame, 'text-bad'], APPROVAL: [ShieldCheck, 'text-wait'], DRAFT: [FileText, 'text-wait'], UNKNOWN: [CircleHelp, 'text-bad'],
  RUN_DONE: [Bot, 'text-ok'], RUN_FAILED: [TriangleAlert, 'text-bad'], WEBHOOK_OFF: [Webhook, 'text-bad'], CRAWL_FAILED: [Globe, 'text-bad'],
}

function target(n: Notification): string {
  if (n.kind === 'WEBHOOK_OFF') return '/settings/webhooks'
  if (n.kind === 'CRAWL_FAILED') return '/settings/crawl'
  return n.run_id ? `/agent/runs/${n.run_id}` : `/tickets/${n.ticket_id}`
}

/** Zil: ne göstereceğine sunucu role göre karar verir (app/services/notifications.py). 30 saniyede bir sorar. */
export function Bell() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const q = useQuery({ queryKey: ['notifications'], queryFn: () => api.get<NotificationFeed>('/notifications'), refetchInterval: 30_000 })
  const items = q.data?.items ?? [], unread = q.data?.unread ?? 0
  // Görünen en yeni bildirimin anı gönderilir: o arada gelen okunmuş sayılmaz. Noktalar sonraki sorguya kadar kalır.
  const seen = useMutation({
    mutationFn: (until: string) => api.post('/notifications/seen', { until }),
    onSuccess: () => qc.setQueryData<NotificationFeed>(['notifications'], (old) => old && { ...old, unread: 0 }),
  })
  const change = (next: boolean) => { setOpen(next); if (next && unread > 0) seen.mutate(items[0].at) }
  return (
    <Popover.Root open={open} onOpenChange={change}>
      <Popover.Trigger aria-label={unread ? t('bell.labelNew', { n: unread }) : t('bell.label')} title={t('bell.label')}
        className="relative grid size-9 shrink-0 place-items-center rounded-lg text-ink-2 transition-colors duration-150 hover:bg-raised hover:text-ink data-popup-open:bg-raised">
        <BellIcon className="size-[18px]" strokeWidth={1.5} />
        {unread > 0 && <span aria-hidden className="absolute top-0.5 right-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-bad px-1 text-[10px] leading-none font-semibold text-white dark:text-page">{unread > 9 ? '9+' : unread}</span>}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner align="start" sideOffset={6} collisionPadding={12} className="z-40 outline-none">
          <Popover.Popup className="w-[min(380px,calc(100vw-24px))] overflow-hidden rounded-xl border border-line bg-card shadow-[0_12px_32px_rgba(0,0,0,0.14)] outline-none transition-opacity duration-150 data-ending-style:opacity-0 data-starting-style:opacity-0">
            <Popover.Title className="border-b border-line px-4 py-3 text-sm font-semibold text-ink">{t('bell.label')}</Popover.Title>
            {items.length === 0 ? <p className="px-4 py-8 text-center text-[13px] text-ink-3">{t(q.error ? 'common.loadFailed' : 'bell.empty')}</p> : (
              <ul className="max-h-[min(440px,65dvh)] overflow-y-auto">
                {items.map((n) => {
                  const [Icon, tone] = LOOK[n.kind]
                  const detail = n.title ?? (n.tool && toolTitle(t, n.tool))
                  return (
                    <li key={n.id} className="border-b border-line last:border-b-0">
                      <Link to={target(n)} onClick={() => setOpen(false)} className="flex items-start gap-3 px-4 py-3 transition-colors duration-150 hover:bg-raised">
                        <Icon aria-hidden className={cn('mt-0.5 size-4 shrink-0', tone)} strokeWidth={1.5} />
                        <span className="min-w-0 flex-1">
                          <span className="block text-[13px] font-medium text-ink">{t(`bell.kind.${n.kind}`, { id: n.ticket_id })}</span>
                          {detail && <span className="mt-0.5 block truncate text-[13px] text-ink-2">{detail}</span>}
                          <span className="mt-0.5 block text-xs text-ink-3">{when(n.at)}</span>
                        </span>
                        {n.unread && <span className="mt-1.5 size-2 shrink-0 rounded-full bg-accent"><span className="sr-only">{t('bell.new')}</span></span>}
                      </Link>
                    </li>
                  )
                })}
              </ul>
            )}
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  )
}
