// "Nasıl çalışır": bölüm ekrana yapışır, kaydırdıkça dört kart sırayla öne gelir (masaüstü).
// Dar ekranda kartlar alt alta durur. Kartlardaki veri ürünün gerçek #282 vakası (eval/data/agent_cases.json).
import { Check } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { cn } from '../ui'
import { SOURCE, TRACE } from './data'
import { useScrollProgress } from './useScrollProgress'

const STEPS = ['ticket', 'trace', 'draft', 'receipt'] as const

export function Pipeline() {
  const { t } = useTranslation()
  const [step, setStep] = useState(0)
  const ref = useScrollProgress<HTMLElement>((p, el) => {
    el.style.setProperty('--p', String(p))
    setStep(Math.min(STEPS.length - 1, Math.floor(p * STEPS.length)))
  })
  const goTo = (i: number) => {
    const el = ref.current
    if (!el) return
    const total = el.offsetHeight - window.innerHeight
    window.scrollTo({ top: el.offsetTop + total * ((i + 0.5) / STEPS.length), behavior: 'smooth' })
  }
  return (
    <section id="how" ref={ref} className="pipeline relative scroll-mt-16 px-6 md:h-[320vh]">
      <div className="mx-auto max-w-[1200px] py-20 md:sticky md:top-0 md:flex md:h-dvh md:flex-col md:justify-center md:py-12">
        <h2 className="text-[28px] leading-9 tracking-[-0.015em] md:text-[36px] md:leading-[44px]">{t('landing.how.title')}</h2>
        <p className="mt-3 max-w-[40rem] text-base leading-6 text-ink-2">{t('landing.how.lead')}</p>
        <div className="mt-10 grid gap-8 md:grid-cols-[260px_minmax(0,1fr)] md:gap-12">
          <ol className="relative hidden md:block">
            <span className="absolute top-0 bottom-0 left-0 w-px bg-line-strong" />
            <span className="rail-fill absolute top-0 bottom-0 left-0 w-px bg-ink" />
            {STEPS.map((k, i) => (
              <li key={k}>
                <button type="button" onClick={() => goTo(i)} aria-current={i === step ? 'step' : undefined}
                  className={cn('block w-full py-3 pl-5 text-left transition-colors duration-200', i === step ? 'text-ink' : 'text-ink-3 hover:text-ink-2')}>
                  <span className="block font-mono text-xs">0{i + 1}</span>
                  <span className="mt-0.5 block text-[15px]">{t(`landing.how.steps.${k}.label`)}</span>
                  <span className={cn('mt-1 block text-[13px] leading-5 text-ink-2 transition-opacity duration-200', i === step ? 'opacity-100' : 'opacity-0')}>{t(`landing.how.steps.${k}.text`)}</span>
                </button>
              </li>
            ))}
          </ol>
          <div className="step-stack grid gap-4 md:min-h-[420px]">
            {STEPS.map((k, i) => (
              <article key={k} data-state={i === step ? 'active' : i < step ? 'past' : 'next'} data-depth={Math.min(2, step - i)}
                className="step-card rounded-2xl border border-line-strong bg-card p-6 md:p-7">
                <p className="mb-4 font-mono text-xs text-ink-3 md:hidden">0{i + 1} · {t(`landing.how.steps.${k}.label`)}</p>
                {k === 'ticket' && <TicketCard />}
                {k === 'trace' && <TraceCard />}
                {k === 'draft' && <DraftCard />}
                {k === 'receipt' && <ReceiptCard />}
              </article>
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}

function TicketCard() {
  const { t } = useTranslation()
  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-xs text-ink-3">
        <span>#282</span><span>Pro</span><span className="text-wait">{t('priority.HIGH')}</span><span>{t('landing.how.channel')}</span>
      </div>
      <h3 className="mt-3 text-xl leading-7">Ödeme yaptım ama hesap kısıtlı</h3>
      <p className="mt-3 text-[15px] leading-6 text-ink-2">
        Dün 449 TL ödeme yaptım, banka hesabımdan çıktı. Ancak panelde hâlâ 'ödeme bekleniyor' uyarısı var ve fatura kesemiyorum.
      </p>
      <p className="mt-5 border-t border-line pt-4 font-mono text-xs leading-5 break-all text-ink-3">
        {'<<veri:talep:7f3a>>'} Dün 449 TL ödeme yaptım… {'<</veri:7f3a>>'}
      </p>
    </div>
  )
}

function TraceCard() {
  const { t } = useTranslation()
  return (
    <div>
      <p className="text-xs text-ink-3">{t('run.trace')}</p>
      <ol className="mt-4 space-y-2">
        {TRACE.map(([tool, arg, time]) => (
          <li key={tool} className="flex items-baseline justify-between gap-4 rounded-lg bg-raised px-3 py-2.5 font-mono text-[13px]">
            <span className="min-w-0">{tool}<span className="ml-2 break-all text-ink-3">{arg}</span></span>
            <span className="shrink-0 text-xs text-ink-3">{time}</span>
          </li>
        ))}
      </ol>
      <p className="mt-4 text-[13px] text-ink-2">search_docs {t('landing.how.result')}: <span className="source">{SOURCE}</span></p>
    </div>
  )
}

function DraftCard() {
  const { t } = useTranslation()
  return (
    <div>
      <p className="text-xs text-ink-3">{t('landing.preview.draft')}</p>
      <p className="mt-3 text-[15px] leading-6">
        Merhaba, ödemeniz alındığında kısıtlama genellikle birkaç dakika içinde kendiliğinden kalkar. Sizde kalkmadığı için ödeme dekontunuzu bu talebe ekler misiniz? Ekibimiz ödemeyi kontrol edip kısıtlamayı elle kaldırabilir. <span className="source">{SOURCE}</span>
      </p>
      <ul className="mt-5 space-y-2 border-t border-line pt-4 text-[13px] text-ink-2">
        {(['source', 'claims', 'lure'] as const).map((k) => (
          <li key={k} className="flex items-center gap-2"><Check className="size-4 text-ok" strokeWidth={1.5} />{t(`landing.how.checks.${k}`)}</li>
        ))}
        <li className="flex items-center gap-2"><Check className="size-4 text-ok" strokeWidth={1.5} />{t('review.PASSED')}</li>
      </ul>
    </div>
  )
}

function ReceiptCard() {
  const { t } = useTranslation()
  const [approved, setApproved] = useState(false)
  return (
    <div className="receipt-wrap mx-auto max-w-[420px]">
      <div className="receipt px-6 pt-5 pb-7">
        <div className="flex items-baseline justify-between">
          <span className="font-mono text-[13px]">{t('run.receipt')}</span>
          <span className="font-mono text-xs text-ink-3">No 7F3A21C0</span>
        </div>
        <div className="receipt-rule my-4" />
        <p className="text-[15px] font-medium">Talep #282 · {t('landing.preview.cols.status')}</p>
        <p className="mt-1.5 flex flex-wrap items-center gap-2 font-mono text-xs">
          <span className="text-ink-3 line-through">{t('status.OPEN')}</span>→
          <span className="rounded bg-accent-soft px-1.5 py-0.5 text-accent-ink">{t('status.WAITING')}</span>
        </p>
        <p className="mt-3 text-[13px] leading-5 text-ink-2">Gerekçe: müşteriden ödeme dekontu istendi. <span className="source">{SOURCE}</span></p>
        <div className="mt-5 flex min-h-14 items-end justify-between gap-3">
          <p className="font-mono text-[11px] leading-4 text-ink-3">onay@example.com</p>
          {approved
            ? <span className="stamp text-ok">{t('stamp.APPROVED')}<small>23.12.2026</small></span>
            : <button type="button" onClick={() => setApproved(true)} className="inline-flex h-9 items-center rounded-lg bg-accent px-4 text-sm font-medium text-white transition-colors duration-150 hover:bg-accent-hover">{t('landing.how.approve')}</button>}
        </div>
      </div>
    </div>
  )
}
