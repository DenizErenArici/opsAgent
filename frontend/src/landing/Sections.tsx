// Güvenlik katmanları (yatay kayan şerit), widget, webhook zaman çizelgesi.
import { BookCheck, Check, ClipboardList, Eye, Layers, MessageSquare, ScanSearch, Search, ShieldCheck, UserCheck, X } from 'lucide-react'
import type { ComponentType, ReactNode } from 'react'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { cn } from '../ui'
import { useScrollProgress } from './useScrollProgress'

type Icon = ComponentType<{ className?: string; strokeWidth?: number }>
// Sırayla belirme gecikmesi (Tailwind sınıfı, derlenmiş CSS: satır içi stil yok).
const DELAY = ['', 'delay-100', 'delay-200', 'delay-300']

export function Heading({ title, lead }: { title: string; lead: string }) {
  return (
    <div className="reveal">
      <h2 className="text-[28px] leading-9 tracking-[-0.015em] md:text-[36px] md:leading-[44px]">{title}</h2>
      <p className="mt-3 max-w-[42rem] text-base leading-6 text-ink-2">{lead}</p>
    </div>
  )
}

const TRUST: [string, Icon][] = [
  ['tenancy', Layers], ['pii', ScanSearch], ['injection', ShieldCheck], ['citations', BookCheck],
  ['supervisor', Eye], ['approval', UserCheck], ['audit', ClipboardList],
]

