// Tanıtım sayfası (/, herkese açık). API çağırmaz; ana görsel ürünün kendisi, kodla çizilir
// (görev izi + işlem fişi), uydurma resim yok. Sayılar docs'taki ölçümlerden (DECISIONS #44, #45).
import { ArrowRight, BookCheck, Code, FileSignature, Languages, Layers, ScanSearch, ShieldCheck, UserCheck } from 'lucide-react'
import type { ComponentType, ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { cn } from './ui'

type Icon = ComponentType<{ className?: string; strokeWidth?: number }>

const LOGIN = '/login'
const REPO = 'https://github.com/DenizErenArici/opsAgent'

export default function Landing() {
  const { t, i18n } = useTranslation()
  const switchLang = () => {
    const next = i18n.language === 'tr' ? 'en' : 'tr'
    localStorage.setItem('lang', next)
    void i18n.changeLanguage(next)
  }
  return (
    <div className="min-h-dvh bg-page">
      <header className="sticky top-0 z-10 border-b border-line bg-page/90 backdrop-blur-sm">
        <div className="mx-auto flex h-16 max-w-[1200px] items-center gap-8 px-6">
          <a href="/" className="text-base font-semibold tracking-[-0.01em]">OpsAgent</a>
          <nav aria-label={t('landing.nav')} className="hidden gap-6 text-sm text-ink-2 md:flex">
            <a href="#how" className="hover:text-ink">{t('landing.navHow')}</a>
            <a href="#trust" className="hover:text-ink">{t('landing.navTrust')}</a>
            <a href="#numbers" className="hover:text-ink">{t('landing.navNumbers')}</a>
          </nav>
          <span className="flex-1" />
          <button type="button" onClick={switchLang} className="inline-flex items-center gap-1.5 text-sm text-ink-3 hover:text-ink">
            <Languages className="size-4" strokeWidth={1.5} />{t('nav.language')}
          </button>
          <a href={LOGIN} className="inline-flex h-9 items-center rounded-lg bg-ink px-4 text-sm font-medium text-white transition-colors duration-150 hover:bg-ink/85">
            {t('landing.login')}
          </a>
        </div>
      </header>

      <main>
        <section className="mx-auto grid max-w-[1200px] items-center gap-12 px-6 py-16 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] lg:py-24">
          <div>
            <p className="mb-5 font-mono text-xs text-ink-3">{t('landing.eyebrow')}</p>
            <h1 className="text-[40px] leading-[1.08] font-medium tracking-[-0.02em] text-balance sm:text-[56px]">{t('landing.title')}</h1>
            <p className="mt-6 max-w-[34rem] text-lg leading-7 text-ink-2">{t('landing.subtitle')}</p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <a href={LOGIN} className="inline-flex h-11 items-center gap-2 rounded-lg bg-accent px-5 text-sm font-medium text-white transition-colors duration-150 hover:bg-accent-hover">
                {t('landing.login')}<ArrowRight className="size-4" strokeWidth={1.5} />
              </a>
              <a href="#how" className="inline-flex h-11 items-center rounded-lg px-4 text-sm text-ink-2 hover:bg-raised hover:text-ink">{t('landing.navHow')}</a>
            </div>
          </div>
          <HeroPreview />
        </section>

        <Section id="how" title={t('landing.howTitle')} lead={t('landing.howLead')}>
          <ol className="grid gap-px overflow-hidden rounded-xl border border-line bg-line md:grid-cols-4">
            {(['read', 'cite', 'propose', 'sign'] as const).map((k, i) => (
              <li key={k} className="bg-card p-6">
                <p className="font-mono text-xs text-ink-3">0{i + 1}</p>
                <h3 className="mt-3 text-base">{t(`landing.how.${k}.title`)}</h3>
                <p className="mt-2 text-sm leading-[22px] text-ink-2">{t(`landing.how.${k}.text`)}</p>
              </li>
            ))}
          </ol>
        </Section>

        <Section id="trust" title={t('landing.trustTitle')} lead={t('landing.trustLead')}>
          <ul className="grid gap-x-10 gap-y-8 md:grid-cols-2 lg:grid-cols-3">
            {([
              ['tenancy', Layers], ['pii', ScanSearch], ['injection', ShieldCheck],
              ['citations', BookCheck], ['approval', UserCheck], ['audit', FileSignature],
            ] as [string, Icon][]).map(([k, I]) => (
              <li key={k} className="flex gap-4">
                <I className="mt-0.5 size-5 shrink-0 text-ink-3" strokeWidth={1.5} />
                <div>
                  <h3 className="text-[15px]">{t(`landing.trust.${k}.title`)}</h3>
                  <p className="mt-1 text-sm leading-[22px] text-ink-2">{t(`landing.trust.${k}.text`)}</p>
                </div>
              </li>
            ))}
          </ul>
        </Section>

        <Section id="numbers" title={t('landing.numbersTitle')} lead={t('landing.numbersLead')}>
          <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {(['source', 'task', 'scale', 'search'] as const).map((k) => (
              <div key={k} className="rounded-xl border border-line bg-card p-6">
                <dt className="text-[13px] text-ink-2">{t(`landing.numbers.${k}.label`)}</dt>
                <dd className="mt-3 text-[40px] leading-none font-medium tracking-[-0.02em] tabular">{t(`landing.numbers.${k}.value`)}</dd>
                <dd className="mt-3 text-xs leading-5 text-ink-3">{t(`landing.numbers.${k}.note`)}</dd>
              </div>
            ))}
          </dl>
        </Section>

        <section className="mx-auto max-w-[1200px] px-6 pb-24">
          <div className="flex flex-col items-start justify-between gap-6 rounded-2xl bg-ink px-8 py-10 text-white md:flex-row md:items-center">
            <div>
              <h2 className="text-2xl leading-8">{t('landing.ctaTitle')}</h2>
              <p className="mt-2 text-sm text-white/70">{t('landing.ctaText')}</p>
            </div>
            <a href={LOGIN} className="inline-flex h-11 shrink-0 items-center gap-2 rounded-lg bg-white px-5 text-sm font-medium text-ink transition-colors duration-150 hover:bg-white/90">
              {t('landing.login')}<ArrowRight className="size-4" strokeWidth={1.5} />
            </a>
          </div>
        </section>
      </main>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-4 px-6 py-8 text-[13px] text-ink-3">
          <span>OpsAgent · {t('landing.footer')}</span>
          <a href={REPO} className="inline-flex items-center gap-1.5 hover:text-ink" rel="noopener noreferrer">
            <Code className="size-4" strokeWidth={1.5} />{t('landing.source')}
          </a>
        </div>
      </footer>
    </div>
  )
}

function Section({ id, title, lead, children }: { id: string; title: string; lead: string; children: ReactNode }) {
  return (
    <section id={id} className="mx-auto max-w-[1200px] scroll-mt-20 px-6 py-16">
      <h2 className="text-[28px] leading-9 tracking-[-0.01em]">{title}</h2>
      <p className="mt-3 mb-10 max-w-[40rem] text-base leading-6 text-ink-2">{lead}</p>
      {children}
    </section>
  )
}

// Ana görsel: panelin gerçek iki parçası (görev izi, işlem fişi) örnek veriyle.
function HeroPreview() {
  const { t } = useTranslation()
  const steps: [string, string, string, string?][] = [
    ['get_ticket', 'ticket_id=99999', '0,4 sn'],
    ['search_docs', 'fatura tutarı farklı', '1,1 sn', 'Fatura itirazı §2'],
    ['get_customer_plan', 'customer_id=4127', '0,3 sn'],
    ['draft_reply', 'ticket_id=99999', '0,9 sn', 'Fatura itirazı §2'],
  ]
  return (
    <div aria-hidden className="relative mb-10">
      <div className="rounded-2xl border border-line bg-card shadow-[0_24px_48px_-12px_rgba(0,0,0,0.12)]">
        <div className="flex h-10 items-center gap-2 border-b border-line px-4">
          <span className="size-2.5 rounded-full bg-line-strong" /><span className="size-2.5 rounded-full bg-line-strong" /><span className="size-2.5 rounded-full bg-line-strong" />
          <span className="ml-3 truncate font-mono text-xs text-ink-3">{t('landing.preview.title')}</span>
        </div>
        <div className="px-5 pt-4 pb-28 sm:pb-24">
          <p className="mb-3 text-xs text-ink-3">{t('run.trace')}</p>
          <ol>
            {steps.map(([tool, arg, time, src], i) => (
              <li key={tool} className="relative flex gap-3 pb-4 last:pb-0">
                {i < steps.length - 1 && <span className="absolute top-4 bottom-0 left-[4.5px] w-px bg-line-strong" />}
                <span className={cn('mt-1.5 size-2.5 shrink-0 rounded-full ring-4 ring-card', i === steps.length - 1 ? 'bg-ok' : 'bg-ink-3')} />
                <span className="min-w-0 flex-1">
                  <span className="flex items-center justify-between gap-3">
                    <span className="font-mono text-[13px]">{tool}</span>
                    <span className="font-mono text-xs text-ink-3">{time}</span>
                  </span>
                  <span className="mt-0.5 flex flex-wrap items-center gap-1 text-[13px] text-ink-3">
                    {arg}{src && <span className="source">{src}</span>}
                  </span>
                </span>
              </li>
            ))}
          </ol>
        </div>
      </div>
      {/* İşlem fişi pencerenin altından taşar: onay, ajanın işinin son adımı. */}
      <div className="receipt-wrap absolute right-4 -bottom-10 w-[min(360px,88%)] sm:right-8">
        <div className="receipt px-5 pt-4 pb-6">
          <div className="flex items-baseline justify-between">
            <span className="font-mono text-[13px]">{t('run.receipt')}</span>
            <span className="font-mono text-xs text-ink-3">No 7F3A21C0</span>
          </div>
          <div className="receipt-rule my-3" />
          <p className="text-[13px] font-medium">{t('landing.preview.target')}</p>
          <p className="mt-1 flex items-center gap-2 font-mono text-xs">
            <span className="text-ink-3 line-through">{t('status.OPEN')}</span>
            <ArrowRight className="size-3.5 text-ink-3" strokeWidth={1.5} />
            <span className="rounded bg-accent-soft px-1.5 py-0.5 text-accent-ink">{t('status.WAITING')}</span>
          </p>
          <div className="mt-4 flex items-end justify-between gap-3">
            <p className="font-mono text-[11px] leading-4 text-ink-3">onay@defterix · 23.12.2026 14:02</p>
            <span className="stamp text-ok">{t('stamp.APPROVED')}<small>23.12.2026</small></span>
          </div>
        </div>
      </div>
    </div>
  )
}
