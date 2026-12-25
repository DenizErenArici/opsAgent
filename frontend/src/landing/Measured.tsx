// Ölçümler (önce → sonra) ve "kaputun altı" (katmanlı yığın + katman başına kısa gerçekler). Sayılar docs/interview/DECISIONS.md'den:
// kaynak/görev #45 + agent_baseline (0,80), MRR #24/#27 (sadece vektör → hibrit + reranker),
// talep araması #44 (LEAKPROOF), p95 Faz B (worker 4). Çubuk genişlikleri derlenmiş sınıflar (satır içi stil yok).
import { Check, Code } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { cn } from '../ui'
import { REPO } from './links'
import { Heading } from './Sections'

type Row = { k: string; before: number; after: number; unit?: 'ms' | 's'; wBefore: string; wAfter: string }
const ROWS: Row[] = [
  { k: 'source', before: 0.7, after: 1, wBefore: 'w-[70%]', wAfter: 'w-full' },
  { k: 'task', before: 0.6, after: 0.8, wBefore: 'w-[60%]', wAfter: 'w-[80%]' },
  { k: 'mrr', before: 0.72, after: 0.86, wBefore: 'w-[72%]', wAfter: 'w-[86%]' },
  // Süre: kısası iyi; önceki değer tam çubuk, sonraki oranı kadar.
  { k: 'search', before: 120, after: 2, unit: 'ms', wBefore: 'w-full', wAfter: 'w-[2%]' },
  { k: 'p95', before: 74, after: 14, unit: 's', wBefore: 'w-full', wAfter: 'w-[19%]' },
]
const UNIT = { tr: { ms: 'ms', s: 'sn' }, en: { ms: 'ms', s: 's' } }

export function Numbers() {
  const { t, i18n } = useTranslation()
  const lang = i18n.language === 'en' ? 'en' : 'tr'
  const fmt = (r: Row, v: number) => r.unit
    ? `${v.toLocaleString(lang)} ${UNIT[lang][r.unit]}`
    : v.toLocaleString(lang, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  return (
    <section id="numbers" className="scroll-mt-16 border-t border-line px-6 py-24">
      <div className="mx-auto max-w-[1200px]">
        <Heading title={t('landing.numbers.title')} lead={t('landing.numbers.lead')} />
        <ul className="mt-12 divide-y divide-line border-y border-line">
          {ROWS.map((r) => (
            <li key={r.k} className="reveal grid gap-4 py-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] md:gap-10">
              <div>
                <h3 className="text-[15px]">{t(`landing.numbers.rows.${r.k}.label`)}</h3>
                <p className="mt-1 text-[13px] leading-5 text-ink-2">{t(`landing.numbers.rows.${r.k}.why`)}</p>
                <p className="mt-1 font-mono text-xs text-ink-3">{t(`landing.numbers.rows.${r.k}.note`)}</p>
              </div>
              <div className="space-y-2.5 self-center">
                <Bar label={t('landing.numbers.before')} value={fmt(r, r.before)} width={r.wBefore} />
                <Bar label={t('landing.numbers.after')} value={fmt(r, r.after)} width={r.wAfter} strong />
              </div>
            </li>
          ))}
        </ul>
        <div className="reveal mt-8 grid gap-3 text-[13px] text-ink-2 sm:grid-cols-2">
          {(['scale', 'safety'] as const).map((k) => <p key={k} className="rounded-lg border border-line bg-card px-4 py-3">{t(`landing.numbers.facts.${k}`)}</p>)}
        </div>
      </div>
    </section>
  )
}

function Bar({ label, value, width, strong }: { label: string; value: string; width: string; strong?: boolean }) {
  return (
    <div className="grid grid-cols-[52px_minmax(0,1fr)_72px] items-center gap-3">
      <span className="font-mono text-xs text-ink-3">{label}</span>
      <span className="h-2 overflow-hidden rounded-full bg-raised">
        <span className={cn('bar block h-full min-w-1 rounded-full', width, strong ? 'bar-after bg-accent-ink' : 'bg-line-strong')} />
      </span>
      <span className={cn('text-right font-mono text-sm tabular', strong ? 'text-ink' : 'text-ink-3')}>{value}</span>
    </div>
  )
}

const LAYERS = ['panel', 'api', 'queue', 'agent', 'model', 'data'] as const
type Layer = (typeof LAYERS)[number]
// Yığın aşağıdan yukarı çizilir (veri en altta); sekmeler yukarıdan aşağı.
const BOTTOM_UP = [...LAYERS].reverse()

export function Stack() {
  const { t } = useTranslation()
  const [active, setActive] = useState<Layer>('data')
  return (
    <section className="border-t border-line px-6 py-24">
      <div className="mx-auto max-w-[1200px]">
        <Heading title={t('landing.stack.title')} lead={t('landing.stack.lead')} />
        <div className="reveal mt-12 grid gap-10 md:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] md:items-center">
          {/* Süs: katmanlı yığın. Üstüne gelmek sekmeyi seçer; erişilebilir yol sağdaki sekmeler. */}
          <div className="iso-scene hidden md:block" aria-hidden="true" data-active={active}>
            <div className="iso">
              {BOTTOM_UP.map((k) => (
                <div key={k} className="slab" data-on={String(k === active)} onMouseEnter={() => setActive(k)}>
                  <span className="font-mono text-xs">{t(`landing.stack.layers.${k}.name`)}</span>
                </div>
              ))}
            </div>
          </div>
          <div>
            <div role="tablist" aria-label={t('landing.stack.title')} className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {LAYERS.map((k) => (
                <button key={k} type="button" role="tab" id={`stack-tab-${k}`} aria-selected={k === active}
                  aria-controls="stack-panel" onClick={() => setActive(k)}
                  className={cn('rounded-lg border px-3 py-2 text-left transition-colors',
                    k === active ? 'border-accent-ink/60 bg-raised' : 'border-line hover:border-line-strong')}>
                  <span className="block text-sm text-ink">{t(`landing.stack.layers.${k}.name`)}</span>
                  <span className="block truncate font-mono text-[11px] text-ink-3">{t(`landing.stack.layers.${k}.sub`)}</span>
                </button>
              ))}
            </div>
            <div role="tabpanel" id="stack-panel" aria-labelledby={`stack-tab-${active}`} className="mt-4 rounded-2xl border border-line-strong bg-card">
              <p className="px-5 pt-4 text-sm leading-[22px] text-ink-2">{t(`landing.stack.layers.${active}.text`)}</p>
              <ul className="mt-4 grid gap-2 border-t border-line px-5 py-4 sm:grid-cols-3">
                {(t(`landing.stack.layers.${active}.facts`, { returnObjects: true }) as string[]).map((f) => (
                  <li key={f} className="flex items-start gap-2 text-[13px] leading-5 text-ink-2">
                    <Check className="mt-0.5 size-4 shrink-0 text-accent-ink" strokeWidth={1.5} />{f}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
        <a href={REPO} rel="noopener noreferrer" className="mt-8 inline-flex items-center gap-2 text-[13px] text-ink-2 hover:text-ink">
          <Code className="size-4" strokeWidth={1.5} />{t('landing.stack.repo')}
        </a>
      </div>
    </section>
  )
}
