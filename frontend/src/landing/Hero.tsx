// Hero: başlık + iki eylem, altında panelin kendisi (kodla çizilmiş, örnek Defterix verisi).
// Pencere eğik başlar, sayfa kaydıkça düzleşir (index.css .hero-window, sadece CSS).
import { ArrowDown, ArrowRight, BookOpen, Bot, Inbox, LayoutDashboard, ShieldCheck } from 'lucide-react'
import { useEffect, useRef, useState, type RefObject } from 'react'
import { useTranslation } from 'react-i18next'
import { cn } from '../ui'
import { SOURCE, TRACE } from './data'
import { LOGIN } from './links'

type Row = [id: number, subject: string, plan: string, status: 'OPEN' | 'IN_PROGRESS' | 'WAITING' | 'RESOLVED']
const ROWS: Row[] = [
  [281, 'E-fatura gönderimi başarısız', 'Kurumsal', 'IN_PROGRESS'],
  [280, 'Faturadaki tutar yanlış', 'Başlangıç', 'WAITING'],
  [279, 'Banka hareketleri gelmiyor', 'Pro', 'OPEN'],
  [278, 'Şifremi sıfırlayamıyorum', 'Başlangıç', 'RESOLVED'],
  [277, 'Fatura limiti doldu uyarısı', 'Başlangıç', 'RESOLVED'],
]
const STATUS_DOT: Record<Row[3], string> = {
  OPEN: 'bg-wait', IN_PROGRESS: 'bg-accent-ink', WAITING: 'bg-ink-3', RESOLVED: 'bg-ok',
}

export function Hero() {
  const { t } = useTranslation()
  const stage = useRef<HTMLDivElement>(null)
  const step = useLoop(stage)
  return (
    <section className="relative overflow-hidden px-6 pt-12 pb-8 md:pt-16">
      <div className="mx-auto max-w-[880px] text-center">
        <p className="hero-in font-mono text-xs text-ink-3">{t('landing.eyebrow')}</p>
        <h1 className="hero-in mt-4 text-[40px] [animation-delay:100ms] leading-[1.06] font-medium tracking-[-0.025em] text-balance sm:text-[56px]">{t('landing.title')}</h1>
        <p className="hero-in mx-auto mt-5 max-w-[40rem] [animation-delay:200ms] text-lg leading-7 text-pretty text-ink-2">{t('landing.subtitle')}</p>
        <div className="hero-in mt-8 flex flex-wrap items-center justify-center gap-3 [animation-delay:300ms]">
          <a href={LOGIN} className="inline-flex h-11 items-center gap-2 rounded-lg bg-ink px-5 text-sm font-medium text-page transition-colors duration-150 hover:bg-ink/85">
            {t('landing.login')}<ArrowRight className="size-4" strokeWidth={1.5} />
          </a>
          <a href="#how" className="inline-flex h-11 items-center gap-2 rounded-lg px-4 text-sm text-ink-2 transition-colors duration-150 hover:bg-raised hover:text-ink">
            {t('landing.navHow')}<ArrowDown className="size-4" strokeWidth={1.5} />
          </a>
        </div>
      </div>
      {/* Canlı şerit pencereyle aynı adımı söyler; pencere ekranın altından taşar: sayfa kaydırmaya çağırır. */}
      <div ref={stage} className="hero-in mx-auto mt-12 max-w-[1200px] [animation-delay:450ms]">
        <LiveReadout step={step} />
        <div className="hero-stage mt-3">
          <PanelWindow step={step} />
        </div>
      </div>
    </section>
  )
}

// Canlı akış: #282 düşer → görev izi dolar → taslak → işlem fişi → insan onayı (mühür) → durum değişir.
// Ajan talebi kendisi kapatmaz; son adım her zaman insanın onayı. Ekranda değilken durur; hareket azaltma
// tercihinde ya da IntersectionObserver yoksa son hali hareketsiz gösterilir.
const DURATIONS = [700, 1100, 1200, 1200, 1700, 1500, 3200] // adım başına ms (~10,5 sn tur)
const LAST = DURATIONS.length - 1

