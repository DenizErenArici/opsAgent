import { useQuery } from '@tanstack/react-query'
import { Ban, Send } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import type { OutboxItem } from '../types'
import { Card, Empty, Loader, Mono, PageHeader, Tag, cn, when } from '../ui'

// Demo giden kutusu: demo şirketinin gönderilmeyen e-postaları ve webhook çağrıları (app/services/outbox.py).
// Gövde düz metin; sadece kendi kökenimizle başlayan bağlantılar tıklanır (davet, widget doğrulama).
export default function Outbox() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['outbox'], queryFn: () => api.get<OutboxItem[]>('/outbox'), refetchInterval: 5000 })
  const [id, setId] = useState<number>()
  return (
    <>
      <PageHeader title={t('outbox.title')} meta={t('outbox.hint')} />
      <Loader q={q}>{(items) => {
        if (items.length === 0) return <Card><Empty icon={Send} title={t('outbox.emptyTitle')}>{t('outbox.empty')}</Empty></Card>
        const open = items.find((m) => m.id === id) ?? items[0]
        return (
          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <Card className="overflow-hidden">
              <ul>
                {items.map((m) => (
                  <li key={m.id} className="border-b border-line last:border-b-0">
                    <button type="button" aria-current={m === open} onClick={() => setId(m.id)}
                      className={cn('flex w-full flex-col gap-1.5 px-4 py-3 text-left transition-colors duration-150', m === open ? 'bg-accent-soft shadow-[inset_3px_0_0_var(--color-accent)]' : 'hover:bg-raised/60')}>
                      <span className="flex w-full items-center justify-between gap-3"><Tag className="bg-card">{t(`outbox.kind.${m.kind}`)}</Tag><Mono>{when(m.created_at)}</Mono></span>
                      <span className="w-full truncate text-sm font-medium text-ink">{m.subject}</span>
                      <Mono className="w-full truncate">{m.recipient}</Mono>
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
            <Card>
              <article className="p-6 sm:p-8" aria-label={open.subject}>
                <header className="flex flex-wrap items-start justify-between gap-4">
                  <div className="min-w-0 flex-1 basis-60">
                    <p className="text-xs text-ink-3">{t(`outbox.kind.${open.kind}`)}</p>
                    <h2 className="mt-1 text-lg leading-7 font-semibold break-words">{open.subject}</h2>
                  </div>
                  <span className="inline-flex items-center gap-1.5 rounded-md border border-dashed border-line-strong px-2.5 py-1 font-mono text-xs text-ink-3"><Ban aria-hidden className="size-3.5" strokeWidth={1.5} />{t('outbox.notSent')}</span>
                </header>
                <dl className="my-5 grid grid-cols-[5rem_minmax(0,1fr)] gap-y-2 border-y border-line py-4 text-[13px]">
                  <dt className="text-ink-3">{t('outbox.to')}</dt><dd className="font-mono text-xs leading-5 break-all text-ink">{open.recipient}</dd>
                  <dt className="text-ink-3">{t('outbox.at')}</dt><dd><Mono>{when(open.created_at)}</Mono></dd>
                </dl>
                <div className={cn('leading-6 break-words whitespace-pre-wrap text-ink', open.kind === 'WEBHOOK' ? 'font-mono text-xs' : 'text-sm')}><Body text={open.body} /></div>
              </article>
            </Card>
          </div>
        )
      }}</Loader>
    </>
  )
}

function Body({ text }: { text: string }) {
  const own = window.location.origin + '/'
  return <>{text.split(/(\s+)/).map((part, i) => part.startsWith(own)
    ? <a key={i} href={part} target="_blank" rel="noreferrer" className="text-accent-ink underline">{part}</a>
    : part)}</>
}