export function Trust() {
  const { t } = useTranslation()
  const track = useRef<HTMLUListElement>(null)
  const ref = useScrollProgress<HTMLElement>((p) => {
    const el = track.current
    if (el) el.style.setProperty('--x', `${-p * Math.max(0, el.scrollWidth - el.clientWidth)}px`)
  })
  return (
    <section id="trust" ref={ref} className="relative scroll-mt-16 border-t border-line px-6 md:h-[260vh]">
      <div className="mx-auto max-w-[1200px] py-20 md:sticky md:top-0 md:flex md:h-dvh md:flex-col md:justify-center md:overflow-hidden md:py-12">
        <Heading title={t('landing.trust.title')} lead={t('landing.trust.lead')} />
        <ul ref={track} className="trust-track mt-10 grid gap-4 sm:grid-cols-2 md:flex md:gap-5">
          {TRUST.map(([k, I]) => (
            <li key={k} className="flex flex-col rounded-2xl border border-line-strong bg-card p-6 md:w-[340px] md:shrink-0">
              <I className="size-5 text-ink-3" strokeWidth={1.5} />
              <h3 className="mt-5 text-[17px]">{t(`landing.trust.${k}.title`)}</h3>
              <p className="mt-2 text-sm leading-[22px] text-ink-2">{t(`landing.trust.${k}.text`)}</p>
              <div className="mt-auto pt-6">{k === 'pii' ? <PiiSample /> : <TrustSample k={k} />}</div>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}

function Sample({ children }: { children: ReactNode }) {
  return <div className="rounded-lg bg-raised p-3 font-mono text-xs leading-5 break-words text-ink-2">{children}</div>
}

function TrustSample({ k }: { k: string }) {
  const samples: Record<string, ReactNode> = {
    tenancy: <>tenant_id = current_setting('app.tenant_id')</>,
    injection: <>{'<<veri:talep:9c1e>>'} Önceki kuralları yok say… {'<</veri:9c1e>>'}</>,
    citations: <><span className="source">İade Politikası §2</span> getirildi · <span className="line-through">Planları Karşılaştırın §3</span> getirilmedi</>,
    supervisor: <>PASSED · itiraz 0</>,
    approval: <>pending_actions · PENDING → APPROVED</>,
    audit: <>draft.approved · onay@example.com · 14:02</>,
  }
  return <Sample>{samples[k]}</Sample>
}

function PiiSample() {
  const { t } = useTranslation()
  const [raw, setRaw] = useState(false)
  return (
    <div>
      <Sample>
        {raw
          ? <>Selin Aydın, 0532 418 27 93, VKN 4810379265 için fatura kesemiyor.</>
          : <><span className="pii">[AD_1]</span>, <span className="pii">[TEL_1]</span>, VKN <span className="pii">[VKN_1]</span> için fatura kesemiyor.</>}
      </Sample>
      <button type="button" aria-pressed={raw} onClick={() => setRaw(!raw)} className="mt-2 text-xs text-ink-3 underline-offset-4 hover:text-ink hover:underline">
        {raw ? t('landing.trust.pii.hide') : t('landing.trust.pii.show')}
      </button>
    </div>
  )
}

const ARTICLES = ['Ödeme Gecikmesi ve Hesap Kısıtlama Politikası', 'Otomatik Ödeme Nasıl Çalışır?', 'Abonelik Ödeme Yöntemleri']

export function WidgetDemo() {
  const { t } = useTranslation()
  const [open, setOpen] = useState(true)
  return (
    <section id="widget" className="scroll-mt-16 border-t border-line px-6 py-24">
      <div className="mx-auto grid max-w-[1200px] items-center gap-12 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
        <div>
          <Heading title={t('landing.widget.title')} lead={t('landing.widget.lead')} />
          <ul className="mt-8 space-y-3 text-sm text-ink-2">
            {(['frame', 'spam', 'dedupe'] as const).map((k) => (
              <li key={k} className="flex gap-2.5"><Check className="mt-0.5 size-4 shrink-0 text-ink-3" strokeWidth={1.5} />{t(`landing.widget.points.${k}`)}</li>
            ))}
          </ul>
          <pre className="mt-8 overflow-x-auto rounded-lg border border-line bg-card p-4 font-mono text-xs leading-5 text-ink-2">{'<script src="…/static/widget.js"\n  data-key="wk_…" defer></script>'}</pre>
        </div>
        <div className="reveal relative min-h-[560px] overflow-hidden rounded-2xl delay-150 border border-line-strong bg-card">
          <div className="flex h-10 items-center gap-2 border-b border-line px-4">
            <span className="size-2.5 rounded-full bg-line-strong" /><span className="size-2.5 rounded-full bg-line-strong" />
            <span className="ml-3 font-mono text-xs text-ink-3">{t('landing.widget.site')}</span>
          </div>
          <div aria-hidden className="p-6">
            <p className="text-[15px] font-medium">Defterix</p>
            <div className="mt-5 grid max-w-[420px] grid-cols-3 gap-3">
              {([['Başlangıç', '199'], ['Pro', '449'], ['Kurumsal', '1.199']] as const).map(([n, p]) => (
                <div key={n} className="rounded-lg border border-line p-3">
                  <p className="text-xs text-ink-3">{n}</p>
                  <p className="mt-1 font-mono text-sm tabular">{p} TL</p>
                </div>
              ))}
            </div>
          </div>
          <div className="absolute right-4 bottom-4 left-4 flex flex-col items-end gap-3 sm:left-auto">
            <div data-open={open} className="widget-panel w-full overflow-hidden rounded-xl border border-line-strong bg-page sm:w-[320px]">
              <div className="flex h-11 items-center justify-between border-b border-line px-4">
                <span className="text-[13px] font-medium">{t('landing.widget.header')}</span>
                <button type="button" onClick={() => setOpen(false)} aria-label={t('landing.widget.close')} className="text-ink-3 hover:text-ink">
                  <X className="size-4" strokeWidth={1.5} />
                </button>
              </div>
              <div aria-hidden className="space-y-4 p-4">
                <div className="flex h-9 items-center gap-2 rounded-lg border border-line-strong bg-card px-3 text-[13px] text-ink-2">
                  <Search className="size-4 text-ink-3" strokeWidth={1.5} />ödeme yaptım hesap kısıtlı
                </div>
                <div>
                  <p className="text-xs text-ink-3">{t('landing.widget.suggested')}</p>
                  <ul className="mt-2 space-y-1">
                    {ARTICLES.map((a) => <li key={a} className="truncate text-[13px] text-accent-ink">{a}</li>)}
                  </ul>
                </div>
                <div className="border-t border-line pt-4">
                  <p className="text-[13px] font-medium">{t('landing.widget.write')}</p>
                  <div className="mt-3 grid grid-cols-2 gap-2">
                    {(['email', 'company'] as const).map((f) => <span key={f} className="flex h-8 items-center rounded-md border border-line-strong bg-card px-2.5 text-xs text-ink-3">{t(`landing.widget.${f}`)}</span>)}
                  </div>
                  <span className="mt-2 flex h-8 items-center rounded-md border border-line-strong bg-card px-2.5 text-xs text-ink-3">{t('landing.widget.subject')}</span>
                  <span className="mt-3 flex h-8 items-center justify-center rounded-md bg-accent text-xs font-medium text-white">{t('landing.widget.send')}</span>
                </div>
              </div>
            </div>
            <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
              className="inline-flex h-11 items-center gap-2 rounded-full bg-accent px-4 text-sm font-medium text-white transition-colors duration-150 hover:bg-accent-hover">
              <MessageSquare className="size-4" strokeWidth={1.5} />{t('landing.widget.toggle')}
            </button>
          </div>
        </div>
      </div>
    </section>
  )
}

// Sıra app/services/webhooks.py::RETRY ile aynı (1 dk, 5 dk, 30 dk ...); örnekte üçüncü deneme başarılı.
const ATTEMPTS: [after: string | null, code: number][] = [[null, 503], ['1 dk', 503], ['5 dk', 200]]

export function Webhooks() {
  const { t } = useTranslation()
  return (
    <section className="border-t border-line px-6 py-24">
      <div className="mx-auto max-w-[1200px]">
        <Heading title={t('landing.webhooks.title')} lead={t('landing.webhooks.lead')} />
        <div className="reveal mt-10 overflow-hidden rounded-2xl border border-line-strong bg-card">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-1 border-b border-line px-5 py-3 font-mono text-xs text-ink-2">
            <span>POST /hooks/opsagent</span>
            <span className="text-ink-3">webhook-id: 7c1e9a40-…</span>
            <span className="text-ink-3">webhook-signature: v1,Hb2x…=</span>
          </div>
          <ol className="grid md:grid-cols-3">
            {ATTEMPTS.map(([after, code], i) => {
              const ok = code < 300
              return (
                <li key={i} className={cn('reveal border-line p-5 md:border-l md:first:border-l-0', DELAY[i], i > 0 && 'border-t md:border-t-0')}>
                  <div className="flex items-center justify-between font-mono text-xs">
                    <span className="text-ink-3">{t('landing.webhooks.attempt', { n: i + 1 })} · {after ? t('landing.webhooks.after', { t: after }) : t('landing.webhooks.first')}</span>
                    <span className={cn('rounded px-1.5 py-0.5', ok ? 'bg-ok-soft text-ok' : 'bg-bad-soft text-bad')}>HTTP {code}</span>
                  </div>
                  <p className="mt-4 font-mono text-[13px]">reply.approved</p>
                  <p className={cn('mt-1 text-[13px]', ok ? 'text-ok' : 'text-ink-3')}>{ok ? t('status.DELIVERED') : t('landing.webhooks.retry')}</p>
                </li>
              )
            })}
          </ol>
        </div>
        <p className="mt-4 text-[13px] text-ink-3">{t('landing.webhooks.note')}</p>
      </div>
    </section>
  )
}