function useLoop(ref: RefObject<HTMLElement | null>) {
  const [step, setStep] = useState(LAST)
  useEffect(() => {
    const el = ref.current
    if (!el || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches || !('IntersectionObserver' in window)) return
    let timer = 0
    let s = 0
    let running = false
    const tick = () => {
      setStep(s)
      timer = window.setTimeout(() => { s = (s + 1) % DURATIONS.length; tick() }, DURATIONS[s])
    }
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting && !running) { running = true; tick() }
      else if (!e.isIntersecting && running) { running = false; window.clearTimeout(timer) }
    })
    io.observe(el)
    return () => { io.disconnect(); window.clearTimeout(timer) }
  }, [ref])
  return step
}

// Pencerenin üstündeki ince şerit: adımın adı + ilerleme. Ekran okuyucuya kapalı (her saniye değişir).
function LiveReadout({ step }: { step: number }) {
  const { t } = useTranslation()
  return (
    <div aria-hidden className="flex items-center gap-4 font-mono text-xs text-ink-3">
      <span className="flex shrink-0 items-center gap-2">
        <span className={cn('size-1.5 rounded-full bg-ok', step < LAST && 'pulse')} />{t('landing.live.label')}
      </span>
      <span className="min-w-0 truncate text-ink-2">{t(`landing.live.steps.${step}`)}</span>
      <span className="ml-auto hidden shrink-0 gap-1 sm:flex">
        {DURATIONS.slice(1).map((_, i) => (
          <span key={i} className={cn('h-1 w-6 rounded-full transition-colors duration-300', step > i ? 'bg-accent-ink' : 'bg-line-strong')} />
        ))}
      </span>
      <span className="shrink-0 tabular">{step}/{LAST}</span>
    </div>
  )
}

