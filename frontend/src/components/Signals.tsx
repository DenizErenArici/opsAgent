import { Check } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type { Signal, Source } from '../types'
import { Card, Mono, cn } from '../ui'

// İşaretler doğruluk iddiası değil: bir insanın bakması gereken durumlar (app/services/traces.py::signals).
const BAD = /^(draft_rejected|review:OBJECTED|injection_suspected|tool_error|answer_rejected|failure|action_rejected)/

/** i18next ':' işaretini ad alanı ayırıcı sayar: anahtarda '_' kullanılır. */
const signalKey = (kind: string) => `signals.kinds.${kind.replace(':', '_')}`

export function SignalChips({ items, empty = true }: { items: Signal[]; empty?: boolean }) {
  const { t } = useTranslation()
  if (items.length === 0) return empty ? <span className="text-[13px] text-ink-3">{t('signals.none')}</span> : null
  return (
    <ul className="flex flex-wrap gap-1.5">
      {items.map((s, i) => (
        <li key={i} title={s.detail || undefined}
          className={cn('rounded-md border px-2 py-0.5 text-xs',
            BAD.test(s.kind) ? 'border-bad/25 bg-bad-soft text-bad'
              : s.kind === 'action_approved' ? 'border-ok/25 text-ok' : 'border-line text-ink-2')}>
          {t(signalKey(s.kind), s.kind)}
        </li>
      ))}
    </ul>
  )
}

export function SignalsCard({ items }: { items: Signal[] }) {
  const { t } = useTranslation()
  return (
    <Card title={t('signals.title')} actions={<Mono>{t('signals.hint')}</Mono>}>
      <div className="px-5 py-4"><SignalChips items={items} /></div>
    </Card>
  )
}

export function SourcesCard({ sources }: { sources: Source[] }) {
  const { t } = useTranslation()
  return (
    <Card title={t('sources.title')}>
      {sources.length === 0
        ? <p className="px-5 py-4 text-[13px] text-ink-3">{t('sources.none')}</p>
        : (
          <ul className="divide-y divide-line">
            {sources.map((s) => (
              <li key={s.ref} className="flex items-center gap-3 px-5 py-2.5 text-[13px]">
                <span className="min-w-0 flex-1 truncate font-mono text-ink">{s.ref}</span>
                {s.stale && <Mono>{t('trace.stale')}</Mono>}
                {s.cited && <span className="inline-flex items-center gap-1 text-ok"><Check className="size-3.5" strokeWidth={1.5} />{t('sources.cited')}</span>}
              </li>
            ))}
          </ul>
        )}
    </Card>
  )
}
