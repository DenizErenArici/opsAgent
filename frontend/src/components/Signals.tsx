import { AlertTriangle, Check } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type { RunRequest, Signal, Source } from '../types'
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
    <Card tour="signals" title={t('signals.title')} actions={<Mono>{t('signals.hint')}</Mono>}>
      <div className="px-5 py-4">
        {items.length === 0 ? <p className="text-[13px] text-ink-3">{t('signals.clear')}</p> : <SignalChips items={items} />}
      </div>
    </Card>
  )
}

export function SourcesCard({ sources }: { sources: Source[] }) {
  const { t } = useTranslation()
  return (
    <Card tour="sources" title={t('sources.title')}>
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

/** Aynı mesajdaki istekler madde madde: kaynakla cevaplandı mı, ona bağlı öneri var mı. İkisi de yoksa
 *  "karşılanmadı": ajan bir isteği atladıysa kaybolmasın, insan baksın. Bölme kuralla (app/rag/decompose.py). */
// Öneriler maddeye bağlanmaz (DECISIONS #64): modele numaralı liste göstermek cevabı bozdu; sayısı yazılır, kartlar yanda.
export function RequestsCard({ items, actions }: { items: RunRequest[]; actions: number }) {
  const { t } = useTranslation()
  if (items.length === 0) return null
  return (
    <Card title={t('requests.title', { count: items.length })} actions={<Mono>{t('requests.hint')}</Mono>}>
      <ol className="divide-y divide-line">
        {items.map((r) => (
          <li key={r.no} className="px-5 py-3 text-[13px]">
            <p className="text-ink"><span className="mr-2 tabular text-ink-3">{r.no}.</span>{r.text}</p>
            <div className="mt-1.5 pl-5">
              {r.cited.length > 0 ? (
                <span className="inline-flex min-w-0 items-center gap-1 text-ok">
                  <Check className="size-3.5 shrink-0" strokeWidth={1.5} />{t('requests.cited')}
                  <span className="truncate font-mono text-ink-2">{r.cited.join(', ')}</span>
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 text-bad">
                  <AlertTriangle className="size-3.5" strokeWidth={1.5} />{t('requests.missing')}
                </span>
              )}
            </div>
          </li>
        ))}
      </ol>
      <p className="border-t border-line px-5 py-3 text-xs text-ink-3">
        {actions > 0 && <>{t('requests.actions', { count: actions })} </>}{t('requests.note')}
      </p>
    </Card>
  )
}
