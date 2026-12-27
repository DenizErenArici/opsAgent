import { useQuery } from '@tanstack/react-query'
import { Mail, Webhook } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import type { OutboxItem } from '../types'
import { Card, Empty, Loader, Mono, PageHeader, when } from '../ui'

// Demo giden kutusu: demo şirketinin gönderilmeyen e-postaları ve webhook çağrıları (app/services/outbox.py).
// Gövde düz metin; sadece kendi kökenimizle başlayan bağlantılar tıklanır (davet, widget doğrulama).
export default function Outbox() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['outbox'], queryFn: () => api.get<OutboxItem[]>('/outbox'), refetchInterval: 5000 })
  return (
    <>
      <PageHeader title={t('outbox.title')} meta={t('outbox.hint')} />
      <Loader q={q}>
        {(items) => items.length === 0 ? <Card><Empty>{t('outbox.empty')}</Empty></Card> : (
          <div className="flex flex-col gap-4">
            {items.map((m) => {
              const Icon = m.kind === 'WEBHOOK' ? Webhook : Mail
              return (
                <Card key={m.id}>
                  <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-line px-5 py-3">
                    <Icon aria-label={t(`outbox.kind.${m.kind}`)} className="size-4 self-center text-ink-3" strokeWidth={1.5} />
                    <span className="text-sm font-medium text-ink">{m.subject}</span>
                    <Mono className="text-ink-2">{m.recipient}</Mono>
                    <Mono className="ml-auto">{when(m.created_at)}</Mono>
                  </div>
                  <pre className="overflow-x-auto px-5 py-4 font-mono text-[12.5px] leading-5 whitespace-pre-wrap text-ink-2"><Body text={m.body} /></pre>
                </Card>
              )
            })}
          </div>
        )}
      </Loader>
    </>
  )
}

function Body({ text }: { text: string }) {
  const own = window.location.origin + '/'
  return <>{text.split(/(\s+)/).map((part, i) => part.startsWith(own)
    ? <a key={i} href={part} target="_blank" rel="noreferrer" className="text-accent-ink underline">{part}</a>
    : part)}</>
}
