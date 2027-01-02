import { Mail, MessageSquare, UserRound } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type { TicketChannel } from '../types'

// Talebin geldiği kanal: formdan (widget), mailden ya da ekipten (panel). Mail ve form ikonları menüdekiyle aynı.
// Örnek veride (SEED) gösterilmez, gürültü olur.
const ICON = { WIDGET: MessageSquare, PANEL: UserRound, MAIL: Mail } as const

/** Sadece ikon: dar satırda, adı üzerine gelince ve ekran okuyucuda. */
export function ChannelIcon({ channel }: { channel?: TicketChannel | null }) {
  const { t } = useTranslation()
  if (!channel || channel === 'SEED') return null
  const Icon = ICON[channel]
  const name = t('overview.channelIcon', { name: t(`channel.${channel}`) })
  return <span role="img" aria-label={name} title={name} className="shrink-0 text-ink-3"><Icon size={14} strokeWidth={1.5} aria-hidden /></span>
}

/** İkon + ad: yer olan yerlerde. */
export function ChannelLabel({ channel }: { channel?: TicketChannel | null }) {
  const { t } = useTranslation()
  if (!channel || channel === 'SEED') return null
  const Icon = ICON[channel]
  return <span className="inline-flex items-center gap-1.5 text-xs text-ink-3"><Icon size={14} strokeWidth={1.5} aria-hidden />{t(`channel.${channel}`)}</span>
}
