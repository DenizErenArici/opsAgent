// Güvenlik katmanları (talebin yolu), widget, webhook zaman çizelgesi.
import { BookCheck, Check, ClipboardList, Eye, Layers, MessageSquare, ScanSearch, Search, ShieldCheck, UserCheck, X } from 'lucide-react'
import type { ComponentType, ReactNode } from 'react'
import { useState } from 'react'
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

// Talebin yolu (scrolltide "drawn path" deseni): bölüm ekrana yapışır, kaydırdıkça yedi durağı birleştiren
// yol kendini çizer, #282'yi temsil eden nokta duraktan durağa gider; altta geçilen katmanın kartı durur.
// Dar ekranda / hareket azaltılmışsa yol gizli, kartlar alt alta (index.css .trust-*, aynı sorgu).
const DRIVEN = '(min-width: 768px) and (min-height: 640px) and (prefers-reduced-motion: no-preference)'
const WINDOW = [0.06, 0.92] // başta ve sonda biraz kaydırma payı: bölüme girip çıkarken yol durur
const LAST = TRUST.length - 1
// Duraklar yedi eşit sütunun ortasında (alttaki düğmelerle hizalı), iniş çıkışlı.
const NODES = TRUST.map((_, i) => [((i + 0.5) * 1200) / TRUST.length, i % 2 ? 96 : 32] as const)
const LEGS = NODES.slice(1).map(([x, y], i) => {
  const [x0, y0] = NODES[i]
  const mid = (x - x0) / 2
  return `M${x0} ${y0} C${x0 + mid} ${y0} ${x - mid} ${y} ${x} ${y}`
})
const driven = () => window.matchMedia?.(DRIVEN).matches ?? false
const easeOut = (k: number) => 1 - (1 - k) ** 3

export function Trust() {
  const { t } = useTranslation()
  const [step, setStep] = useState(0)
  const ref = useScrollProgress<HTMLElement>((p, el) => {
    if (!driven()) return
    const u = Math.min(1, Math.max(0, (p - WINDOW[0]) / (WINDOW[1] - WINDOW[0]))) * LAST
    const legs = el.querySelectorAll<SVGPathElement>('.trust-leg')
    legs.forEach((leg, i) => {
      const k = easeOut(Math.min(1, Math.max(0, u - i))) // her bacak kendi diliminde çizilir
      leg.style.strokeDashoffset = String(1 - k)
      if (i === Math.min(LAST - 1, Math.floor(u)) && leg.getTotalLength) {
        const pt = leg.getPointAtLength(leg.getTotalLength() * k)
        el.querySelector('.trust-rider')?.setAttribute('transform', `translate(${pt.x} ${pt.y})`)
      }
    })
    // Etkin durak = noktanın vardığı durak: kolaylaştırma yüzünden nokta bacağın ~%20'sinde yarıyı geçer.
    setStep(Math.min(LAST, Math.floor(u + 0.8)))
  })
  const goTo = (i: number) => {
    const el = ref.current
    if (!el) return
    const p = WINDOW[0] + (WINDOW[1] - WINDOW[0]) * (Math.max(0, i - 0.4) / LAST)
    window.scrollTo({ top: el.offsetTop + (el.offsetHeight - window.innerHeight) * p, behavior: 'smooth' })
  }
  return (
    <section id="trust" ref={ref} className="trust-stage scroll-mt-16 border-t border-line px-6">
      <div className="trust-pin mx-auto max-w-[1200px]">
        <Heading title={t('landing.trust.title')} lead={t('landing.trust.lead')} />
        <p className="trust-labels mt-8 text-right font-mono text-xs text-ink-3 tabular" aria-hidden>
          #282 · {t('landing.trust.readout', { n: step + 1, total: TRUST.length })}
        </p>
        <div className="trust-route mt-2" aria-hidden>
          <svg viewBox="0 0 1200 128" className="h-auto w-full overflow-visible">
            <g fill="none" strokeWidth="1.5" strokeDasharray="3 6" className="trust-ghost">
              {LEGS.map((d) => <path key={d} d={d} />)}
            </g>
            <g fill="none" strokeWidth="2" strokeLinecap="round">
              {LEGS.map((d) => <path key={d} d={d} pathLength={1} strokeDasharray="1 1" strokeDashoffset="1" className="trust-leg" />)}
            </g>
            {NODES.map(([x, y], i) => <circle key={i} cx={x} cy={y} r="7" data-on={i <= step} className="trust-node" />)}
            <g className="trust-rider" transform={`translate(${NODES[0][0]} ${NODES[0][1]})`}>
              <circle r="14" className="trust-halo" /><circle r="4.5" className="trust-core" />
            </g>
          </svg>
        </div>
        <ol className="trust-labels mt-2 grid-cols-7">
          {TRUST.map(([k], i) => (
            <li key={k} className="text-center">
              <button type="button" onClick={() => goTo(i)} aria-current={i === step ? 'step' : undefined}
                className={cn('px-1 text-[13px] leading-5 transition-colors duration-200', i === step ? 'text-ink' : 'text-ink-3 hover:text-ink-2')}>
                <span className="block font-mono text-xs">0{i + 1}</span>{t(`landing.trust.${k}.title`)}
              </button>
            </li>
          ))}
        </ol>
        <ul className="trust-cards mt-6">
          {TRUST.map(([k, I], i) => (
            <li key={k} data-active={i === step} className="trust-card grid gap-6 border-t border-line py-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] md:gap-12">
              <div>
                <div className="flex items-center gap-3">
                  <I className="size-5 text-ink-3" strokeWidth={1.5} />
                  <span className="font-mono text-xs text-ink-3 tabular">0{i + 1} / 0{TRUST.length}</span>
                </div>
                <h3 className="mt-4 text-[22px] leading-8">{t(`landing.trust.${k}.title`)}</h3>
                <p className="mt-2 max-w-[34rem] text-[15px] leading-6 text-ink-2">{t(`landing.trust.${k}.text`)}</p>
              </div>
              <div className="self-center overflow-hidden rounded-xl border border-line-strong bg-card">
                <p className="flex items-center gap-2 border-b border-line px-4 py-2.5 font-mono text-xs text-ink-3">
                  <span className="size-1.5 rounded-full bg-accent-ink" />#282 · {k}
                </p>
                <div className="p-4">{k === 'pii' ? <PiiSample /> : <TrustSample k={k} />}</div>
              </div>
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