function PanelWindow({ step }: { step: number }) {
  const { t } = useTranslation()
  const on = (n: number) => String(step >= n)
  const nav = [
    [LayoutDashboard, t('nav.overview'), false],
    [Inbox, t('nav.tickets'), true],
    [Bot, t('nav.agent'), false],
    [BookOpen, t('nav.articles'), false],
  ] as const
  const liveStatus = step >= LAST ? 'WAITING' : 'OPEN'
  return (
    <div aria-hidden className="hero-window overflow-hidden rounded-t-2xl border border-b-0 border-line-strong bg-card">
      <div className="flex h-10 items-center gap-2 border-b border-line px-4">
        <span className="size-2.5 rounded-full bg-line-strong" /><span className="size-2.5 rounded-full bg-line-strong" /><span className="size-2.5 rounded-full bg-line-strong" />
        <span className="ml-3 font-mono text-xs text-ink-3">{t('landing.preview.window')}</span>
      </div>
      <div className="grid md:grid-cols-[200px_minmax(0,1fr)] lg:grid-cols-[200px_minmax(0,1fr)_380px]">
        <nav className="hidden flex-col gap-0.5 border-r border-line p-3 md:flex">
          {nav.map(([I, label, active]) => (
            <span key={label} className={cn('flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13px]', active ? 'bg-raised text-ink' : 'text-ink-2')}>
              <I className="size-4 text-ink-3" strokeWidth={1.5} />{label}
            </span>
          ))}
        </nav>
        <div className="min-w-0 p-4 pb-16 md:p-5">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="text-left text-xs text-ink-3">
                <th className="h-8 pr-3 font-normal">{t('landing.preview.cols.id')}</th>
                <th className="h-8 pr-3 font-normal">{t('landing.preview.cols.subject')}</th>
                <th className="hidden h-8 pr-3 font-normal sm:table-cell">{t('landing.preview.cols.plan')}</th>
                <th className="h-8 font-normal">{t('landing.preview.cols.status')}</th>
              </tr>
            </thead>
            <tbody>
              <tr data-on={on(1)} className="live-in border-t border-line bg-raised/60">
                <td className="h-11 pr-3 font-mono text-xs text-ink-3 tabular">#282</td>
                <td className="h-11 pr-3">
                  <span className="line-clamp-1">Ödeme yaptım ama hesap kısıtlı <span className="ml-1.5 rounded bg-accent-soft px-1.5 py-0.5 font-mono text-[11px] text-accent-ink">Form</span></span>
                </td>
                <td className="hidden h-11 pr-3 text-ink-2 sm:table-cell">Pro</td>
                <td className="h-11 whitespace-nowrap text-ink-2">
                  <span className={cn('mr-2 inline-block size-1.5 rounded-full align-middle transition-colors duration-300', STATUS_DOT[liveStatus])} />{t(`status.${liveStatus}`)}
                </td>
              </tr>
              {ROWS.map(([id, subject, plan, status]) => (
                <tr key={id} className="border-t border-line">
                  <td className="h-11 pr-3 font-mono text-xs text-ink-3 tabular">#{id}</td>
                  <td className="h-11 pr-3"><span className="line-clamp-1">{subject}</span></td>
                  <td className="hidden h-11 pr-3 text-ink-2 sm:table-cell">{plan}</td>
                  <td className="h-11 whitespace-nowrap text-ink-2">
                    <span className={cn('mr-2 inline-block size-1.5 rounded-full align-middle', STATUS_DOT[status])} />{t(`status.${status}`)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <aside className="hidden border-l border-line bg-page/40 p-5 lg:block">
          <div data-on={on(2)} className="live-in">
            <p className="text-xs text-ink-3">{t('run.trace')}</p>
            <p className="mt-1 text-[13px] leading-5">{t('landing.preview.task')}</p>
          </div>
          <ol className="mt-4">
            {TRACE.map(([tool, , time], i) => {
              const shown = step >= 2 + Math.floor(i / 2)
              const done = step >= 4 || (step >= 3 && i < 2)
              return (
                <li key={tool} data-on={String(shown)} className="live-in relative flex gap-3 pb-3 last:pb-0">
                  {i < TRACE.length - 1 && <span className="absolute top-4 bottom-0 left-[3.5px] w-px bg-line-strong" />}
                  <span className={cn('mt-1.5 size-2 shrink-0 rounded-full transition-colors duration-300', done ? 'bg-ok' : 'pulse bg-accent-ink')} />
                  <span className="flex flex-1 justify-between gap-3 font-mono text-xs">
                    <span>{tool}</span><span className="text-ink-3">{done ? time : '…'}</span>
                  </span>
                </li>
              )
            })}
          </ol>
          {/* Taslak ve işlem fişi aynı yuvada: fiş açılınca taslağın yerini alır. */}
          <div className="live-slot mt-5">
            <div data-on={String(step === 4)} className="live-in rounded-lg border border-line bg-card p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs text-ink-3">{t('landing.preview.draft')}</span>
                <span className="inline-flex items-center gap-1 text-xs text-ok"><ShieldCheck className="size-3.5" strokeWidth={1.5} />{t('review.PASSED')}</span>
              </div>
              <p className="mt-2 text-[13px] leading-5 text-ink-2">
                Ödemeniz alındığında kısıtlama genellikle birkaç dakikada kendiliğinden kalkar. Kalkmadığı için ödeme dekontunuzu bu talebe ekler misiniz? <span className="source">{SOURCE}</span>
              </p>
            </div>
            <div data-on={on(5)} className="live-in receipt-wrap">
              <div className="receipt px-4 pt-3 pb-5">
                <div className="flex items-baseline justify-between">
                  <span className="font-mono text-xs">{t('run.receipt')}</span>
                  <span className="font-mono text-[11px] text-ink-3">#282</span>
                </div>
                <div className="receipt-rule my-2.5" />
                <p className="flex flex-wrap items-center gap-2 font-mono text-xs">
                  <span className="text-ink-3 line-through">{t('status.OPEN')}</span>→
                  <span className="rounded bg-accent-soft px-1.5 py-0.5 text-accent-ink">{t('status.WAITING')}</span>
                </p>
                <div className="mt-3 flex min-h-12 items-end justify-between gap-3">
                  <span className={cn('text-xs', step >= LAST ? 'text-ok' : 'text-wait')}>{step >= LAST ? t('status.APPROVED') : t('status.WAITING_APPROVAL')}</span>
                  <span data-on={on(LAST)} className="live-stamp stamp text-ok">{t('stamp.APPROVED')}</span>
                </div>
              </div>
            </div>
          </div>
        </aside>
      </div>
    </div>
  )
}
